"""Visibility of rectangular studio lamps on the concrete under each car.

Use exactly the indexed, quantised triangles and wheelbase of the player.
Slice zero covers integrated diffuse loss (standard and wet) and two local
sky visibility radii. Each remaining slice holds four luminaires tiled 2x2.
The four channels resolve a luminaire along its long axis. The shader can
then integrate the diffuse and glossy shadows separately at the current eye.
"""
from argparse import ArgumentParser
from hashlib import sha256
import math
from pathlib import Path
import struct
from time import monotonic

from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import numpy as np
from scipy.ndimage import gaussian_filter

from grid import GRID
from lights import panels, detail_panels, panel_axes, concrete_panels
from ray_tree import ASSETS, read_block

WIDTH, HEIGHT, DEPTH = 512, 256, 4
MAGIC = 0x324C4650
LIGHTS = tuple(panels()) + tuple(detail_panels())


def slab():
    z,x = np.indices((HEIGHT,WIDTH),dtype='f')
    return np.column_stack((((x.ravel()+.5)/WIDTH-.5)*7.04,np.full(x.size,.00248,'f'),
                            ((z.ravel()+.5)/HEIGHT-.5)*3.52))


def segments(lamp):
    x,y,z = np.asarray(panel_axes(lamp),'f')
    a,b = lamp.size
    if b>a:
        a,b,x,y = b,a,y,x
    for i in range(4):
        yield np.asarray(lamp.source,'f')+x*((i+.5)/4-.5)*a,x*(a/4),y*b,z


def exposure(scene,o,count):
    total = np.zeros((len(LIGHTS),4,len(o)),'f')
    blocked = np.zeros_like(total)
    for k,panel in enumerate(LIGHTS):
        for j,(pos,x,y,z) in enumerate(segments(panel)):
            # Shared exposure, per-watt projected solid angle and incidence.
            factor = (o@(-z)+np.dot(pos,z))*np.dot(panel.colour,(.2126,.7152,.0722))
            factor = np.maximum(factor,0.).astype('f')*(2**-1.7/(math.pi**2*count*4))
            for i in range(count):
                d = pos+x*((i+.5)/count-.5)+y*(((i+.5+j*count)*.61803398875)%1-.5)-o
                length2 = np.einsum('ij,ij->i',d,d)
                energy = factor*np.maximum(0,d[:,1])/(length2*length2)
                # The light is at parameter 1 on this unnormalised ray.
                hit = scene.run(o,d.astype('f'),query='DISTANCE')<1.
                total[k,j] += energy
                blocked[k,j] += energy*hit
    return total,blocked


def horizon(scene,o,count):
    # Start below the slick, not inside its loaded, flattened contact patch.
    o = o.copy()
    o[:,1] = -.0005
    angle = np.random.default_rng(123).random(len(o),dtype='f')*math.tau
    answer = np.zeros((2,len(o)),'f')
    for i in range(count):
        r = math.sqrt((i+.5)/count)
        phi = angle+i*2.39996323
        d = np.column_stack((r*np.cos(phi),np.full(len(o),math.sqrt(1-r*r),'f'),r*np.sin(phi)))
        hits = scene.run(o,d.astype('f'),query='DISTANCE')
        for j,radius in enumerate((.415,.060)):
            answer[j] += np.clip(1.-hits/radius,0.,1.)/count
    return answer


def assembly(index,raw,*,car=None):
    if car is None:car=GRID[index]
    v0,f0 = read_block(raw,0)
    v1,f1 = read_block(raw,index+1)
    vertices = np.vstack([v0,v1])
    faces = np.vstack([f0.astype('i'),f1.astype('i')+len(v0)])
    faces = faces[vertices[faces[:,0],6]%32!=16]
    coords = vertices[:,:3].astype('f')/8000.
    coords[np.isin(vertices[:,6]//32,[8,9]),0] += (3390-car.wheelbase)*.001
    scene = EmbreeScene()
    return scene,TriangleMesh(scene,coords,faces)


def encode(total,blocked,ambient):
    powers = np.asarray([p.power for p in LIGHTS],'f')[:,:2]
    direct = np.einsum('ik,ijn->kn',powers,blocked)/np.maximum(
             np.einsum('ik,ijn->kn',powers,total),1.e-8)
    data = np.zeros((DEPTH,HEIGHT,WIDTH,4),'f')
    x,_,z = slab().T
    edge = (np.clip((3.52-np.abs(x))/.326,0,1)*np.clip((1.76-np.abs(z))/.218,0,1)).reshape(HEIGHT,WIDTH)
    edge[[0,-1],:] = 0.
    edge[:,[0,-1]] = 0.
    for k,row in enumerate((*direct,*ambient)):
        data[0,:,:,k] = edge*gaussian_filter(row.reshape(HEIGHT,WIDTH),.46 if k!=2 else .70)
    assert len(concrete_panels())==4*(DEPTH-1)
    for cell,lamp in enumerate(concrete_panels()):
        i = LIGHTS.index(lamp)
        H,W = HEIGHT//2,WIDTH//2
        y,x = (cell//2%2)*H,(cell%2)*W
        loss = blocked[i]/np.maximum(total[i],1.e-13)
        loss = loss.reshape(4,HEIGHT,WIDTH)*edge
        # 2x2 integral, then a half-texel antialias filter. Zero borders
        # isolate adjacent sources in the same linearly filtered texture.
        small = loss.reshape(4,H,2,W,2).mean(axis=(2,4))
        small = gaussian_filter(small,(0.,.49,.49))
        small[:,[0,-1],:] = 0.
        small[:,:,[0,-1]] = 0.
        data[1+cell//4,y:y+H,x:x+W,:] = small.transpose(1,2,0)
    assert np.isfinite(data).all()
    return np.rint(np.clip(data,0.,1.)*255.).astype('u1')


def save(raw,fields,destination):
    assert len(fields)==len(GRID)==len(set(fields))
    header = struct.pack('<5I',MAGIC,len(GRID),WIDTH,HEIGHT,DEPTH)+sha256(raw).digest()
    destination.write_bytes(header+b''.join(fields))


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--samples',type=int,default=16,help='Rays per quarter of each rectangular lamp')
    parser.add_argument('--output',type=Path,default=ASSETS/'Atelier.shade')
    opts = parser.parse_args()
    if opts.samples<1:
        parser.error('positive sample count required')
    raw = (ASSETS/'Atelier.mesh').read_bytes()
    masks = []
    for index,car in enumerate(GRID):
        start = monotonic()
        scene,mesh = assembly(index,raw)
        total,blocked = exposure(scene,slab(),opts.samples)
        ambient = horizon(scene,slab(),7*opts.samples)
        masks.append(encode(total,blocked,ambient).tobytes())
        assert mesh is not None
        print(car.code,'floor',round(monotonic()-start,2),'s',flush=True)
    save(raw,masks,opts.output)
