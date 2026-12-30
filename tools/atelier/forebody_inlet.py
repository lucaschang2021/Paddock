"""VF-26 forward radiator return, millimetres in the original mould frame.

Only the entry is revised. Keep all 24 poles of the exchanger seat, all
fastening stations and the full aft shoulder. The ramp rolls down behind
the inboard corner and fades across the normal of the lower lip. Digital
surface fit from photographs, not a measurement of an internal duct.
"""
from dataclasses import replace
import numpy as np
from track_radiators import _rail, MOUTHS

CODE = 'VF-26'
SHELL = 'Sidepod and radiator throat'
IDS = (43, 124)
# Drop at inboard and outboard end, longitudinal reach at the same ends,
# blend to liner and transverse camber. Preserve the original upper roll.
PROFILE = (49.6, 8.1, -37, 5.4, 24, -21, 16, -4.5, -1.2, -16.5, 1.2, -0.1)
WEIGHT = (0., .46, .95, 1., 1., 1., 1., .29)


def revised(original, params=PROFILE):
    net, steps, around = original.data
    assert original.name == SHELL and original.kind == 'skin' and original.material == 2
    assert net.shape == (20,24,3) and steps == 5 and around == 3
    side = -1 if original.group == 3 else 1
    assert original.group in (3,4) and side == np.sign(net[3,7,2])
    (inside, outside), roof, floor, *_ = MOUTHS['haas']
    assert (inside, outside) == (267,599)
    wz = net[3,:,2]*side
    def vertical(u):
        low = _rail(u, floor)
        return (net[3,:,1]-low)/(_rail(u, roof)-low)
    # Recover the transverse and vertical parameters of the original
    # mildly inclined end ring. No spatial falloff on other body panels.
    v = vertical((wz-inside)/(outside-inside))
    u = np.clip((wz-inside-4.*(v-.5))/(outside-inside),0.,1.)
    v = np.clip(vertical(u),0.,1.)
    lowin, lowout, fore, reach, depth, neck, tilt, dip, shear, angle, fall, reachout = params
    t = 1.-v
    blend = t*t*(3.-2.*t)
    dy = -(lowin*(1.-u)**2 + lowout*u**2 + 4.*u*(1.-u)*dip)*t
    dy += angle*4.*u*(1.-u)*(1.-2.*u)*t+fall*v*(1.-v)*4.*u**2
    dx = fore*(1.-u)**2*blend+reach*u**2*blend-neck*blend*u*(1.-u)*4.
    dx += reachout*v*(1.-v)*4.*u**2
    dz = (depth*blend+tilt*4.*blend*(1.-blend))*(1.-u)**2
    dz += shear*blend*u**2
    shift = np.array([dx,dy,dz*side]).T
    cover = np.clip((.92-v)/.31,0.,1.)
    shift *= (cover*cover*(3.-2.*cover))[:,None]
    field = net.copy()
    field[:8] += np.array(WEIGHT)[:,None,None]*shift
    assert np.array_equal(field[0],net[0]) and np.array_equal(field[8:],net[8:])
    assert np.array_equal(field[:,2:11],net[:,2:11]) and np.max(abs(field-net)) < 51.
    return replace(original,data=(field,steps,around))


def apply(parts):
    assert tuple(i for i,p in enumerate(parts) if p.name==SHELL)==IDS
    result = list(parts)
    for i in IDS:
        result[i] = revised(parts[i])
    old = [parts[i].data[0] for i in IDS]
    new = [result[i].data[0] for i in IDS]
    assert np.allclose((new[0]-old[0])*[1.,1.,-1.], new[1]-old[1], rtol=0, atol=1.e-8)
    return result
