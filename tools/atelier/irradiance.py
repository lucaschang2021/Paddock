"""Compute view-independent illumination of each assembled display mesh.

For every vertex, integrate visibility to all of the rectangular fixtures.
The fourth component is transport from nearby painted surfaces at neutral
albedo. The live shader can therefore tint the indirect light again when
the user resprays a car. Specular lighting stays entirely view dependent.
"""
from argparse import ArgumentParser
from hashlib import sha256
import math
import struct
import time

from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
import numpy as np

from mobile_geometry import common as shared, unique as specific
from grid import GRID
from lights import panels, detail_panels
from sculpt import ASSETS, combine, model, place, encode

LIMITS = (6.,6.,6.,4.)


def unit(v):
    return v/np.linalg.norm(v)


def dot(a,b):
    return np.einsum('ij,ij->i',a,b)


def panel_light(scene,origins,normals,panel,count):
    position = np.asarray(panel.source,'f')
    aim = np.asarray(panel.aim,'f')
    z = unit(position-aim)
    y = unit(np.cross(z,np.asarray(panel.axis,'f')))
    x = np.cross(y,z)
    extent = np.asarray(panel.size,'f')
    # Reject vertices whose normal faces away from the entire panel.
    reach = np.abs(normals@x)*extent[0]+np.abs(normals@y)*extent[1]
    front = dot(position-origins,normals) > -.5*reach
    receiver = origins[front]
    n = normals[front]
    sum_light = np.zeros(len(receiver),'f')
    for i in range(count):
        u = ((i+.5)/count-.5)*extent[0]
        v = (((i+.5)*.61803398875)%1-.5)*extent[1]
        line = (position+x*u+y*v-receiver).astype('f')
        length2 = dot(line,line)
        energy = np.maximum(0,dot(line,n))*np.maximum(0,line@z)/(length2*length2)
        # A hit farther away than the sampled point on the emitter does
        # not block that point. Embree's distance is the ray parameter.
        visible = scene.run(receiver,line,query='DISTANCE')>=1.
        sum_light += energy*visible
    light = np.zeros(len(origins),'f')
    # Two cosine terms, inverse-square attenuation, Lambertian reflection
    # and the same -1.7 stop exposure as the default Cycles camera.
    white = np.dot(panel.colour,(.2126,.7152,.0722))
    light[front] = sum_light * (white*2.**-1.7/(math.pi**2*count))
    return light


def transfer(scene,o,n,vertices,faces,lighting,car,count):
    # One bounce, cosine distributed on the receiver's hemisphere. Use
    # the incident energy on the hit triangle, not its displayed colour.
    tags = vertices[:,6].astype('i')%32
    painted = np.isin(tags,[1,2,3,9,10,11,13,15,17,18,19])
    if car.id=='mercedes':
        # Most of this livery is fixed carbon black, not the selected dye.
        painted = ((tags==1)&(vertices[:,0]<-630)&(n[:,1]>.14))|((tags==2)&(n[:,1]>.12))
    outgoing = (lighting.mean(axis=1)*painted)[faces].mean(axis=1)
    # Misses are -1 in Embree. Append a zero-energy entry for open space.
    outgoing = np.append(outgoing,np.float32(0.))
    other = np.zeros_like(n)
    other[:,1] = 1
    other[np.abs(n[:,1])>.94] = (1,0,0)
    tangent = np.cross(n,other)
    tangent /= np.linalg.norm(tangent,axis=1,keepdims=True)
    bitangent = np.cross(n,tangent)
    angle = np.random.default_rng(173).random((len(n),1),dtype='f')*math.tau
    value = np.zeros(len(n),'f')
    for i in range(count):
        radius = math.sqrt((i+.5)/count)
        phi = angle+i*2.39996323
        d = n*math.sqrt(1-radius*radius)+radius*(tangent*np.cos(phi)+bitangent*np.sin(phi))
        ids = scene.run(o,d.astype('f'))
        value += outgoing[ids]
    return value/count


def bake(car,common,common_mask,samples,bounces,raw,index):
    masks = common_mask.copy()
    layout=[]
    variant = model(specific(car),masks,layout)
    check_mesh(raw,index,variant,layout)
    return bake_assembly(car,common,variant,masks,samples,bounces)


def bake_assembly(car,common,variant,masks,samples,bounces):
    vertices,faces = combine([common,variant])
    faces = faces[np.concatenate(masks)].astype('i')
    p = place(vertices,car)*.001
    normals = vertices[:,3:6].copy()
    origins = p+normals*.00085
    scene = EmbreeScene()
    mesh = TriangleMesh(scene,p,faces)
    values = np.zeros((len(p),4),'f')
    for panel in (*panels(),*detail_panels()):
        light = panel_light(scene,origins,normals,panel,samples)
        values[:,:3] += light[:,None]*np.asarray(panel.power,'f')
    values[:,3] = transfer(scene,origins,normals,vertices,faces,values[:,:3],car,bounces)
    assert mesh is not None and np.isfinite(values).all() and values.min()>=0
    # Square-root encoding increases precision in recessed regions.
    packed = np.rint(255*np.sqrt(np.clip(values/LIMITS,0.,1.))).astype('u1')
    # The final four vertices of the common draw form the contact plane.
    split = len(common[0])
    return (packed[:split].tobytes()+bytes(16)+packed[split:].tobytes(),
            np.percentile(values,(50,95,99.9,100),axis=0).round(3))


def check_mesh(raw,index,mesh,layout):
    """Repack using the actual display tessellator. Only AO may differ."""
    assert struct.unpack_from('<4I',raw)==(0x50444631,2,len(GRID)+1,16)
    offset,count,indices,stride=struct.unpack_from('<4I',raw,16*(1+index))
    descriptor,data=encode(mesh,np.zeros(len(mesh[0])),index==0,layout)
    assert descriptor==(count,indices,stride)
    expected=np.frombuffer(data,dtype='<i2',count=count*8).reshape(-1,8)
    packed=np.frombuffer(raw,dtype='<i2',count=count*8,offset=offset).reshape(-1,8)
    assert np.array_equal(packed[:,:7],expected[:,:7]), 'Display positions, normals or materials changed'
    assert raw[offset+count*16:offset+len(data)]==data[count*16:], 'Display topology changed'


def build(output,samples,bounces):
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    binary=bytearray(struct.pack('<4I',0x314C5441,1,len(raw),len(GRID))+sha256(raw).digest())
    mask=[]
    layout=[]
    common=model(shared(),mask,layout)
    check_mesh(raw,0,common,layout)
    for idx,car in enumerate(GRID):
        start=time.monotonic()
        data,stats=bake(car,common,mask,samples,bounces,raw,idx+1)
        binary.extend(data)
        assert (stats[1]>.001).all() and (stats[2]<LIMITS).all()
        print(car.code,round(time.monotonic()-start,2),'s, 50/95/99.9/100%',stats.tolist(),flush=True)
    output.write_bytes(binary)
    print(output,len(binary),'bytes',flush=True)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--samples',type=int,default=32,help='Samples on each rectangle')
    parser.add_argument('--bounce',type=int,default=96,help='Secondary rays per vertex')
    args=parser.parse_args()
    if min(args.samples,args.bounce)<1:
        parser.error('Positive sample counts required')
    build(ASSETS/'Atelier.light',args.samples,args.bounce)
