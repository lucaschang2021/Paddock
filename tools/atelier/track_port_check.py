"""Check the five visible nose recesses on three independent deliveries.

The camera sees an opening. Widths, blind depth and the internal R26 grille
are inferred. Positive X points into the car. Measurements in millimetres
describe the model, not an airflow calculation or a factory dimension.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from OCP.BRepAlgoAPI import BRepAlgoAPI_Check
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_SOLID
from OCP.gp import gp_Lin, gp_Dir

from edition import ASSETS, TRACK
from grid import GRID
from ray_tree import read_block
from step import point, shapes, check
from track_body import nose_rows
from track_glb_check import decode
from track_monocoque import frames, TIP_PORTS
from track_setup import PROFILES
from verify import open_assembly


def probes(c):
    w,h,_,dy,depth=TIP_PORTS[c.id]
    p=frames(c,nose_rows(c,PROFILES[c.id]))[0]
    x=p[0,0]
    y=.5*(p[:,1].min()+p[:,1].max())+dy
    slots=(-14.2,-7.1,0.,7.1,14.2) if c.id=='audi' else (-.22*w,0.,.22*w)
    ribs=(-10.65,-3.55,3.55,10.65) if c.id=='audi' else ()
    labels=['recess']*len(slots)+['blade']*len(ribs)+['edge']*4
    rays=[(x,y,z) for z in slots+ribs]
    rays.extend((x,y+u*h,z*w) for u,z in ((.74,0.),(-.74,0.),(0.,-.66),(0.,.66)))
    return np.array(rays),labels,depth


def step_hits(c,path,origins):
    doc,tree,colours,groups,children=open_assembly(path,c)
    parts=children(groups['Chassis'])
    chosen=[k for k in parts if k.startswith(('Survival cell and nose ','Nose grille blade '))]
    assert len(chosen)==(5 if c.id=='audi' else 1),chosen
    distances=np.full(len(origins),np.inf)
    for title in chosen:
        solid,=shapes(tree.GetShape_s(parts[title]),TopAbs_SOLID)
        check(solid)
        assert BRepAlgoAPI_Check(solid).IsValid(),title
        ray=IntCurvesFace_ShapeIntersector()
        ray.Load(solid,1.e-6)
        for i,p in enumerate(origins):
            ray.Perform(gp_Lin(point(*p),gp_Dir(1.,0.,0.)),-5.,56.)
            assert ray.IsDone()
            for j in range(1,ray.NbPnt()+1):
                distances[i]=min(distances[i],ray.WParameter(j))
    return distances


def mesh_hits(primitives,origins):
    scene=EmbreeScene()
    retained=[]
    for v,f in primitives:
        f=f[np.min(v[f,0],axis=1)<origins[0,0]+72.]
        if not len(f):continue
        retained.append(TriangleMesh(scene,np.ascontiguousarray(v,'f'),np.ascontiguousarray(f,'i')))
    start=np.float32(origins-[5.,0,0])
    rays=np.zeros_like(start)
    rays[:,0]=1.
    hit=scene.run(start,rays,output=1)
    assert np.all(hit['primID']>=0)
    return hit['tfar'].astype('d')-5.


def gltf(blob):
    data,views=decode(blob)
    def read(k):
        a=data['accessors'][k]
        dt={5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
        return np.frombuffer(views[a['bufferView']],dtype=dt).reshape(-1,3)
    body=next(m for m in data['meshes'] if m['name']=='Chassis')
    for p in body['primitives']:
        yield read(p['attributes']['POSITION'])*1000.,read(p['indices'])


def evaluate(track,raw,c):
    key=c.code.replace(' ','-')
    start,labels,depth=probes(c)
    step=track/'STEP'/(key+'.step')
    binary=(track/'GLB'/(key+'.glb')).read_bytes()
    baseline=step_hits(c,step,start)
    glb=mesh_hits(gltf(binary),start)
    v,f=read_block(raw,GRID.index(c)+1)
    mobile=mesh_hits([(v[:,:3].astype('f')/8.,f[v[f[:,0],6]//32==0])],start)
    hits=np.stack((baseline,glb,mobile),axis=1)
    for label,row in zip(labels,hits):
        if label=='recess':assert np.max(abs(row-depth))<.2,(key,label,row)
        elif label=='blade':assert np.all((row>1.)&(row<4.)),(key,label,row)
        else:assert np.all((row>-.1)&(row<4.)),(key,label,row)
    error=float(np.max(np.abs(hits-baseline[:,None])))
    assert error<.35,(key,error)
    print(key,len(hits),'rays',round(error,4),'mm',flush=True)
    return dict(key=key,step=sha256(step.read_bytes()).hexdigest(),glb=sha256(binary).hexdigest(),
                estimatedDepth=depth,maxDelta=error,
                rays=[dict(kind=k,origin=p.tolist(),distance=vals.round(5).tolist())
                      for k,p,vals in zip(labels,start,hits)])


def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('track',type=Path)
    root=ap.parse_args().track
    assert TRACK
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    rows=[evaluate(root,raw,c) for c in GRID if c.id in TIP_PORTS]
    data=dict(units='mm',columns=['STEP','GLB','iOS'],direction=[1,0,0],scope=__doc__,
              mesh=sha256(raw).hexdigest(),cars=rows,rays=sum(len(item['rays']) for item in rows))
    (root/'Checks'/'NosePorts.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':
    main()
