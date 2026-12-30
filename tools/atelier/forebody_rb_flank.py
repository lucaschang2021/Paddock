"""RB22 outer cheek and cowl retention points, in the original fixture.

The crest tucks inboard, the low return moves out, and both fade away
before the rear rail. Retain every x station, the cooler inlet and all
inner socket tooling. The transverse ordinates are a photographic fit.
"""
from dataclasses import replace
from hashlib import sha256
import numpy as np
from bodywork import fastening
from geometry import Assembly, sample
from track_sills import join

CODE = 'RB22'
PANELS = (42,106)
FAST = ((31,10),(31,14),(31,18),(31,22),(31,26),(36,9),(40,9),(44,10),(48,11))
# The fifth screw lies outside the affected interval. Retain the original
# aft sill coordinate of the separate two-piece quarter-turn heads.
SLOTS = (0, *range(1,13), *range(16,28), *range(40,54))
IDS = tuple(i+j for i in PANELS for j in SLOTS)

# Rows 8..16 of the original cubic control net. Each column follows the
# local section, starting on the inner crown, over the ridge and around
# the underside. Values are millimetre offsets, reflected across y=0 in
# Blender (z=0 in the source frame). Never scale a socket or a fastener.
COLUMNS = [6,5,4,3,2,1,0,23,22,21,20,19,18,17,16]
WIDTH = np.array([
    [-4.36, -20.36, -34.03, -51.35, -63.33, -66.27, -63.95, -49.66, -21.3, 14.29, 30.96, 19.5, 7.75, 0., 0.],
    [-6.39, -42.81, -70.37, -100.21, -117.38, -119.94, -111.62, -85.58, -26.54, 30.99, 46.28, 23.1, 7.6, 0., 0.],
    [-7.6, -52.65, -86.91, -122.85, -142.41, -143.47, -131.11, -102.36, -33.43, 25.23, 37.68, 13.92, 4.16, 0., 0.],
    [-7.83, -52.28, -86.95, -123.12, -142.38, -141.55, -127.07, -98.74, -30.84, 20.51, 29.82, 7.95, 2.12, 0., 0.],
    [-7.59, -51.0, -84.84, -119.99, -138.47, -137.02, -121.76, -93.4, -27.49, 20.73, 29.67, 8.13, 2.08, 0., 0.],
    [-6.82, -43.81, -73.52, -104.25, -120.01, -116.7, -100.84, -73.41, -13.29, 25.36, 30.66, 9.74, 2.44, 0., 0.],
    [-6.46, -37.32, -63.47, -91.01, -105.21, -100.47, -84.24, -58.64, -6.18, 22.8, 27.0, 8.79, 2.4, 0., 0.],
    [-4.51, -23.27, -40.47, -58.58, -67.42, -61.35, -46.69, -29.0, 2.86, 11.53, 12.02, 1.74, 0.22, 0., 0.],
    [-1.29, -7.32, -12.71, -18.08, -20.26, -17.25, -10.66, -4.98, 2.81, 0.83, 0.52, -1.67, -0.81, 0., 0.],
])
HEIGHT = np.array([
    [0., -0.23, -0.7, -1.4, -2.39, -3.01, -11.24, -18.96, -30.8, -56.43, -63.35, -49.0, -32.71, -17.02, -4.07],
    [0., -0.98, -2.92, -5.85, -11.19, -16.42, -27.05, -36.23, -32.5, -32.66, -40.46, -34.0, -20.75, -11.5, -2.75],
    [0., -1.75, -5.26, -10.53, -20.7, -31.33, -44.69, -55.5, -39.84, -19.69, -12.63, -10.0, -8.3, -4.6, -1.1],
    [0., -1.95, -5.85, -11.7, -23.19, -35.41, -48.89, -59.52, -39.74, -13.21, -4.93, -2.0, -1.66, -0.92, -0.22],
    [0., -1.87, -5.62, -11.23, -22.4, -34.44, -47.59, -57.94, -38.59, -12.09, -3.81, -1.0, -0.83, -0.46, -0.11],
    [0., -1.62, -4.86, -9.71, -19.51, -30.23, -42.02, -51.33, -34.49, -10.92, -3.43, -1.0, -0.83, -0.46, -0.11],
    [0., -1.23, -3.69, -7.37, -14.98, -23.49, -33.19, -40.9, -28.24, -9.93, -3.84, -2.0, -1.66, -0.92, -0.22],
    [0., -0.82, -2.46, -4.91, -10.2, -16.34, -23.13, -28.51, -19.54, -5.79, -1.23, 0., 0., 0., 0.],
    [0., -0.27, -0.82, -1.64, -3.54, -5.87, -8.52, -10.62, -7.5, -2.24, -0.41, 0., 0., 0., 0.],
])


def mould(p):
    net, steps, around = p.data
    assert p.name=='Sidepod and radiator throat' and p.group in (3,4)
    assert net.shape==(20,24,3) and steps==5 and around==3
    s=-1 if p.group==3 else 1
    assert np.all(net[:,:,2]*s>0)
    field=net.copy()
    field[8:17,COLUMNS,2]+=s*WIDTH
    field[8:17,COLUMNS,1]+=HEIGHT
    assert np.array_equal(net[:8],field[:8]) and np.array_equal(net[17:],field[17:])
    assert np.array_equal(net[:,7:16],field[:,7:16])
    return replace(p,data=(field,steps,around))


def stamp(p):
    if p.kind=='skin':
        return sha256(np.ascontiguousarray(p.data[0])).hexdigest()
    assert p.kind=='rod'
    start,end,r1,r2,n=p.data
    return sha256(np.array([*start,*end,r1,r2,n],dtype='<f8')).hexdigest()


def equipment(c, skin):
    """Reinstall the hardware in the same order the original jig used."""
    bare=replace(skin,seams=())
    xyz,normals,_=sample(bare)
    batch=Assembly()
    batch.group=skin.group
    for i,j in FAST:
        fastening(batch,xyz[i,j],normals[i,j]*np.sign(normals[i,j,1]))
    assert len(batch.pieces)==27
    screws=dict(enumerate(batch.pieces,1))
    batch=Assembly()
    batch.group=skin.group
    join(batch,c,-1 if skin.group==3 else 1,bare)
    assert bare.seams==skin.seams and len(batch.pieces)==14
    screws.update(enumerate(batch.pieces,40))
    return screws


def apply(c, parts):
    assert c.code==CODE
    revised=list(parts)
    for i in PANELS:
        old=parts[i]
        new=revised[i]=mould(old)
        for j,p in equipment(c,new).items():
            q=parts[i+j]
            assert (p.name,p.group,p.kind,p.material)==(q.name,q.group,q.kind,q.material)
            if j in SLOTS:
                revised[i+j]=p
            else:
                assert p.kind=='rod' and np.allclose(p.data[:2],q.data[:2],atol=1.e-7,rtol=0)
    assert tuple(i for i,p in enumerate(revised) if p is not parts[i])==IDS
    return revised
