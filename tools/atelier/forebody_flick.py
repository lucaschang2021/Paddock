"""Detachable vane and fairing study for the Bahrain side sheets.

All changes are millimetres on the installed wing, not screen deformations.
A row is a span station. Each column is a delta to an existing analytic
section (chord translation, lift, incidence as a rise, chord length).
The closed outer tip and the mounting plane stay at constant span.
"""
from dataclasses import replace
import numpy as np

VANE = 'Outwash vane'
STEM = 'Endplate fairing stem'
POD = 'Endplate fairing'
SHOE = 'Vane crown fairing'

STATIONS = {
    'FW48': (
        (-73, 1, 37, -42), (-75, 3, 40, -48), (-85, 5, 40, -66),
        (-100, 5, 37, -69), (-109, 3, 31, -52), (-111, 4, 24, -31),
        (-113, 0, 19, -23)),
    'A526': (
        (-5, -5, -20, -7), (-6, -9, -18, -9), (-9, -20, -16, -14),
        (-15, -34, -10, -16), (-19, -42, -8, -8), (-20, -44, -5, -5)),
    'VF-26': (
        (3, 10, 4, 8), (6, 12, 5, 11), (8, 16, 6, 13),
        (14, 23, 5, 17), (18, 25, 3, 17), (21, 23, 2, 14)),
    'MCL40': (
        (-5, 2, -14, 1), (-4, -1, -15, 0), (1, -7, -15, 0),
        (5, -13, -14, 2), (8, -16, -13, 6), (10, -17, -12, 8)),
    'AMR26': (
        (33, 3, -10, 11), (36, 3, -12, 12), (41, 3, -13, 14),
        (53, 3, -14, 15), (67, -1, -12, 15), (76, -5, -9, 14),
        (81, -8, -6, 13)),
    'R26': (
        (-11, 11, -1, -1), (-13, 10, -1, -2), (-16, 5, 1, -5),
        (-18, 0, 3, -7), (-18, -1, 5, -7), (-19, -1, 7, -4),
        (-19, -6, 8, -1))
}

# In the corresponding event photographs these are independent of the vane.
# Joint travel at the outer tip of the stem exactly follows that of the pod.
OFFSETS = {'FW48': (67., 86., 4.), 'AMR26': (89., 9., 17.)}


# Span of each landing plane. The outer face twists over the chord. Leave
# positive stock to both skins, including at the rolled leading edge.
ROOTS = {'A526': 656.1, 'FW48': 662.2, 'VF-26': 659., 'AMR26': 653.3,
         'MCL40': 657.2, 'R26': 657.6}
STEMS = {'FW48': 672., 'AMR26': 660.}


def land(net, radius):
    span = np.abs(net[:, :, 2])
    r = span.min()
    falloff = np.maximum(0., 1.-(span-r)/min(131., np.ptp(span)))
    net[:, :, 2] += np.sign(net[:, :, 2])*(radius-r)*falloff


def adjust(code, item):
    if item.group != 1 or code not in STATIONS:
        return item
    if item.name == VANE:
        net = item.data[0].copy()
        assert net.shape == (len(STATIONS[code]), 13, 3)
        for q, (dx, dy, pitch, stretch) in zip(net, STATIONS[code], strict=True):
            t = (q[:, 0]-q[:, 0].min())/np.ptp(q[:, 0])-.5
            q[:, 0] += dx+stretch*t
            q[:, 1] += dy+pitch*t
        land(net, ROOTS[code])
    elif code in OFFSETS and item.name in (STEM, POD):
        net = item.data[0].copy()
        x, y, z = OFFSETS[code]
        net[:, :, 0] += x
        net[:, :, 1] += y
        radial = np.abs(net[:, :, 2])
        t = (radial-radial.min())/np.ptp(radial) if item.name == STEM else 1.
        net[:, :, 2] += np.sign(net[:, :, 2])*z*t
        if item.name == STEM:
            land(net, STEMS[code])
    else:
        return item
    return replace(item, data=(net, *item.data[1:]))


def crowns():
    from geometry import Assembly
    a = Assembly()
    a.group = 1
    for side in (-1, 1):
        a.loft(SHOE, 0, [
            (-2460., 329., 334., 4., side*699.),
            (-2457., 319., 345., 11., side*699.),
            (-2446., 314., 351., 14., side*699.),
            (-2413., 314., 352., 14., side*699.),
            (-2401., 318., 349., 12., side*699.),
            (-2398., 323., 343., 8., side*699.)], .70, 12, steps=3, around=2)
        # Lean the moulded shoe to follow both gradients of the local foil.
        u = a.pieces[-1].data[0]
        u[:, :, 1] += 7.0+.035*(u[:, :, 0]+2430.)+.17*(side*u[:, :, 2]-699.)
    return a.pieces


def amend(code, items):
    return [adjust(code, item) for item in items]


def installed(code, items):
    if code not in STATIONS:
        return items
    result = amend(code, items)
    if code == 'VF-26':
        result.extend(crowns())
    return result
