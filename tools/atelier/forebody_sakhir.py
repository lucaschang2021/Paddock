"""Removable airbox foils seen on the two Sakhir test cars.

Coordinates in mm, +X rearwards, Y upwards. Each half is made from one
periodic cubic skin. The heel is oversize here for the final CAD trim.
The original assembly is immutable. Bahrain replaces the two high curled
RB22 vanes and adds the separate side pair on the VF-26.
"""
import numpy as np
from geometry import Assembly

FOIL = 'Sakhir airbox foil'
# Mid-chord x, height at inner end, outer span, chord, full depth,
# rise and sweep towards tip, height difference from nose to tail.
SPEC = {
    'RB22': (260., 879., 245., 162., 40., .6, 4., -1.4),
    'VF-26': (334., 912., 254., 163., 43., -2., 8., -2.2),
}
SEATS = {'RB22': (177, 176), 'VF-26': (210, 209)}
REMOVE = {'RB22': (230, 231), 'VF-26': ()}


def blade(code, sign, mobile=False):
    assert sign in (-1, 1)
    x, y, z, chord, depth, rise, sweep, incidence = SPEC[code]
    theta = np.arange(28)*np.pi/14.
    u = .5-.5*np.cos(theta)
    # Rounded leading edge and progressive thinning aft, including
    # a finite radius around the return on the outboard end cap.
    f = np.sin(theta)*(1.19-.64*u-.39*u**2)
    f /= np.max(f)
    rings = []
    for at, c, d, radius in [(85.,1.065,1.08,0.), (120.,1.045,1.048,0.),
                             (155.,1.02,1.02,0.), (.79*z,1.,1.,0.),
                             (z-13.,.994,.991,0.), (z-1.15,.988,.984,0.),
                             (z-.42,.988,.984,.06), (z,.988,.984,.55)]:
        span = (at-130.)/(z-130.)
        X = x+span*sweep+(u-.5)*(chord*c-1.7*radius)
        Y = y+span*rise+incidence*(u-.5)-sign*f*(.5*depth*d-radius)
        Y += .65*np.sin(np.pi*u)
        rings.append(np.stack([X, Y, np.full_like(theta, sign*at)], 1))
    a = Assembly()
    a.group = 5
    a.skin(FOIL, 0, rings, steps=2 if mobile else 4, around=2 if mobile else 3, packed_fan=True)
    return a.pieces[0]

def stock(parts, code):
    at = [i for i, p in enumerate(parts) if p.group == 5 and p.name == 'Airbox horn']
    assert len(at) == len(REMOVE[code])
    if at:
        net = np.concatenate([parts[i].data[0] for i in at]).reshape(-1, 3)
        assert net[:, 1].min() > 952. and np.max(abs(net[:, 2])) < 174.
    return at


def pair(car, parts, mobile=False):
    code = car.code
    assert code in SPEC
    assert tuple(parts[j].name for j in SEATS[code]) == ('Roll hoop intake', 'Engine cowling')
    old = stock(parts, code)
    assert not old or tuple(old) == REMOVE[code]
    return [blade(code, sign, mobile) for sign in (-1, 1)]
