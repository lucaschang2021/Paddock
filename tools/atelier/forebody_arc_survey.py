"""Perspective sensitivity from the front and rear tyre envelopes.

Cameras use the hub marks and upper tyre arcs only. No painted centreline,
wing, nose or cockpit points enter the optimisation. Retain the reference
orthographic setting independently. A closer fit to the tyres is not evidence
of a dimension error on the body. Angular estimates are radians, depth in mm.
"""
from pathlib import Path
import json
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull
from PIL import Image
from grid import GRID
from forebody_bridge_sight import cameras,orthographic,rays
from forebody_mounted_outline import digest,contour,statistics,exposed
from forebody_joint_plate import get,write_json
from registration import parts
from ray_tree import read_block

# Per-photo guides for the edge detector. X is in native image coordinates.
# Vertical guide coordinates are at 2:1 and start 97 px above the fitted hub.
# The two front strips avoid the stalk. The rear strip is between the fin and wing.
FRONT={
    'W17':[[[853,54],[869,46],[880,44],[891,45],[901,49]],[[918,37],[925,33],[940,29],[950,29],[962,32],[970,38]]],
    'SF-26':[[[859,66],[872,53],[887,47],[900,46],[907,46],[927,37],[937,35]],[[948,36],[964,41],[979,53],[987,59]]],
    'MCL40':[[[841,46],[850,36],[866,24],[881,21],[894,22],[906,27]],[[939,45],[951,49],[969,58]]],
    'RB22':[[[848,70],[865,55],[881,47],[894,44],[905,45],[919,36],[933,31]],[[947,34],[959,39],[973,50]]],
    'AMR26':[[[839,58],[845,49]],[[859,39],[875,37],[888,39],[906,52],[921,72]]],
    'A526':[[[842,69],[852,58],[864,51],[876,47],[890,35],[904,31],[915,31]],[[926,35],[943,44],[952,53],[963,68]]],
    'FW48':[[[834,57],[843,43],[858,30],[870,26],[882,25],[900,31],[912,46]],[[937,58],[949,65],[960,79]]],
    'VCARB-03':[[[868,68],[883,57],[903,45],[922,37],[935,32],[940,33]],[[951,36],[964,48],[979,62],[985,78]]],
    'VF-26':[[[860,60],[880,50],[894,51],[904,42],[915,36],[925,36]],[[940,39],[957,56],[968,73]]],
    'R26':[[[828,74],[843,64],[856,59],[875,48],[885,43],[898,41]],[[907,41],[922,51],[937,65],[945,78]]],
    'MAC-26':[[[832,62],[844,49],[854,44],[866,41]],[[876,42],[893,46],[900,52],[910,56],[926,62],[935,73]]],
}
REAR={
    'W17':[[195,42],[205,50],[210,47],[218,40],[228,35]],
    'SF-26':[[191,43],[198,45],[205,45],[218,41],[228,35]],
    'MCL40':[[171,26],[183,22],[201,20],[217,24]],
    'RB22':[[187,43],[195,45],[204,47],[217,39],[226,35]],
    'AMR26':[[181,49],[194,40],[207,36],[218,36],[227,40]],
    'A526':[[183,49],[191,45],[204,45],[214,40],[221,37]],
    'FW48':[[201,51],[212,39],[225,29],[239,25],[248,25],[255,26]],
    'VCARB-03':[[217,50],[224,49],[232,49],[245,44],[257,38]],
    'VF-26':[[193,44],[203,46],[210,47],[219,40],[229,37]],
    'R26':[[195,52],[205,51],[215,50],[227,43],[232,42]],
    'MAC-26':[[193,47],[201,43],[213,40],[227,41],[236,44]],
}


def tires(common,car):
    ws=[]
    for g0 in [8,9,10,11]:
        t=common[common[:,6]==g0*32+5,:3].astype('d')/8.
        if g0 in (8,9):t[:,0]+=3390-car.wheelbase
        t=t[t[:,1]>447]
        ws.append(t[ConvexHull(t).vertices])
    return ws


def view(car,hubs,az,el,d):
    back=np.array([-np.sin(az)*np.cos(el),np.sin(el),-np.cos(az)*np.cos(el)])
    right=np.array([-np.cos(az),0.,np.sin(az)])
    plane=np.stack((right,np.cross(right,back)))
    pivot=np.array([0.,400.,0.])
    def uv(p):
        a=p-pivot
        return a@plane.T/(1.-a@back[:,None]/d)
    a,b=uv(np.array([[1745.,355.,-932.],[car.front,353.,-930.]]))
    u,w=b-a;U,W=hubs[1]-hubs[0]
    rotation=np.array([[U*u+W*w,U*w-W*u],[W*u-U*w,U*u+W*w]])/(u*u+w*w)
    def emit(p):
        pixel=((p-hubs[0])@np.linalg.inv(rotation.T)+a)@plane
        return np.broadcast_to(pivot+d*back,pixel.shape),pixel/d-back
    return lambda x:(uv(x)-a)@rotation.T+hubs[0],emit


def top(x,q):
    ring=q[ConvexHull(q).vertices]
    ring=np.roll(ring,-ring[:,0].argmin(),axis=0)
    edge=ring[:ring[:,0].argmax()+1]
    return np.interp(x,edge[:,0],edge[:,1],left=999.,right=999.)



def edge(pic,hubs,key):
    blocks=[]
    for hub,ranges in zip(hubs[::-1],[FRONT[key],[REAR[key]]]):
        top=round(hub[1])-97
        rows=[]
        for shape in ranges:
            xx,yy=np.asarray(shape).T
            for x in range(xx[0],xx[-1]+1):
                y=top+np.interp(x,xx,yy)*.5
                a=np.rint(y).astype(int)+np.arange(-4,5)
                patch=pic[a-1,x].astype(float)-pic[a,x].astype(float)
                power=np.linalg.norm(patch,axis=1)
                k=np.argmax(power*np.exp(-.5*((a-y)/2.8)**2))
                if power[k]<18 or not 0<k<8:continue
                centre=np.average(a[k-1:k+2],weights=power[k-1:k+2])
                rows.append([x+.5,centre])
        blocks.append(np.array(rows).T)
    return blocks


def estimate(car,h,c,src,common):
    code=car.code.replace(' ','-')
    hubs=np.array([c['probes'][k]['fitted']for k in ('rear','front')])
    bands=edge(src,hubs,code)
    ws=tires(common,car)
    def cost(theta):
        az,el,k=theta
        proj=view(car,hubs,az,el,1.e6/max(k,1.e-4))[0]
        residual=[]
        for (xs,ys),q,s in zip(bands,ws[::2],ws[1::2]):
            residual.append(np.minimum(top(xs,proj(q)),top(xs,proj(s)))-ys)
        return np.concatenate(residual)
    original=[h['azimuth'],h['elevation'],0.]
    results=[]
    for p0 in [[*original[:2],10.],[0.,.033,14.]]:
        run=least_squares(cost,p0,loss='soft_l1',f_scale=.75,max_nfev=33,
                            bounds=([-.30,-.02,1.],[.30,.12,60.]),x_scale=[.1,.05,12.])
        results.append(run)
    best=min(results,key=lambda x:x.cost)
    az,el,k=best.x; d=1.e6/k
    camera=view(car,hubs,az,el,d)
    return camera,bands,best,cost(np.array(original)),cost

def report_pose(h,c,car,common,reference):
    with Image.open(reference/h['file'])as shot:
        src=np.asarray(shot.convert('RGB'))[h['offset']:h['offset']+250]
    camera,bands,fit,errors,cost=estimate(car,h,c,src,common)
    assert np.isfinite(fit.fun).all() and all(n.shape[1]>18 for n in bands)
    retained=np.abs(errors)<100.
    assert retained.mean()>.95 and np.max(abs(fit.fun))<20.
    # Hold out contiguous patches along both arcs. Each third is withheld once.
    # This measures sensitivity to the tyre highlights and to the hub centres.
    folds=np.concatenate([np.arange(len(r[0]))//6%3 for r in bands])
    held=np.zeros(len(fit.fun))
    lenses=[]
    for j in (0,1,2):
        run=least_squares(lambda a:cost(a)[folds!=j],fit.x,loss='soft_l1',f_scale=.75,
                          bounds=([-.30,-.02,1.],[.30,.12,60.]),x_scale=[.1,.05,12.])
        held[folds==j]=cost(run.x)[folds==j]
        lenses.append(run.x.round(7).tolist())
    return camera,dict(hubs=[c['probes'][k]['fitted']for k in ('rear','front')],
                       arcs=[b.T.round(3).tolist()for b in bands],samples=len(held),
                       yawPitchInverseKm=fit.x.round(8).tolist(),
                       distanceM=round(float(1000./fit.x[2]),3),
                       original=statistics(errors[retained].tolist()),
                       outside=int((~retained).sum()),fitted=statistics(fit.fun.tolist()),
                       test=statistics(held.tolist()),folds=lenses)


def inspect(raw,common,car,study,ref,original):
    code=car.code.replace(' ','-')
    h,c,_=cameras(study,ref,code)
    assert original['sha256']==h['sha256'] and original['code']==code
    view1=orthographic(car,h,c)
    view2,pose=report_pose(h,c,car,common,ref)
    xyz,tri,tags=parts(raw,car)
    image=view2[0](xyz)
    groups={}
    labels=np.where(tags['nose'],1,np.where(tags['halo'],2,3))
    use=tags['car']
    cast,scene=rays(xyz,tri[use],labels[use])
    for tag,zone in enumerate(('nose','halo'),1):
        readings=original['groups']
        keys=[k for k,r in readings.items() if r['item']==zone]
        columns=[p[0]for k in keys for p in readings[k]['points']]
        path,sections=contour(image[tri[tags[zone]]],370,1199,columns)
        groups[zone]=dict(curves=path)
        old,new=[],[]
        for name in keys:
            r=readings[name]
            observations=[]
            side=r['side']
            for x,y,previous,state,*_ in r['points']:
                if state!='clear':
                    continue
                if sections[x] is None:
                    observations.append([x,y,previous,None,'end'])
                    continue
                t=sections[x][side-1]
                visibility,_,_=exposed(tag,view2[1],cast,x,t,side)
                observations.append([x,y,previous,round(t,4),visibility])
                if visibility=='clear':
                    old.append(previous-y)
                    new.append(t-y)
            groups[zone][name]=observations
        groups[zone].update(orthographic=statistics(old),perspective=statistics(new))
    nose=xyz[np.unique(tri[tags['nose']])]
    def tip(view):
        xy=view[0](nose)
        return xy[xy[:,0].argmax()].round(4).tolist()
    tips=[tip(a)for a in (view1,view2)]
    extra={}
    if code=='AMR26':
        # Sample the open road only, at the far edge of the gap. Reject any
        # claim of a plate interference from the orthographic view alone.
        labels=np.where(tags['plane'],np.where(xyz[tri[:,0],2]>0,1,2),3)
        observer,tree=rays(xyz,tri[use],labels[use])
        sample=np.array([[x,y]for x in np.arange(952.5,958.)for y in np.arange(175.5,190.)])
        extra['gap']=dict(x=[952,958],y=[175,190],classes=['air','far','near','other'],
                          counts=[np.bincount(observer(*v[1](sample)),minlength=4).tolist()
                                  for v in (view1,view2)])
        assert extra['gap']['counts'][0][1]>extra['gap']['counts'][1][1]
    print(code,'wheel',pose['test']['mae'],'nose',groups['nose']['perspective']['mae'],
          'halo',groups['halo']['perspective']['mae'],'tips',tips,flush=True)
    return dict(pose=pose,survey=groups,tips=tips,file=h['file'],sha256=h['sha256'],
                row=h['offset'],**extra)


def run(mesh,ref,study):
    prior=get(study/'InstalledSight.json')
    assert digest(mesh)==prior['mesh']
    raw=mesh.read_bytes()
    common=read_block(raw,0)[0]
    cars={}
    for car in GRID:
        code=car.code.replace(' ','-')
        cars[code]=inspect(raw,common,car,study,ref,prior['cars'][code])
    assert set(cars)==set(FRONT)==set(REAR)
    report=dict(mesh=prior['mesh'],source=digest(study/'InstalledSight.json'),
                examiner=digest(Path(__file__)),cars=cars)
    write_json(study/'ArcPose.json',report)
    return report


if __name__=='__main__':
    import sys
    assert __debug__
    run(*(Path(p).resolve()for p in sys.argv[1:]))
