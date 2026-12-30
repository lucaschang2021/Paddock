"""Lower SF-26 intake fairings, in the car frame (mm).

The side photograph resolves the long tail. The Bahrain near end reveals
its rounded nose, thickness and nearly flat closing face. Keep the intake
surface as the stock for the two new pockets, as in the upper vane pass.
"""
from dataclasses import replace

import numpy as np

from forebody_sf_arch import CODE, LIP

TABS = (251, 253)
IDS = (LIP, *TABS)

# Periodic cubic poles on a 160 mm nominal chord. Start at the trailing
# edge, run over the crown and back under the nose to preserve the seam.
# The last two tightly spaced poles across the seam leave a rolled edge.
SECTION = (
    (160., 6.1), (159.2, 9.2), (129., 14.5), (90., 20.),
    (55., 22.6), (27., 20.7), (11.5, 15.4), (2.5, 8.1),
    (0., -.4), (1.7, -8.3), (10., -12.6), (23., -15.5),
    (41., -16.), (69., -13.8), (111., -6.6), (159.2, 3.),
)

# Span, leading and trailing X, height, thickness ratio, trailing rise.
# The first cap is inside the wall. Pull the tail forward at the inboard
# stations to clear the cowling. Both end faces remain planar.
STATIONS = (
    (72.5, 183., 315., 914.5, 1.05, -3.9),
    (103., 189., 348., 912., 1.05, -4.),
    (155., 202., 363., 905.7, 1.05, -3.),
    (202., 206., 366., 903.8, 1.03, -1.8),
    (224.5, 205., 365., 905., 1.02, -.5),
    (230., 204., 364., 906.3, 1., .6),
)


def poles():
    chord, rise = np.asarray(SECTION).T
    u = chord / chord[0]
    return np.array([np.column_stack((nose + (tail - nose) * u,
                                      height + thickness * rise + lift * u,
                                      np.full_like(u, span)))
                     for span, nose, tail, height, thickness, lift in STATIONS])


def apply(car, parts):
    assert car.code == CODE
    out = parts.copy()
    net = poles()
    for i, side in zip(TABS, (-1., 1.), strict=True):
        part = parts[i]
        assert part.name == 'Airbox horn' and part.kind == 'skin'
        assert part.group == 5 and part.material == 0 and part.packed_fan
        stock, axial, around = part.data
        assert stock.shape == net.shape == (6, 16, 3) and (axial, around) == (3, 2)
        assert np.allclose(stock[-1, :, 2], side * 224., atol=1.e-6)
        out[i] = replace(part, data=(net * [1., 1., side], axial, around))
    return out
