"""Registered detail checks in the two Bahrain contact sheets.

Points constrain the two upper blades, crossbar and support of the T camera
and the two lower steps on the nearest front brake carrier. Side views only:
this is a silhouette residual, not an engineering tolerance. Depth and the
far face are not measured. The labels are fitted, not a held-out dataset.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from scipy.ndimage import binary_erosion
from grid import GRID
from ray_tree import read_block
from registration import trace
from track_projection import side_lens
from track_setup import PROFILES


# Rear and leading edge of the housing, image row, bottom of the
# pedestal, rear and forward aerial. The last two points use offsets
# from the measured front wheel centre to avoid mixing contact sheets.
POINTS={
    'mercedes':(487,526,37,58,492,30,509,27, -60,51,-50,56),
    'ferrari':(494,533,35,51,499,26,517,24, -65,43,-55,49),
    'mclaren':(488,528,34,51,493,25,512,22, -103,45,-84,52),
    'redbull':(505,543,31,49,510,23,527,21, -71,48,-57,56),
    'aston_martin':(489,524,19,35,494,11,511,8, -76,40,-67,51),
    'alpine':(475,512,19,36,480,10,498,8, -67,40,-62,48),
    'williams':(504,540,16,32,510,8,527,6, -99,34,-82,45),
    'rb':(524,561,12,29,529,5,546,2, -61,47,-48,48),
    'haas':(491,529,35,53,496,28,514,25, -65,47,-55,56),
    'audi':(480,515,20,37,484,12,501,10, -63,44,-52,49),
    'cadillac':(481,517,16,33,486,8,503,6, -91,46,-70,53),
}


def contours(c,ref,v,f):
    l,r,y,base,bl,bh,fl,fh,u1,v1,u2,v2=POINTS[c.id]
    pose=side_lens(c,ref)
    x,z=ref['front']
    group=v[:,6].astype(int)//32
    xyz=v[:,:3].astype('f')/8.
    xyz[(group==8)|(group==9),0]+=3390.-c.wheelbase
    faces=f.astype('i')
    at=faces[:,0]
    def residual(points,selector):
        tri=faces[selector]
        if not len(tri):raise ValueError('Missing '+c.id)
        scene=EmbreeScene()
        _mesh=TriangleMesh(scene,xyz.copy(),tri.copy())
        points=np.asarray(points)
        scale=2
        low=np.floor(points.min(0)-46.)
        high=np.ceil(points.max(0)+46.)
        col,row=np.meshgrid(np.arange(low[0],high[0],1/scale),
                            np.arange(low[1],high[1],1/scale))
        mask=trace(scene,pose,col,row)
        edge=mask&~binary_erosion(mask)
        edge[[0,-1],:]=False
        edge[:,[0,-1]]=False
        line=np.column_stack((col[edge],row[edge]))
        if not len(line):raise ValueError('Outside frame '+c.id)
        errors=np.linalg.norm(line[:,None,:]-points,axis=-1).min(0)
        return dict(anchors=points.round(2).tolist(),residualPx=errors.round(3).tolist(),
                    meanPx=round(float(errors.mean()),4))
    camera=residual([(l,y),(r,y),(bl,bh),(fl,fh),(l+3,base-5),(r,base-6)],
                    (group[at]==5)&(xyz[at,1]>PROFILES[c.id].intake[1]-20.))
    # Use the actual carrier including the tyre that occludes it. The
    # inboard return is particularly visible below the lower rear quadrant.
    drum=residual([(x+u1,z+v1),(x+u2,z+v2)],group[at]==8)
    return camera,drum


# Baseline mean distances measured before the carrier and camera pass.
# Preserve the measured values, not a second copy of the 89 MB asset.
BASELINE_HASH='93b1454d23077ed70b23120868876c14671e91130454d29abbfb23310b8c1912'
BEFORE={
    'mercedes': (2.5559,4.7563), 'ferrari': (4.8543,3.4964),
    'mclaren': (6.1976,25.6753), 'redbull': (3.6325,10.5752),
    'aston_martin': (5.9421,10.6687), 'alpine': (2.8061,7.0524),
    'williams': (4.4092,22.2202), 'rb': (3.1969,4.5084),
    'haas': (3.8420,8.0492), 'audi': (4.7650,6.0847),
    'cadillac': (5.2318,23.1408),
}


def audit(mesh,report):
    raw=mesh.read_bytes()
    studies=json.loads(Path(__file__).with_name('bahrain.json').read_bytes())['studies']
    rows=[]
    shared,faces=read_block(raw,0)
    for i,c in enumerate(GRID):
        ref=next(r for r in studies if r['id']==c.id)
        v,f=read_block(raw,i+1)
        camera,drum=contours(c,ref,np.vstack((v,shared)),np.vstack((f,faces+len(v))))
        for item,baseline in zip((camera,drum),BEFORE[c.id]):
            item['beforePx']=baseline
            if not 0.<=item['meanPx']<baseline:
                raise ValueError(f'{c.code}: inspect the matched side photography: {item}')
        print(c.code,camera['meanPx'],drum['meanPx'])
        rows.append(dict(id=c.id,frame=ref['frame'],camera=camera,drum=drum))
    def mean(group,col):
        return round(float(np.mean([r[group][col] for r in rows])),4)
    result=dict(mesh=sha256(raw).hexdigest(),baseline=BASELINE_HASH,
        scope='Fitted side contours, pixels of the 1200 px plate. No depth or tolerance inference.',
        camera=[mean('camera',c) for c in ('beforePx','meanPx')],
        drum=[mean('drum',c) for c in ('beforePx','meanPx')],cars=rows)
    print('Camera',result['camera'],'Brake carrier',result['drum'])
    report.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mesh',type=Path)
    parser.add_argument('report',type=Path)
    args=parser.parse_args()
    audit(args.mesh,args.report)
