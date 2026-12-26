"""Estimate daylight direction from the exposed part of a cast shadow.

Run with the local library and the installed Track tree. The search operates
only on the pavement outside a dilated car mask. Dark paint, another car,
kerbs, haze and tyre marks can contaminate this estimate. Inspect the
registered render before using any candidate to move a sun lamp.
"""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import maximum_filter,gaussian_filter,distance_transform_edt

from grid import GRID
from track_glb_check import decode
from track_projection import lens

HERE=Path(__file__).resolve().parent
VIEWS={r['id']:r for r in json.loads((HERE/'support_views.json').read_bytes())}


def cloud(blob):
    doc,views=decode(blob)
    if any(set(node)-{'mesh','name'} for node in doc['nodes']):
        raise ValueError('Expected installed coordinates')
    points=[]
    for mesh in doc['meshes']:
        for pr in mesh['primitives']:
            a=doc['accessors'][pr['attributes']['POSITION']]
            assert a['componentType']==5126 and a['type']=='VEC3'
            points.append(np.frombuffer(views[a['bufferView']],dtype='<f4').reshape(-1,3))
    samples=np.vstack(points)*1000.
    bins=np.floor(samples/31).astype(int)
    ids=np.unique((bins[:,0]*300+bins[:,1])*300+bins[:,2],return_index=True)[1]
    return samples[ids].T.astype(float)


def luminance(file,w,h):
    with Image.open(file)as im:
        rgb=np.asarray(im.convert('RGB').resize((w,h),Image.Resampling.LANCZOS),float)
    return gaussian_filter(rgb@[.2126,.7152,.0722],.94),rgb


def evidence(file,w,h,middle):
    # Soft membership for dark pavement, keeping asphalt grain and tire
    # skid streaks from dominating the support-camera observation.
    gray,rgb=luminance(file,w,h)
    chroma=(rgb.max(-1)-rgb.min(-1))/(gray+1.)
    neutral=np.clip((.91-gaussian_filter(chroma,.75))/.6,.32,1.)
    low=max(0.,min(middle*.71,65.))
    return np.clip((low+.10*middle-gray)/(.34*middle),0.,1.)*neutral


def dice(a,b):
    return float(2.*np.sum(a*b)/max(1.,a.sum()+b.sum()))


def sun(track,reference,car,ledger,installed,w=424):
    key=car.id
    view=VIEWS[key]
    name=car.code.replace(' ','-')
    pose=view['lens']
    code=ledger[key]
    record=code['survey']
    photo=(reference/view['file']).resolve()
    if not photo.is_relative_to(reference.resolve()):
        raise ValueError('Invalid survey photograph')
    blob=(track/f'GLB/{name}.glb').read_bytes()
    actual=track/f'Studio/{name}-survey.png'
    if (sha256(photo.read_bytes()).hexdigest()!=record['photo'] or
            sha256(blob).hexdigest()!=code['glb'] or
            sha256(actual.read_bytes()).hexdigest()!=record['png']):
        raise ValueError('Run track_light_levels.py on the current set first')
    h=round(w*view['frame'][1]/view['frame'][0])
    source=record['order'].index('road')
    wanted=evidence(photo,w,h,record['reference'][source][1])
    observed=evidence(actual,w,h,record['observed'][source][1])
    _,axes,depth,d,k,org=lens(pose)
    ratio=w/view['frame'][0]
    x,z,y=cloud(blob)

    def pixels(x,z,y):
        f=k*ratio/(1.-(x*depth[0]+(z-400.)*depth[1]+y*depth[2])/d)
        def raster(c):return np.rint((x*axes[c,0]+(z-400.)*axes[c,1]+y*axes[c,2])*f+org[c]*ratio)
        px,py=raster(0),raster(1)
        keep=(px>=0)&(px<w)&(py>=0)&(py<h)
        mask=np.zeros((h,w),'uint8')
        mask[py[keep].astype(int),px[keep].astype(int)]=1
        return mask

    outer=max(2,round(3*w/424))
    extents=maximum_filter(pixels(x,z,y),size=2*outer+1)
    distance=distance_transform_edt(extents==0)
    # There is uninterrupted tarmac in the low, backlit Williams
    # photograph. The shadow extends beyond the usual shoulder region.
    long_throw=key=='williams'
    visible=(distance>2.*w/424)&(distance<w*(.295 if long_throw else .175))
    if key=='mclaren':visible[:,:w//2]=False
    if key=='mercedes':visible[:,int(.68*w):]=False
    keep=np.nonzero(visible)
    weights=wanted[keep]
    def match(a,b):
        # Sun=(a,b,1) in Blender. Lateral y in this array has the
        # opposite sign. Project each point on z=0, then through the lens.
        q=maximum_filter(pixels(x-a*z,0.,y+b*z),size=2*outer-1)[keep]
        metric=dice(q,weights)
        return metric-(.0023 if long_throw else .0045)*(abs(a)+abs(b)),metric

    values=np.arange(-2.5,2.501,.25) if long_throw else np.arange(-1.2,1.201,.2)
    limit=6.71 if long_throw else 1.61
    _,a,b=max((match(a,b)[0],a,b) for a in values for b in values if a*a+b*b<limit)
    for radius in (.074,.027,.012):
        step=radius*np.arange(-2,3)
        _,a,b=max((match(a+u,b+v)[0],a+u,b+v) for u in step for v in step)
    chosen=np.array(installed[:2],float)/installed[2]
    return dict(code=name,photo=record['photo'],model=code['glb'],render=record['png'],
                evidence=round(float(weights.sum())),sample=[w,h],
                fitted=np.round([a,b],3).tolist(),direction=chosen.round(3).tolist(),
                fitDice=round(match(a,b)[1],4),installedDice=round(match(*chosen)[1],4),
                photographDice=round(dice(observed[keep],weights),4))


def build(track,reference,width):
    tree=ast.parse((HERE/'track_daylight.py').read_bytes())
    settings=next(ast.literal_eval(q.value)for q in tree.body if isinstance(q,ast.Assign)
                  and isinstance(q.targets[0],ast.Name) and q.targets[0].id=='_DAY')
    ledger=json.loads((track/'Checks/LightLevels.json').read_bytes())['cars']
    rows={}
    for car in GRID:
        data=sun(track,reference,car,ledger,settings[car.id][3],width)
        rows[data['code']]=data
        print(data['code'],data['direction'],data['fitted'],data['installedDice'],flush=True)
    return rows


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('track',type=Path)
    cli.add_argument('reference',type=Path)
    cli.add_argument('report',type=Path)
    cli.add_argument('--width',type=int,default=424,choices=range(360,741),metavar='360..740')
    args=cli.parse_args()
    report=build(args.track,args.reference,args.width)
    args.report.write_text(json.dumps(report,indent=1,allow_nan=False)+'\n',encoding='utf8')
