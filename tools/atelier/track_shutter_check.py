"""Inspect the eight AMR26 extractor mouths and their side visibility.

The corner targets are manual traces from the registered high view, used to
shape the surfaces. They measure fit, not independent dimensional accuracy.
The side camera measures how much of each shutter is visible over the lip.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

import numpy as np
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh

from assembly import shared,specific
from contacts import points
from edition import ASSETS,TRACK
from grid import GRID
from ray_tree import read_block
from track_projection import lens,project,side_lens
from track_glb_check import decode

HERE=Path(__file__).resolve().parent
# Pairs of inboard and outboard points on the forward edge, traced at
# 0.75 scale in the 2700 x 1800 original, crop origin (604,477).
TRACE=np.array([
    [[347,318],[346,351]],[[321,308],[324,358]],[[298,294],[300,363]],
    [[274,282],[279,367]],[[249,275],[253,369]],[[225,277],[227,371]],
    [[200,277],[203,374]],[[175,281],[179,378]]],float)


def scene_from(vertices,faces):
    scene=EmbreeScene()
    mesh=TriangleMesh(scene,np.ascontiguousarray(vertices[:,:3],'f'),
                      np.ascontiguousarray(faces,'i'))
    return scene,mesh


def hits(scene,origins,direction):
    a,b=np.broadcast_arrays(origins,direction)
    return scene.run(np.ascontiguousarray(a,'f'),np.ascontiguousarray(b,'f'),output=1)


def depths(scene,sample):
    hit=hits(scene,sample,[0.,-1.,0.])
    if np.any(hit['primID']<0):raise ValueError('No surface at panel test point')
    return hit['tfar'].astype(float)


def glb_scene(binary):
    doc,views=decode(binary)
    def read(index):
        a=doc['accessors'][index]
        dtype={5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
        return np.frombuffer(views[a['bufferView']],dtype=dtype).reshape(-1,3)
    vertices=[];faces=[];offset=0
    for mesh in doc['meshes']:
        for p in mesh['primitives']:
            v=read(p['attributes']['POSITION'])*1000.
            if v[:,0].min()>1000 or v[:,0].max()<300:continue
            f=read(p['indices']).astype('i')
            vertices.append(v)
            faces.append(f+offset)
            offset+=len(v)
    return scene_from(np.concatenate(vertices),np.concatenate(faces))


def measure(c):
    high=next(v for v in json.loads((HERE/'support_views.json').read_bytes()) if v['id']==c.id)
    side=next(v for v in json.loads((HERE/'bahrain.json').read_bytes())['studies'] if v['id']==c.id)
    parts=shared()+specific(c)
    v,f,tag=points(c,parts)
    scene,mesh=scene_from(v,f)
    names=np.array([p.name for p in parts])
    indices=np.flatnonzero(names=='Extractor shutter')
    banks={-1:[],1:[]}
    for ix in indices:
        a=v[f[tag==ix].reshape(-1),:3]
        banks[int(np.sign(a[:,2].mean()))].append(a)
    if [len(g) for g in banks.values()]!=[8,8]:
        raise ValueError('Expected eight shutters on each shoulder')
    corners=[];samples=[]
    for side_sign,bank in banks.items():
        for a in sorted(bank,key=lambda v:v[:,0].mean()):
            x,y,z=a.T
            cut=np.abs(z)
            # The free edge of each shutter rolls back into its throat.
            # Pick the forward-most vertex on each short end.
            edge=[]
            # Use the span at the mouth, not the aft end. The aft
            # corners sweep outward as the cover widens downstream.
            mouth=x<x.min()+8.
            for pos in (cut[mouth].min(),cut[mouth].max()):
                section=a[mouth&(np.abs(cut-pos)<1.8)]
                edge.append(section[np.argmin(section[:,0]-.21*section[:,1])])
            if side_sign<0:corners.append(edge)
            for u in (.34,.56,.78):
                samples.append([x.min()+27.,970.,side_sign*(cut.min()+u*np.ptp(cut))])
    # No backgrounds, carbon beds or adjacent parts are counted here.
    def count(hit):
        visible=hit['primID']
        owner=tag[visible[visible>=0]]
        return int(np.count_nonzero(np.isin(owner,indices)))
    uv,o,back,k=side_lens(c,side)
    yy,xx=np.mgrid[25:230:237j,240:760:600j]
    pp=np.stack((xx,yy),axis=-1).reshape(-1,2)
    origins=(pp-o)@(uv/k**2)+10000.*back
    exposed=count(hits(scene,origins,-back))
    centre,frame,back,d,scale,o=lens(high['lens'])
    ratio=np.array(high['frame'])/[2700.,1800.]
    yy,xx=np.mgrid[477:1041:340j,604:1600:600j]
    pp=np.stack((xx,yy),axis=-1).reshape(-1,2)*ratio
    direction=(pp-o)/scale@frame-d*back
    above=count(hits(scene,centre+d*back,direction))
    target=(TRACE/.75+[604.,477.])*ratio
    estimate=project(high['lens'],np.array(corners).reshape(-1,3)).reshape(target.shape)
    delta=np.linalg.norm(estimate-target,axis=2)
    data=dict(code='AMR26',bladesPerBank=8,supportFrame=high['frame'],
              target=target.round(3).tolist(),actual=estimate.round(3).tolist(),
              meanCornerPx=round(float(delta.mean()),4),maxCornerPx=round(float(delta.max()),4),
              visiblePixels=dict(side=exposed,sideWindow=[600,237],above=above,aboveWindow=[600,340]))
    return data,np.array(samples),depths(scene,np.array(samples))


def run(track):
    if not TRACK:raise ValueError('Set ATELIER_SERIES=track')
    c=next(car for car in GRID if car.id=='aston_martin')
    data,samples,reference=measure(c)
    binary=(track/'GLB'/'AMR26.glb').read_bytes()
    mobile=(ASSETS/'Atelier.mesh').read_bytes()
    v,f=read_block(mobile,GRID.index(c)+1)
    app,mesh=scene_from(v[:,:3].astype('f')/8.,f)
    glb,extra=glb_scene(binary)
    difference=np.stack((depths(app,samples)-reference,depths(glb,samples)-reference))
    data.update(scope=__doc__,mesh=sha256(mobile).hexdigest(),glb=sha256(binary).hexdigest(),
                raysPerExport=len(samples),columns=['iOS','GLB'],
                maxVerticalDeltaMm=np.max(abs(difference),axis=1).round(5).tolist())
    print(data['visiblePixels'],data['meanCornerPx'],data['maxCornerPx'],data['maxVerticalDeltaMm'])
    assert np.max(abs(difference))<.7
    assert data['visiblePixels']['side']<500 and data['visiblePixels']['above']>12000
    assert data['meanCornerPx']<3. and data['maxCornerPx']<5.
    (track/'Checks'/'Shutters.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('track',type=Path)
    run(p.parse_args().track)
