"""Precompute soft floor shadows from each actual assembly using Embree.

The turntable is static and only the eye moves. R8 is sufficient for its
smooth, scalar light loss. Projection and the mirror pass still run live.
"""
from argparse import ArgumentParser
import math
from time import monotonic

import numpy as np
from scipy.ndimage import gaussian_filter
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh

from assembly import shared, specific
from grid import GRID
from sculpt import ASSETS, combine, model, place


WIDTH, HEIGHT = 512, 256
# Centre, focus, span in millimetres and relative contribution to floor light.
# Same lamps as photography.py, transformed to the +Y-up model space.
LAMPS = (
    ((-500,4330,2550),(-350,410,0),(5500,1480),.44),
    ((1850,3660,-3050),(-350,410,0),(4150,1450),.31),
    ((-520,4700,-580),(-620,290,0),(5700,112),.12),
    ((-3670,2310,-1710),(-1560,340,0),(2730,770),.13)
)


def unit(v):
    return v / np.linalg.norm(v)


def loss(common, car, per_lamp):
    v,f = combine((common,model(specific(car))))
    scene = EmbreeScene()
    mesh = TriangleMesh(scene,place(v,car),f.astype('i'))
    z,x = np.indices((HEIGHT,WIDTH),dtype='f')
    x = ((x+.5)/WIDTH-.5)*7040
    z = ((z+.5)/HEIGHT-.5)*3520
    # The visible slab enters the slick by 2.5 mm at rest. Cast from just
    # beneath its lowest point, otherwise a contact ray starts *inside* the
    # rubber and measures the distance to the bead instead of the tread.
    o = np.column_stack((x.ravel(),np.full(x.size,-.5,'f'),z.ravel()))
    shadow = np.zeros(len(o),'f')
    total = np.zeros_like(shadow)
    # Stratified rectangular emitters with inverse-square distance and the
    # cosines of both the light normal and the receiving floor's normal.
    for source,aim,span,weight in LAMPS:
        p = np.asarray(source,'f')
        normal = unit(p-aim).astype('f')
        ref = (0,0,1) if source[0]<-3000 else (1,0,0)
        b = unit(np.cross(normal,ref)).astype('f')
        a = np.cross(b,normal)
        scale = np.linalg.norm(p)**2*weight/per_lamp
        for i in range(per_lamp):
            u = ((i+.5)/per_lamp-.5)*span[0]
            w = (((i+.5)*.61803398875)%1-.5)*span[1]
            delta = (p+a*u+b*w-o).astype('f')
            length = np.linalg.norm(delta,axis=1)
            ray = delta/length[:,None]
            energy = scale*np.maximum(0,(ray*normal).sum(axis=1))*ray[:,1]/(length*length)
            shadow += energy*(scene.run(o,ray,query='DISTANCE')<length)
            total += energy
    direct = gaussian_filter((shadow/np.maximum(total,.00001)).reshape(HEIGHT,WIDTH),1.15)
    # Short-range horizon occlusion preserves the small, dense tyre contact
    # patch while allowing reflected light into the larger under-wing gap.
    ring = np.random.default_rng(17).random(len(o),dtype='f')*math.tau
    contact = np.zeros_like(total)
    count = 2*per_lamp
    for i in range(count):
        r = math.sqrt((i+.5)/count)
        angle = ring+i*2.39996323
        d = np.column_stack((r*np.cos(angle),np.full(len(o),math.sqrt(1-r*r),'f'),r*np.sin(angle)))
        hits = scene.run(o,d.astype('f'),query='DISTANCE')
        contact += np.clip(1-hits/415.,0,1)/count
    contact = gaussian_filter(contact.reshape(HEIGHT,WIDTH),.77)
    coverage = 1-(1-direct*.74)*(1-contact*.957)
    coverage *= (np.clip((3520-np.abs(x))/380,0,1)*np.clip((1760-np.abs(z))/295,0,1))
    # Keep a transparent guard texel at the edge of each team's field.
    coverage[[0,-1],:] = 0
    coverage[:,[0,-1]] = 0
    return np.clip(coverage,0,1)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--samples',type=int,default=20,help='Samples per area light')
    opts=parser.parse_args()
    common=model(shared())
    maps=[]
    for car in GRID:
        start=monotonic()
        field=loss(common,car,opts.samples)
        assert np.isfinite(field).all() and field.max()>.94 and field.min()==0
        maps.append(np.rint(255*field).astype('u1').tobytes())
        print(car.code, 'shadow',round(float(field.mean()),4),round(monotonic()-start,2),'s',flush=True)
    assert len(set(maps))==len(GRID)
    (ASSETS/'Atelier.shade').write_bytes(b''.join(maps))
