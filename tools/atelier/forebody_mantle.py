"""W17 removable engine cover, control stations in mm (aft, height, breadth).

The shoulder and crown are separate closed parts. The roll hoop, fins,
monocoque, sidepod, suspension and cockpit seats retain their original nets.
The 1006 mm mould joint is cut after shaping. All interpolated contours share
the original knots. Reference measurements are estimates from photographs.
"""
from dataclasses import replace

import numpy as np


PANELS = (96, 157, 171)

# Half crown. Each row runs from the lower return up to the centre.
# Both vertices at the top of the shoulder meet a single continuous roll.
PROFILE = {
    18: ((511, 599, 670, 728, 781, 828, 861, 883, 889),
         (256, 251, 240, 218, 187, 151, 113, 64, 0)),
    17: ((472, 541, 595, 648, 699, 754, 805, 841, 852),
         (245, 243, 230, 200, 165, 130, 101, 57, 0)),
    16: ((445, 495, 533, 564, 596, 638, 691, 742, 756),
         (233, 231, 214, 183, 148, 117,  90,  54, 0)),
    15: ((450, 489, 516, 538, 561, 585, 618, 657, 668),
         (279, 275, 252, 210, 167, 123,  91,  57, 0)),
    14: ((470, 511, 538, 557, 575, 590, 606, 619, 624),
         (266, 262, 248, 221, 189, 153, 111,  65, 0)),
    13: ((472, 519, 552, 578, 594, 606, 618, 628, 631),
         (263, 260, 247, 225, 197, 162, 126,  76, 0)),
}

# Inset the rear part of the shoulder ledge under the hood. A generous
# overlap is retained under the crown to avoid a second exposed tangent.
TAIL = {
    14: (8., 29.),
    13: (66., 54.),
    12: (138., 45.),
    11: (158., 46.),
    10: (162., 72.),
}


def profile(piece, i):
    old, meridian, step = piece.data
    net = old.copy()
    assert piece.material == 3 and piece.kind == 'skin'
    assert piece.lining == ((4, 8), (6 if i == 171 else 5, 0))
    if i == PANELS[-1]:
        assert net.shape == (29, 32, 3) and piece.name == 'Engine cowling'
        assert piece.seams == ((1006., 2.82, 1.54),)
        for j, (heights, spans) in PROFILE.items():
            net[j, :9, 1:] = np.column_stack((heights, spans))
            net[j, 9:17, 1:] = net[j, 7::-1, 1:]*[1., -1.]
    else:
        assert i in PANELS[:2] and piece.name == 'Cockpit shoulder rail'
        assert net.shape == (25, 20, 3) and not piece.seams
        for j in range(15):
            fall, inset = TAIL[max(10, j)]
            h = old[j, :, 1]
            z = abs(old[j, :, 2])
            net[j, :, 1] -= fall * (.24+.76*(h-380.)/300.)
            slope = 1. + .14*np.clip((h-540.)/145., -.5, 1.) if j >= 11 else 1.
            net[j, :, 2] -= np.sign(net[j, :, 2]) * inset * (z-118.)/(z.max()-118.)*slope
        # Keep the folded return ahead of the 24 mm rear pushrod tunnel.
        # Move the complete closure including the inner lip, rather than
        # pinching only the visible outer row.
        net[:11, :, 0] = 1154. + .55*(old[:11, :, 0]-1154.)
        assert net[:, :, 0].max() < 1320.
    assert np.array_equal(old[19 if i == 171 else 15:], net[19 if i == 171 else 15:])
    return replace(piece, data=(net, meridian, step))


def changes(items):
    panels = {i:profile(items[i], i) for i in PANELS}
    assert np.allclose(panels[96].data[0]*[1, 1, -1], panels[157].data[0])
    return panels
