"""Supplemental photographic checks using a wheel-only camera solution.

These are track photographs outside the fixed 33-view comparison set.
Use independent wheel observations for each pose. Do not use any nose,
wing, intake or halo point in the camera objective. The centre of a
motion-blurred ink ring is not an axle survey. A sensitivity run reflects
the limits of this method.
"""
import argparse
from hashlib import sha256
import json
import os
import math
from pathlib import Path

os.environ['ATELIER_SERIES']='track'
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
import numpy as np
from scipy.optimize import least_squares

from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from edition import ASSETS
from grid import GRID
from registration import nearest,parts
from oblique import perspective
from track_keel_alignment import replay
from oblique import calibration_axles,extents
from track_projection import project


def wheels(c,case):
    """Near front, far front, near rear, far rear, irrespective of handedness."""
    sign=1. if case['seed'][0]<0 else -1.
    hulls=calibration_axles(c)
    order=[1,0,3,2] if sign>0 else [0,1,2,3]
    front,rear=[c.front,353.,sign*930.],[1745.,355.,sign*932.]
    return [hulls[i] for i in order],np.array([front,rear])


def solve(c,case,trial=(0.,0.,0.,1.)):
    hulls,hubs=wheels(c,case)
    prior=np.array(case['seed'],float)
    prior[:3]+=trial[:3]
    prior[3]*=trial[3]
    known=np.full((4,4),np.nan)
    near=np.full((2,2),np.nan)
    for i,t in enumerate(case['tyres']):
        if t is None:continue
        assert (t[0]=='+')==((prior[0]<0)==(i%2==0))
        known[i]=t[1:]
    for i,p in enumerate(case['hubs']):
        if p is not None:near[i]=p
    crowns=case.get('crowns',[])
    if any(known[i,1]!=y for i,_,y,_ in crowns):raise ValueError('Crown must be on the top of the tyre')
    # Seed using only the apparent size and location of the near front wheel.
    start=np.r_[prior,1.,0.,0.]
    box=extents(start,hulls[:1])[0]
    k=(known[0,3]-known[0,1])/(box[3]-box[1])
    start[4]=k
    start[5:]=.5*(known[0,:2]+known[0,2:]-k*(box[:2]+box[2:]))
    blur=case.get('blur',1.)
    # The long lens can be poorly determined. Keep the distance prior weak
    # and describe the resulting range in the inspection report.
    penalty=np.array([2.5,2.35,1.62,.292])
    def errors(t):
        bounds=extents(t,hulls)
        a=bounds-known
        b=project(t,hubs)-near
        d=np.array([(.5*(bounds[i,0]+bounds[i,2])-x)/s for i,x,_,s in crowns])
        return a[np.isfinite(a)],b[np.isfinite(b)],d
    def residual(t):
        a,b,d=errors(t)
        pose=np.r_[t[:3]-prior[:3],math.log(t[3]/prior[3])]
        return np.r_[a/(1.57*blur),b/(.653*blur),d,pose/penalty]
    fit=least_squares(residual,start,loss='soft_l1',f_scale=2.1,
        bounds=([-113,-16,-40,2.956,.011,-500,-500],[113,45,40,265,1.,1200,1000]),
        xtol=2.e-7,ftol=2.e-7,gtol=2.e-7,max_nfev=120)
    if not fit.success:raise ArithmeticError(c.code)
    tyre,hub,_=errors(fit.x)
    return fit.x,np.mean(abs(tyre)),np.mean(abs(hub)) if hub.size else None


BASE=Path(__file__).resolve().parent
INDEX=BASE/'alternate_views.json'
PERTURB=((2.,0.,0.,1.),(-2.,0.,0.,1.),(0.,2.,0.,1.),(0.,-2.,0.,1.),
         (0.,0.,1.,1.),(0.,0.,-1.,1.),(0.,0.,0.,1.31),(0.,0.,0.,1./1.31))


def ray_model(coords,faces):
    scene=EmbreeScene()
    # Keep the geometry alive while tracing.
    geom=TriangleMesh(scene,coords/1000.,faces)
    return scene,geom


def contours(scene,theta,bounds,pitch,factory=perspective):
    """Return independent closed and open polylines in photograph coordinates."""
    import contourpy
    x0,y0,x1,y1=bounds
    x=np.arange(x0,x1+pitch*.5,pitch)
    y=np.arange(y0,y1+pitch*.5,pitch)
    hit=np.zeros((len(y),len(x)),dtype=bool)
    ray=factory(theta)
    for i in range(0,len(y),64):
        hit[i:i+64]=ray(scene,*np.meshgrid(x,y[i:i+64]))
    if not hit.any():return []
    trace=contourpy.contour_generator(x=x,y=y,z=hit.astype(float),line_type='Separate')
    result=[]
    for line in trace.lines(.5):
        if len(line)<6:continue
        # Omit linear runs without bringing in an SVG or polygon dependency.
        keep=np.r_[True,np.any(abs(np.diff(line,n=2,axis=0))>1.e-6,axis=1),True]
        pts=line[keep].round(3)
        result.append('M'+' '.join(('%g,%g'%(a,b))for a,b in pts))
    return result


def region(scene,theta,targets,probe,factory=perspective):
    a=np.asarray(targets,float)
    def nearest_edge(t):
        view=factory(t)
        return np.array([nearest(scene,view,q)for q in a])
    edge=nearest_edge(theta)
    dist=np.linalg.norm(edge-a,axis=1)
    out=dict(edge=edge.round(3).tolist(),error=dist.round(4).tolist(),
             mean=round(float(dist.mean()),4))
    if probe:
        # Sensitivity of distances, including silhouettes near occlusions.
        delta=np.array([np.linalg.norm(nearest_edge(t)-a,axis=1)for t in probe])
        out['sensitivity']=np.abs(delta-dist).max(axis=0).round(4).tolist()
        out['worstShift']=round(float(abs(delta.mean(axis=1)-dist.mean()).max()),4)
    return out


def visible(theta,ids,part,front):
    """First-surface material mask in the complete car.

    A single strip forms nose and survival cell. Compare the part forward
    of the front axle separately. Tyres, wing plates and the mirror stalks
    can legitimately interrupt the outline here.
    """
    from track_projection import lens
    centre,frame,back,d,scale,c=lens(theta)
    def ray(scene,x,y):
        xy=np.column_stack((x.ravel(),y.ravel()))-c
        start=np.broadcast_to(centre+back*d,(len(xy),3))
        direction=xy@frame/scale-back*d
        hit=scene.run((start*.001).astype('f'),(direction*.001).astype('f'),output=1)
        triangle=hit['primID']
        ok=(triangle>=0)&(ids[triangle]==part)
        if part==1:
            z=np.flatnonzero(ok)
            ok[z]&=(start[z,0]+direction[z,0]*hit['tfar'][z]<front)
        return ok.reshape(x.shape)
    return ray


def facing(car,src,theta,trials,case,draw,now):
    coords,faces,groups=parts(src,car)
    all_faces=groups['car']
    ids=(groups['nose'][all_faces].astype('u1')+2*groups['halo'][all_faces].astype('u1'))
    assert ids.max()==2
    scene,geom=ray_model(coords,faces[all_faces])
    w=case['width']
    h=w*case['size'][1]/case['size'][0]
    rows={}
    for j,name in enumerate(('nose','halo'),1):
        def trace(t):return visible(t,ids,j,car.front)
        pts=np.asarray(case[name])
        row=region(scene,theta,pts,trials if now else [],factory=trace)
        if draw:
            lower,upper=local_box(w,h,pts)
            row['path']=contours(scene,theta,(*lower,*upper),.125,factory=trace)
            row['box']=np.r_[lower,upper-lower].round(2).tolist()
            assert row['path']
        rows[name]=row
    return rows


def local_box(w,h,pts):
    centre=.5*(pts.min(axis=0)+pts.max(axis=0))
    span=max(np.ptp(pts,axis=0))
    s=max(80.,span*.94)
    lower=np.maximum(0.,np.floor(centre-[s,.75*s]))
    upper=np.minimum([w,h],np.ceil(centre+[s,.75*s]))
    return lower,upper


def exposure(car,src,case,theta,variations,draw,now):
    coords,faces,groups=parts(src,car)
    w=case['width']
    h=w*case['size'][1]/case['size'][0]
    out={}
    if draw and now:
        scene,geom=ray_model(coords,faces[groups['car']])
        out['silhouette']=contours(scene,theta,(0,0,w,h),.5)
        del geom,scene
    for name in ('nose','halo'):
        pts=np.array(case[name],float)
        scene,geom=ray_model(coords,faces[groups[name]])
        row=region(scene,theta,pts,variations if now else [])
        if draw:
            lower,upper=local_box(w,h,pts)
            row['path']=contours(scene,theta,(*lower,*upper),.125)
            row['box']=np.r_[lower,upper-lower].round(2).tolist()
            assert row['path']
        out[name]=row
        del geom,scene
    return out


def register(source,car,code,case,reference,draw):
    path=(reference/case['file']).resolve()
    if reference.resolve() not in path.parents or sha256(path.read_bytes()).hexdigest()!=case['sha256']:
        raise ValueError('Reference changed '+code)
    theta,werr,herr=solve(car,case)
    trials=[solve(car,case,t)[0]for t in PERTURB]
    prior=replay(source,GRID.index(car),car)
    a=exposure(car,prior,case,theta,trials,draw,False)
    b=exposure(car,source,case,theta,trials,draw,True)
    a['seen']=facing(car,prior,theta,trials,case,draw,False)
    b['seen']=facing(car,source,theta,trials,case,draw,True)
    hulls,hubs=wheels(car,case)
    result=dict(team=car.id,code=code,lens=theta.round(8).tolist(),
                tyres=extents(theta,hulls).round(3).tolist(),hubs=project(theta,hubs).round(3).tolist(),
                tyreError=round(float(werr),4),hubError=round(float(herr),4) if herr is not None else None,
                before=a,after=b)
    cells=[]
    for part in ('nose','halo'):
        cells.append('%s %.3f > %.3f (%.3f)'%(part,a[part]['mean'],b[part]['mean'],b[part]['worstShift']))
        cells.append('visible %.3f > %.3f'%(a['seen'][part]['mean'],b['seen'][part]['mean']))
    print(code, 'wheels %.2f'%werr,*cells,flush=True)
    return result


def build(o):
    source=(ASSETS/'Atelier.mesh').read_bytes()
    data=json.loads(INDEX.read_bytes())
    order=[x.code.replace(' ','-')for x in GRID]
    assert list(data)==order
    fixed=json.loads((BASE.parents[1]/'assets_ref/index.json').read_bytes())
    earlier={s['sha256']for k in fixed['teams'].values()for s in [k['profile'],*k['photographs']]}
    assert not earlier & {s['sha256']for s in data.values()}
    rows=[register(source,c,code,data[code],o.reference,not o.noplot)
          for c,code in zip(GRID,order) if not o.cars or code in o.cars]
    result=dict(mesh=sha256(source).hexdigest(),measurements=sha256(INDEX.read_bytes()).hexdigest(),
                perturbations=PERTURB,cars=rows)
    if not o.cars:
        buf=json.dumps(result,allow_nan=False,separators=(',',':'))+'\n'
        tmp=o.report.with_suffix('.pending')
        with tmp.open('x',encoding='UTF-8')as stream:stream.write(buf)
        os.replace(tmp,o.report)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('reference',type=Path)
    ap.add_argument('report',type=Path)
    ap.add_argument('--cars',nargs='+')
    ap.add_argument('--noplot',action='store_true')
    build(ap.parse_args())
