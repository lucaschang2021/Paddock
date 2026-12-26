"""Camera sensitivity at the rear wing. Keep the survey and fit unchanged.

Project exactly the same 3D edge sample with a small change in camera
elevation, keeping the projected centre of the front axle fixed. This
does not select a camera or fit the body to the rear-wing annotations.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import os

os.environ['ATELIER_SERIES']='track'
import numpy as np
from grid import GRID
from registration import parts
from track_projection import project,lens
from oblique import calibration_axles,extents
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh

HERE=Path(__file__).resolve().parent


def indexed(path,field=None):
    data=json.loads(path.read_bytes())
    if field:data=data[field]
    return {r['id']:r for r in data}


def probe(raw,car,source,side,observation,result):
    c=car.id
    v,f,regions=parts(raw,car)
    scene=EmbreeScene()
    link=TriangleMesh(scene,(v/1000).astype('f'),f[regions['wing']])
    pose=np.array(observation['lens'],'d')
    target,frame,back,d,scale,origin=lens(pose)
    anchor=np.array([[car.front,353.,0.]])
    ref=[p for p in result['points'] if p['name']=='rear']
    measured=np.array([r['observed'] for r in ref])
    uv=np.array([r['matched'] for r in ref])
    start=np.tile(target+back*d,(len(uv),1))
    rays=(uv-origin)@frame/scale-back*d
    hit=scene.run((start*.001).astype('f'),(rays*.001).astype('f'),output=1)
    if np.any(hit['primID']<0):raise ValueError((c,'rear edge'))
    world=start+hit['tfar'][:,None]*rays
    if np.max(np.abs(project(pose,world)-uv))>.002:raise ValueError((c,'projection'))
    error=uv-measured
    tyres=np.array(observation['tyres'],float)
    axles=calibration_axles(car)
    changes=[]
    for da in (-1,0,1):
        z=pose.copy()
        z[1]+=da
        z[5:]+=(project(pose,anchor)-project(z,anchor))[0]
        if np.max(np.abs(project(pose,anchor)-project(z,anchor)))>1e-6:
            raise ValueError((c,'shifted front axle'))
        delta=project(z,world)-uv
        changes.append(dict(pitchDeltaDeg=da,medianHeightShiftPx=round(float(np.median(delta[:,1])),4),
                            wheelMeanPx=round(float(np.nanmean(abs(extents(z,axles)-tyres))),4)))
    diff=np.asarray(side['matched'][15:18])-np.asarray(source['points'][15:18])
    return dict(id=c,code=car.code,sideRearDeltaPx=diff.round(4).tolist(),
                sideFirstVerticalPx=round(float(abs(diff[0,1])),4),
                sideFirstDistancePx=round(float(np.linalg.norm(diff[0])),4),
                obliqueRearDeltaPx=error.round(4).tolist(),pitchDegrees=round(float(pose[1]),4),
                shifts=changes)


def tyre_comparison(raw,c,item,baseline):
    """How much of a body residual might be attributable to tyre pose?

    Adjust only the lens and only against the wheel limits. The original
    fixture remains the published lens for every comparison and rendering.
    """
    from scipy.spatial import ConvexHull
    from scipy.optimize import least_squares
    from oblique import evaluate
    from ray_tree import read_block
    from track_projection import steered
    v=read_block(raw,0)[0]
    wheels=[]
    for g in range(8,12):
        points=v[v[:,6]==g*32+5,:3].astype(float)*.125
        hull=points[ConvexHull(points).vertices]
        if g<10:
            hull[:,0]+=3390-c.wheelbase
            pivot,rot,_=steered(c,-1 if g==8 else 1)
            hull=(hull-pivot)@rot.T+pivot
        wheels.append(hull)
    pose=np.asarray(item['lens'])
    tyre=np.asarray(item['tyres'],float)
    valid=np.isfinite(tyre)
    def residual(t):
        edges=(extents(t,wheels)-tyre)[valid]
        return np.r_[edges,(t[:3]-pose[:3])*[2.,3.,3.],6.*np.log(t[3]/pose[3])]
    fit=least_squares(residual,pose,loss='soft_l1',f_scale=3.,
                      bounds=([-70,-14,-33,3.6,.03,0,-250],[70,46,33,200,.6,1000,600]))
    if not fit.success:raise ValueError((c.code,fit.message))
    def score(t):
        return round(float(np.mean(abs((extents(t,wheels)-tyre)[valid]))),4)
    check=evaluate(raw,c,dict(item,lens=fit.x))
    return dict(observedTyreLimits=int(valid.sum()),tyrePixels=[score(pose),score(fit.x)],
                bodyPixels=[baseline['meanPixels'],check['meanPixels']],
                maximumBodyPixels=[baseline['maxPixels'],check['maxPixels']],
                alternateLens=fit.x.round(8).tolist())


def build(source,folder):
    raw=source.read_bytes()
    h=sha256(raw).hexdigest()
    sfile=folder/'Side.json'
    ofile=folder/'Angles.json'
    if any(json.loads(path.read_bytes())['mesh']!=h for path in (sfile,ofile)):
        raise ValueError('Rebuild registration for this version')
    data=[indexed(HERE/'bahrain.json','studies'),indexed(sfile,'cars'),
          indexed(HERE/'oblique.json'),indexed(ofile,'cars')]
    cars=[probe(raw,c,*(group[c.id] for group in data)) for c in GRID]
    for car,row in zip(GRID,cars,strict=True):
        row['tyreOnlySensitivity']=tyre_comparison(raw,car,data[2][car.id],data[3][car.id])
    obj=dict(mesh=h,cars=cars,tyreSensitivityOrder=['reference','alternative diagnostic only'],
             sideImageWidth=1200,obliqueImageSize=[768,432],
             maxHeightPx=max(x['sideFirstVerticalPx'] for x in cars),
             maxDistancePx=max(x['sideFirstDistancePx'] for x in cars),
             method='First rear landmark in the side survey. Oblique edge points are reprojected at fixed axle centre. Positive image Y points down. The original camera and tyre-only calibration stay fixed in the published checks.')
    (folder/'CameraSensitivity.json').write_text(json.dumps(obj,allow_nan=False,indent=2)+'\n',encoding='utf8')
    print(len(cars),'cars. First side rear landmark max vertical',obj['maxHeightPx'],'px, 2D',obj['maxDistancePx'],'px')


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('mesh',type=Path)
    cli.add_argument('checks',type=Path)
    args=cli.parse_args()
    build(args.mesh,args.checks)
