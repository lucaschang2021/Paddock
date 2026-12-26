"""Side-elevation fit in the original pixel coordinates of eleven track photos.

No pixels from the reference photographs are required by this program. Dial in
view direction independently from the relative offset of the near and far wheel
rims. Fit translation, roll and magnification to the two near hubs alone.
Measure the 18 observed points against *isolated* projected part silhouettes:
a tyre, arm or endplate crossing a given body panel must not change its score.
These are in-sample landmark residuals in the image plane, not CAD tolerances.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from scipy.ndimage import binary_erosion

from grid import GRID
from track_projection import side_lens as lens
from ray_tree import read_block

SOURCE=Path(__file__).with_name('bahrain.json')
GROUPS=('nose','plane','nose','nose','nose','nose','halo','halo','mirror',
        'inlet','camera','roof','roof','roof','sail','wing','wing','wing')


def parts(raw,car):
    v0,f0=read_block(raw,0)
    v1,f1=read_block(raw,1+GRID.index(car))
    v=np.vstack([v0,v1])
    f=np.vstack([f0.astype('i'),f1.astype('i')+len(v0)])
    coords=v[:,:3].astype('f')/8
    coords[np.isin(v[:,6]//32,[8,9]),0]+=3390-car.wheelbase
    g,m=divmod(v[f[:,0],6],32)
    # The R26 also uses accent material 18 on the two service latches
    # aft of the cockpit and its airbox divider. Only the forward shells
    # of the two sidepod assemblies are mirrors. Never select by hue alone.
    mirror=(m==18)&((g==3)|(g==4))&(coords[f[:,0],0]<0.)
    if not np.any(mirror&(g==3)) or np.count_nonzero(mirror&(g==3))!=np.count_nonzero(mirror&(g==4)):
        raise ValueError('Missing or asymmetric mirror shells on '+car.code)
    return coords,f,dict(nose=m==1,plane=g==1,halo=g==6,mirror=mirror,
                         inlet=(m==3)&(g==5),camera=(g==5)&((m==0)|(m==29)),
                         roof=g==5,sail=m==13,wing=g==2,car=m!=16)


def trace(scene,view,x,y):
    uv,cc,back,k=view
    xy=np.column_stack((x.ravel(),y.ravel()))
    ray=(xy-cc)@(uv/k**2)+back*4000
    direction=np.broadcast_to(-back,ray.shape).astype('f')
    return scene.run(ray.astype('f'),direction).reshape(x.shape)>=0


def contour(scene,view,anchor,extent,step=1.):
    grid=np.arange(-extent,extent+step*.5,step)
    x,y=np.meshgrid(grid+anchor[0],grid+anchor[1])
    mask=view(scene,x,y) if callable(view) else trace(scene,view,x,y)
    edge=mask&~binary_erosion(mask)
    edge[[0,-1],:]=False
    edge[:,[0,-1]]=False
    return np.column_stack([x[edge],y[edge]])


def nearest(scene,view,point):
    for span in (24,72,180,360):
        boundary=contour(scene,view,point,span)
        if len(boundary):
            edge=boundary[np.linalg.norm(boundary-point,axis=1).argmin()]
            if np.linalg.norm(edge-point)<span-1:
                break
    else:
        raise ValueError(f'contour too far from {point}')
    fine=contour(scene,view,edge,5.,.125)
    if len(fine):
        edge=fine[np.linalg.norm(fine-point,axis=1).argmin()]
    return edge


def measure(raw,car,item,outlines=False):
    view=lens(car,item)
    coords,faces,pieces=parts(raw,car)
    points=np.array(item['points'],float)
    match=np.empty_like(points)
    for label in dict.fromkeys(GROUPS):
        scene=EmbreeScene()
        mesh=TriangleMesh(scene,coords,faces[pieces[label]])
        for i,group in enumerate(GROUPS):
            if label==group:
                match[i]=nearest(scene,view,points[i])
        del mesh,scene
    lengths=np.linalg.norm(match-points,axis=1)
    scale=np.linalg.norm(np.subtract(item['front'],item['rear']))
    residual=lengths.mean()/scale*100
    result=dict(code=car.code,id=car.id,matched=match.tolist(),
                meanPixels=round(lengths.mean(),3),meanPercent=round(residual,4),
                maxPixels=round(lengths.max(),3))
    if outlines:
        scene=EmbreeScene()
        mesh=TriangleMesh(scene,coords,faces[pieces['car']])
        w,h=item['frame']
        y,x=np.mgrid[:h,:w]
        silhouette=trace(scene,view,x+.5,y+.5)
        # Run-length encoding. These contours are derived from our own CAD.
        rows=[]
        for line in silhouette:
            idx=np.flatnonzero(np.diff(np.r_[False,line,False].astype('i1')))
            rows.append(idx.tolist())
        result['rows']=rows
        del mesh,scene
    return result


def register(path,report,outlines=False):
    raw=path.read_bytes()
    data=json.loads(SOURCE.read_text(encoding='utf8'))
    assert len(data['fields'])==len(GROUPS)
    by_id={item['id']:item for item in data['studies']}
    assert len(by_id)==len(GRID)==11
    cars=[measure(raw,c,by_id[c.id],outlines) for c in GRID]
    score=round(float(np.mean([c['meanPercent'] for c in cars])),4)
    result=dict(mesh=sha256(raw).hexdigest(),survey=sha256(SOURCE.read_bytes()).hexdigest(),
                unit='source px',landmarks=len(GROUPS)*len(cars),meanPercent=score,cars=cars)
    report.parent.mkdir(parents=True,exist_ok=True)
    report.write_text(json.dumps(result,separators=(',',':'))+'\n',encoding='utf8')
    print(path.name,'mean % of projected axle distance',score)
    for c in cars:
        print(c['code'],c['meanPercent'],'%',c['meanPixels'],'px')
    return result


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('mesh',type=Path)
    parser.add_argument('report',type=Path)
    parser.add_argument('--outlines',action='store_true')
    args=parser.parse_args()
    register(args.mesh,args.report,args.outlines)
