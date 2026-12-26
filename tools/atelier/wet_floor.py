"""Preintegrate lamp visibility at the floor, never the reflected car.

Four emitters have useful low-angle specular paths to the wet portrait set.
The viewer evaluates their microfacet response for the CURRENT viewpoint and
roughness. Only the first-hit visibility of a small area on each lamp is
view-independent. An assembled car has its own six RGBA slices (24 areas).
"""
from hashlib import sha256
import struct
from time import monotonic

import numpy as np
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
from scipy.ndimage import gaussian_filter

from mobile_geometry import common as shared, unique as specific
from grid import GRID
from irradiance import check_mesh
from lights import panel_axes, wet_sources
from sculpt import ASSETS, combine, model, place

WIDTH,HEIGHT,DEPTH = 256,320,6
MAGIC = 0x32545750
SUBDIVISIONS = 6


def probe(scene,origins,panel,u,v,subdivision):
    position = np.asarray(panel.source,'f')
    x,y,_ = np.asarray(panel_axes(panel))
    # The haze lamp is broad across the chassis. The shoulder strip is
    # narrow and upright. Subdivide along the long axis of each source.
    columns,rows = subdivision
    result = np.zeros(len(origins),'f')
    for i in range(SUBDIVISIONS):
        a = ((u+(i+.5)/SUBDIVISIONS)/columns-.5)*panel.size[0]
        for j in range(SUBDIVISIONS):
            b = ((v+(j+.5)/SUBDIVISIONS)/rows-.5)*panel.size[1]
            ray = (position+a*x+b*y).astype('f')-origins
            # Unnormalised direction. A blocker beyond the emitter has no
            # effect on this part of the light, even inside the diffuser.
            result += scene.run(origins,ray,query='DISTANCE')>=1.
    return result.reshape(HEIGHT,WIDTH)/(SUBDIVISIONS**2)


def visibility(common,variant,car):
    vertices,faces = combine((common,variant))
    scene = EmbreeScene()
    mesh = TriangleMesh(scene,place(vertices,car)*.001,faces.astype('i'))
    # A grazing lens magnifies the cross-car direction. A 31 mm cell
    # across the nose would bleed light through a wheel by 15-25 pixels.
    # Sample 8.75 mm transversely and 31.25 mm along the reflected ray.
    z,x = np.indices((HEIGHT,WIDTH),dtype='f')
    xyz = np.stack(((x+.5)*(8./WIDTH)-8.,np.full_like(x,.0025),
                    (z+.5)*(2.8/HEIGHT)-1.4),axis=-1).reshape(-1,3)
    layers = []
    for side in (1,-1):
        back,strip = wet_sources(side)
        for v in range(2):
            layers.append([probe(scene,xyz,back,u,v,(4,2)) for u in range(4)])
        layers.append([probe(scene,xyz,strip,0,v,(1,4)) for v in range(4)])
    values = np.asarray(layers).transpose(0,2,3,1)
    assert mesh is not None and values.shape==(DEPTH,HEIGHT,WIDTH,4)
    assert values.min()==0. and values.max()==1.
    # Smooth in the receiving plane only. Do not blend adjacent lamp patches.
    visible = gaussian_filter(values,(0.,.48,.417,0.))
    return np.rint(visible*255).clip(0,255).astype('u1').tobytes()


def build(destination):
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    output=bytearray(struct.pack('<5I',MAGIC,len(GRID),WIDTH,HEIGHT,DEPTH)+sha256(raw).digest())
    layout=[]
    common=model(shared(),layout=layout)
    check_mesh(raw,0,common,layout)
    for index,car in enumerate(GRID,1):
        start=monotonic()
        layout=[]
        variant=model(specific(car),layout=layout)
        check_mesh(raw,index,variant,layout)
        output.extend(visibility(common,variant,car))
        print(car.code,round(monotonic()-start,2),'s',flush=True)
    destination.write_bytes(output)
    print(destination,len(output),'bytes',flush=True)


if __name__=='__main__':
    build(ASSETS/'Atelier.wet')
