"""Local return of the VCARB-03 roll hoop, on the signed Induction skin.

The yellow/black boundary on the painted car is sample 10. Ease that
shoulder out towards the front rim (17) and start the turn away from the
flat roof sooner. Keep the centre controls, wall behind the roll, lower
return, tooling axes and stock cubic parameterisation.
"""
from dataclasses import replace
from hashlib import sha256

import numpy as np

from geometry import Assembly, sample
from track_rollover import internals


CODE = 'VCARB-03'
LIP = 196
IDS = (LIP, 254, 255)
# Checks/VCARB-03-Induction.json, item.net. Do not apply twice or to raw stock.
PARENT = (
    'f200774249d6b7ec30daca31a39fd674efa3c611f1026dee9f48e2a9eb7b6ba9',
    'a74a61915699869ca388633175fe3b1dc47726b5c7d17dc41375078e84bedb2c',
    '6e93ce19045a77205641b9341d2dfe4ea953fe01f27a1ec76d5701454e974dbd',
)

# Stations 1..5 from inside the duct towards the outside. Millimetres.
# Each row: height change at the flank, shoulder lift weight, and changes
# of half width from just below the flank up to the start of the crown.
LANES = (23, 0, 1, 2, 3, 4)
PROFILE = (
    ( 0.0, .36, ( 2.0,  6.0,  6.0,  6.0,   1.0,  -2.0)),
    ( 1.7, .90, ( 4.0, 14.0, 16.0, 15.0,   5.0,  -5.0)),
    (-3.0, 1.0, ( 2.0,  9.5, 11.5, 10.5,   -.5,  -8.0)),
    (-3.0, 1.0, (-2.0,  .25,  3.0,  .25,  -9.5, -15.0)),
    ( 1.0, .95, (-3.5, -2.5, -1.5, -2.5, -12.0, -16.0)),
)


def apply(car, parts):
    if car.code.replace(' ', '-') != CODE:
        return parts
    for index, expected in zip(IDS, PARENT, strict=True):
        if sha256(np.ascontiguousarray(parts[index].data[0])).hexdigest() != expected:
            raise ValueError(f'{CODE} part {index} requires the signed Induction net')
    lip = parts[LIP]
    poles, steps, around = lip.data
    assert lip.name == 'Roll hoop intake' and poles.shape == (12, 24, 3)
    assert (steps, around, lip.lining) == (5, 3, ((2, 8), (3, 4)))
    net = poles.copy()
    for i, (flank, w, widths) in enumerate(PROFILE, 1):
        lifts = (0., flank, -w, 0., 4.4*w, 2.8*w)
        for j, dy, dz in zip(LANES, lifts, widths, strict=True):
            for t, side in ((j, 1), ((12-j) % 24, -1)):
                net[i, t, 1] += dy
                net[i, t, 2] += side*dz
    mirror = net[:, (12-np.arange(24)) % 24] * [1., 1., -1.]
    assert np.allclose(net, mirror, atol=1.e-8, rtol=0.)
    assert np.array_equal(net[:, :, 0], poles[:, :, 0])
    assert np.array_equal(net[:, 5:8], poles[:, 5:8])
    assert np.array_equal(net[6:], poles[6:])
    result = list(parts)
    result[LIP] = replace(lip, data=(net, steps, around))
    before, after = (sample(p)[0] for p in (lip, result[LIP]))
    assert np.array_equal(before[:, 18], after[:, 18])
    assert np.array_equal(before[:, :, 1].max(1), after[:, :, 1].max(1))
    assert np.array_equal(before[30:], after[30:])

    # The original splitter lands use a fraction of the width at sample 13.
    # Re-evaluate both ends against that same section before the seating cuts.
    assembly = Assembly()
    assembly.group = lip.group
    internals(assembly, car, result[LIP])
    for index, blade in zip(IDS[1:], assembly.pieces, strict=True):
        base = parts[index]
        assert (base.name, base.group, base.material) == (blade.name, blade.group, blade.material)
        assert base.data[0].shape == blade.data[0].shape and base.data[1:] == blade.data[1:]
        result[index] = replace(base, data=blade.data)
    return result
