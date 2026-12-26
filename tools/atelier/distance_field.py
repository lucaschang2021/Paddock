"""Compact signed distances for off-camera specular occlusion.

Three orthogonal Embree sweeps collect subcell surface points and determine
the union of closed parts at the cell centres by signed crossing counts.
Distance to that cloud approximates distance to the mesh, within the limits
of a 25 mm grid. It is a visual filter, never used for CAD measurement.
"""
from hashlib import sha256
import struct
import time

import numpy as np
from scipy.spatial import cKDTree
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene

from mobile_geometry import common as shared, unique as specific
from grid import GRID
from irradiance import check_mesh
from sculpt import ASSETS,combine,model,place

from edition import TRACK

DIMS=(240 if TRACK else 224,48,88)
MINIMUM=np.array([-3.0 if TRACK else -2.8,0.,-1.1],dtype='f')
STEP=.025
MAGIC=0x31464450


def sweep(scene,axis,subdivision):
    first,second=(axis+1)%3,(axis+2)%3
    nx,ny,nz=DIMS[first],DIMS[second],DIMS[axis]
    i,j=np.indices((nx*subdivision,ny*subdivision)).reshape(2,-1)
    origins=np.zeros((len(i),3),'f')
    origins[:,first]=(i+.5)/subdivision
    origins[:,second]=(j+.5)/subdivision
    origins[:,axis]=-1
    origins=MINIMUM+STEP*origins
    # Besides the centre rays, gather samples between cells for the thin
    # shells. Count only the crossings along the centre ray of each column.
    middle=subdivision//2
    centre=(i%subdivision==middle)&(j%subdivision==middle)
    winding=np.zeros((nx,ny,nz+1),'i')
    cloud=[]
    for _ in range(320):
        rays=np.zeros_like(origins)
        rays[:,axis]=1.
        hits=scene.run(origins,rays,output=1)
        ok=hits['primID']>=0
        if not ok.any():
            break
        i,j,centre,origins=i[ok],j[ok],centre[ok],origins[ok]
        origins[:,axis]+=hits['tfar'][ok]
        cloud.append(origins.copy())
        k=np.rint((origins[centre,axis]-MINIMUM[axis])/STEP).astype(int).clip(0,nz)
        winding[i[centre]//subdivision,j[centre]//subdivision,k]-=np.sign(hits['Ng'][ok,axis][centre]).astype(int)
        origins[:,axis]+=.000015
    else:
        raise ValueError('Excessive ray crossings')
    # An unmatched final crossing can occur at a seam. Defer to the
    # orthogonal sweeps if this ray could not classify the solid.
    count=np.cumsum(winding,axis=2)
    inside=(count[:,:,:-1]>0)&(count[:,:,-1:]==0)
    return np.transpose(inside,np.argsort((first,second,axis))),np.vstack(cloud)


def field(car,common,variant):
    v,f=combine([common,variant])
    p=place(v,car)*.001
    assert np.all(p.min(axis=0)>=MINIMUM-.002) and np.all(p.max(axis=0)<=MINIMUM+STEP*np.array(DIMS))
    scene=EmbreeScene()
    mesh=TriangleMesh(scene,p,f.astype('i'))
    votes=np.zeros(DIMS,np.uint8)
    points=[]
    for axis in range(3):
        inner,cloud=sweep(scene,axis,3)
        votes+=inner
        points.append(cloud)
    assert mesh is not None
    tree=cKDTree(np.vstack(points))
    locations=MINIMUM+(np.indices(DIMS,dtype='f').reshape(3,-1).T+.5)*STEP
    d=tree.query(locations,eps=.08,workers=2,distance_upper_bound=.192)[0].reshape(DIMS)
    signed=np.where(votes>=2,-d,d)
    # Encode -63 mm through +192 mm. More distant space can be stepped
    # through safely, even with a sparse budget of ray samples.
    data=np.clip(np.rint(signed*1000)+63,0,255).astype('u1')
    assert 25000<(data<63).sum()<180000
    return data.transpose(2,1,0).tobytes()


def build(target):
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    payload=bytearray(struct.pack('<5I',MAGIC,len(GRID),*DIMS)+sha256(raw).digest())
    layout=[]
    common=model(shared(),layout=layout)
    check_mesh(raw,0,common,layout)
    for index,car in enumerate(GRID,1):
        start=time.monotonic()
        layout=[]
        variant=model(specific(car),layout=layout)
        check_mesh(raw,index,variant,layout)
        payload+=field(car,common,variant)
        print(car.code,round(time.monotonic()-start,1),'s',flush=True)
    target.write_bytes(payload)
    print(target,len(payload),'bytes',flush=True)


if __name__=='__main__':
    build(ASSETS/'Atelier.field')
