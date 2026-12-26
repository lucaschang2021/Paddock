"""Oblique photo checks with fixed camera parameters, independent of livery.

Images are observed at 768 x 432. The stored camera for each photograph is
fitted once using only visible extrema of the four slicks and a weak pose prior.
A fixed wheel rig is used across all body iterations. Some cars are turning,
with a suspension load or steering angle different from this parked model.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

import numpy as np
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh

from grid import GRID
from track_projection import lens,project
from ray_tree import read_block
from registration import parts, nearest

SOURCE=Path(__file__).with_name('oblique.json')


def perspective(theta):
    centre,frame,back,d,scale,c=lens(theta)

    def trace(scene,x,y):
        image=np.column_stack((x.ravel(),y.ravel()))-c
        origins=np.broadcast_to(centre+back*d,(len(image),3))
        rays=image@frame/scale-back*d
        prim=scene.run((origins*.001).astype('f'),(rays*.001).astype('f'))
        return prim.reshape(x.shape)>=0
    return trace


def calibration_axles(c):
    # A change to the finished tyre must not move a single reference lens.
    # Store just the positive-side convex hulls from the original shoulder
    # samples. Reflections share the exact same support function. A pinhole
    # projection has its extrema on the hull for every accepted camera pose.
    dat=SOURCE.with_name('calibration_axles.json')
    spec=json.loads(dat.read_text(encoding='utf8'))
    assert spec['unit']=='1/8 mm' and (spec['frontX'],spec['rearX'])==(-1645,1745)
    axles=[]
    for i,array in enumerate(spec['positiveZ']):
        points=np.asarray(array,dtype='f')*.125
        if i==0:points[:,0]+=3390-c.wheelbase
        axles.extend([points*[1.,1.,-1.],points])
    return axles


def extents(theta,axles):
    bounds=[]
    for obj in axles:
        uv=project(theta,obj)
        bounds.append(np.r_[uv.min(axis=0),uv.max(axis=0)])
    return np.array(bounds)


def fit(c,item):
    from scipy.optimize import least_squares
    axles=calibration_axles(c)
    mask=np.array(item['tyres'],float)
    prior=item['seed']
    a,b,r,d=prior
    scale=np.nanmean(mask[:2,3]-mask[:2,1])/710*(1.-1.65/d)
    front=np.array([c.front,353.,0.])
    centre=(mask[:2,:2]+mask[:2,2:])*.5
    mid=np.nanmean(centre,axis=0)
    cx,cy=mid-project((a,b,r,d,scale,0,0),front)
    def calc(t):
        return extents(t,axles)
    def residual(t):
        diff=calc(t)-mask
        return np.r_[diff[np.isfinite(diff)],(t[:3]-prior[:3])*.68,4*np.log(t[3]/d)]
    start=np.array([a,b,r,d,scale,cx,cy])
    out=least_squares(residual,start,loss='soft_l1',f_scale=3.,
        bounds=([-70,-14,-33,3.6,.03,0,-250],[70,46,33,200,.6,1000,600]))
    d=calc(out.x)-mask
    return out.x, np.nanmean(abs(d))


def evaluate(raw,car,data,refit=False):
    theta=data['lens']
    coords,faces,regions=parts(raw,car)
    if refit:
        # Only on the held wheel rig. Never fit a different view per iteration.
        fitted,residual=fit(car,data)
        assert np.max(abs(fitted-np.array(theta)))<.01,(car.code,fitted,theta)
    # Report the new, mounted tyres separately from the frozen pose fixture.
    # This includes the change in tread width, sidewall and bead seats.
    mounted=[]
    v=read_block(raw,0)[0]
    for g in range(8,12):
        points=v[v[:,6]==g*32+5,:3].astype('f')*.125
        if g<10:points[:,0]+=3390-car.wheelbase
        mounted.append(points)
    shoes=np.array(data['tyres'],float)
    wheel_error=np.nanmean(abs(extents(theta,mounted)-shoes))
    trace=perspective(theta)
    points=[]
    for name,part in [('wing','plane'),('nose','nose'),('mirrors','mirror'),
                      ('intake','inlet'),('halo','halo'),('rear','wing')]:
        selected=faces[regions[part]]
        scene=EmbreeScene()
        mesh=TriangleMesh(scene,coords/1000.,selected)
        for i,pair in enumerate(np.array(data[name],float).reshape(-1,2)):
            if np.isnan(pair).any():
                continue
            if part=='mirror':
                # Compare the mirror centre with the centre of its projected bbox.
                mask=(coords[selected[:,0],2]>0)==bool(i)
                uv=project(theta,coords[selected[mask].ravel()])
                match=(uv.min(axis=0)+uv.max(axis=0))*.5
            else:
                match=nearest(scene,trace,pair)
            points.append(dict(name=name,observed=pair.tolist(),matched=match.round(3).tolist()))
        del mesh,scene
    errors=[np.linalg.norm(np.subtract(p['observed'],p['matched'])) for p in points]
    return dict(id=car.id,code=car.code,points=points,
                mountedTyrePixels=round(float(wheel_error),3),meanPixels=round(float(np.mean(errors)),3),
                maxPixels=round(float(np.max(errors)),3))


def check(mesh,report,refit=False):
    raw=mesh.read_bytes()
    observations=json.loads(SOURCE.read_text(encoding='utf8'))
    assert [d['id'] for d in observations]==[c.id for c in GRID]
    result=[evaluate(raw,c,it,refit) for c,it in zip(GRID,observations,strict=True)]
    score=round(float(np.mean([c['meanPixels'] for c in result])),3)
    report.parent.mkdir(parents=True,exist_ok=True)
    report.write_text(json.dumps(dict(mesh=sha256(raw).hexdigest(),
              survey=sha256(SOURCE.read_bytes()).hexdigest(),size=[768,432],
              calibration=sha256(SOURCE.with_name('calibration_axles.json').read_bytes()).hexdigest(),
              landmarks=sum(len(c['points']) for c in result),cars=result,
              meanPixels=score),separators=(',',':'))+'\n',encoding='utf8')
    print(mesh.name,score,'px average across photos at 768 x 432')
    for car in result:
        print(car['code'],car['meanPixels'],'px, max',car['maxPixels'])


if __name__=='__main__':
    p=ArgumentParser()
    p.add_argument('mesh',type=Path)
    p.add_argument('report',type=Path)
    p.add_argument('--verify-pose',action='store_true')
    opts=p.parse_args()
    check(opts.mesh,opts.report,opts.verify_pose)
