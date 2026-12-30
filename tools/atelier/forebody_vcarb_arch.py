"""VCARB 03 front supports, local coordinates in mm, Y up.

Keep the complete bearing face, curved shoe and nose attachment. The web
is wider on its inside, with an aft sweep that clears the centre flap.
Do not move a wing pivot or alter the oval port to change the projection.
"""
from dataclasses import replace
from hashlib import sha256
import numpy as np

CODE='VCARB-03'
LEGS=(940,959)
FEET=(996,1009)

# Deltas on three successive sections. Aft travel, leading-edge setback,
# inward sweep, inner build, outer build. The two sides retain their own
# original incidences and control point order.
ROWS=((17.,-2.,1.7,4.6,1.6),
      (24.7,3.,3.,6.9,1.),
      (12.6,-.6,2.85,6.65,.35))


def identity(p):
    assert p.kind=='skin'
    return sha256(np.ascontiguousarray(p.data[0])).hexdigest()


def form(part):
    a,steps,around=part.data
    assert part.name=='Nose pylon' and a.shape==(8,14,3)
    b=a.copy()
    sign=np.sign(a[0,:,2].mean())
    for row,(aft,lead,sweep,inside,outside) in enumerate(ROWS,3):
        x,_,z=a[row].T
        u=(x-x.min())/np.ptp(x)
        v=(z*sign-(z*sign).min())/np.ptp(z)
        b[row,:,0]+=aft*u+lead*(1.-u)
        b[row,:,2]+=sign*(outside*v-inside*(1.-v)-sweep*u)
    assert np.array_equal(a[:3],b[:3]) and np.array_equal(a[6:],b[6:])
    assert np.array_equal(a[:,:,1],b[:,:,1])
    return replace(part,data=(b,steps,around))


def installed(car,parts):
    assert car.code.replace(' ','-')==CODE
    result=list(parts)
    for i,j in zip(LEGS,FEET,strict=True):
        assert parts[j].name=='Pylon shoe return' and parts[i].group==parts[j].group==1
        result[i]=form(parts[i])
    assert [i for i,p in enumerate(result) if p is not parts[i]]==list(LEGS)
    return result
