"""Four reversible roll-hoop opening revisions, without a new tessellation.

Indices refer to the original, constructor-specific part arrays. Keep the
axial profile, the twelve-station topology, the crown and the aft socket.
Re-loft each internal divider onto the new skin before machining its ends.
"""
from dataclasses import replace
import numpy as np
from geometry import Assembly
from track_rollover import internals


MODELS = {
    'MAC-26': (186, 237, 2, 27.2,
        (0, -9, -16, -22, -27, -30.2, -31.5, -27.9, -23.1, -18.05, -12.5, -6.4, 0)),
    'VCARB-03': (196, 254, 2, 37.5,
        (0, -7.93, -15.36, -21.7, -26.19, -27.8, -24.88, -19.45, -14.27, -2.59, 9.22, 7.41, 0)),
    'FW48': (182, 238, 3, 23.6,
        (0, -7.72, -15.53, -23.57, -29.37, -31.28, -29.45, -27.2, -26.75, -25.36, -21.65, -12.53, 0)),
    'MCL40': (186, 237, 2, 18.2,
        (0, -10.51, -20.04, -27, -28.63, -24.03, -16.65, -10.13, -6.45, -5.04, -3.98, -2.2, 0)),
}
WEIGHT=(.55,.84,.972,1.,1.,1.,.96,.595,.115,0.,0.,0.)
YPOWER=(.75,.92,1.,1.,1.,1.,.87,.41,.053,0.,0.,0.)
def reshape(p,coef,rise):
    net,n,m=p.data; a=net.copy()
    t=np.arange(24);idx=np.minimum((t+6)%24,(18-t)%24)
    h=(net[:,:,1].max(1)[:,None]-net[:,:,1])/np.ptp(net[:,:,1],axis=1)[:,None]
    a[:,:,1]+=np.array(YPOWER)[:,None]*rise*h
    a[:,:,2]+=np.array(WEIGHT)[:,None]*np.asarray(coef)[idx]*np.sign(net[:,:,2])
    return replace(p,data=(a,n,m))


def ids(code):
    lip, first, count = MODELS[code][:3]
    return [lip, *range(first, first+count)]


def apply(car, parts):
    key = car.code.replace(' ', '-')
    if key not in MODELS:
        return parts
    lip, first, count, height, widths = MODELS[key]
    assert parts[lip].name == 'Roll hoop intake'
    old = parts[lip].data[0]
    revised = parts.copy()
    revised[lip] = reshape(parts[lip], widths, height)
    new = revised[lip].data[0]
    assert new.shape == (12,24,3) and np.array_equal(old[:,:,0], new[:,:,0])
    assert np.array_equal(new[9:], old[9:])
    assert np.allclose(new[:,:,1].max(1), old[:,:,1].max(1))
    g = Assembly()
    g.group = 5
    internals(g, car, revised[lip])
    assert len(g.pieces) == count
    for i, item in enumerate(g.pieces, first):
        p = parts[i]
        assert (item.name,item.group,item.material) == (p.name,p.group,p.material)
        revised[i] = item
    return revised
