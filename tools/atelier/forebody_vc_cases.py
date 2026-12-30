"""VCARB-03 optional paired horizontal cases seen at the Bahrain test.

The race configuration and all eight existing side-cover parts stay intact.
Only the new inboard planes are relieved, against the two convex windows
in SEATS. The dark, nearly uniform tip is closed with a narrow rolled edge.
The photograph does not establish the purpose or any internal hardware.
"""
from dataclasses import replace

import numpy as np


CODE = 'VCARB-03'
ROOT = 196
IDS = (1107, 1108)
SEATS = {1107: 241, 1108: 245}
# Absolute Z at the mounting plane and outer end, nominal bevel, X/Y datum.
FORM = (188.03, 282.35, 1.83, 255., 925.)

# Cubic section in the car X/Y plane, mm. Start at the swept upper tail
# and return along the underside. Keep the small hollow below the tail.
SECTION = (
    (321, 939), (317, 943.5), (303, 947), (281, 949.5), (255, 949.5),
    (231, 947), (213, 941), (201, 933), (198, 926), (204, 916),
    (215, 908), (234, 902), (252, 899), (266, 900), (273, 905),
    (280, 914), (286, 927), (294, 935), (306, 937), (318, 938),
)


def poles(form=FORM):
    root, end, bevel, cx, cy = form
    section = np.asarray(SECTION, float)
    tangent = np.roll(section, -1, axis=0)-np.roll(section, 1, axis=0)
    normal = tangent[:, ::-1]*[1., -1.]/np.linalg.norm(tangent, axis=1)[:, None]
    # The chord is concave at the tail. A scaled-down end section would
    # turn the edge back out there. Inset along the local section normal.
    normal[[18, 19, 0, 1, 2]] *= np.array([.86, .58, .81, .66, .84])[:, None]
    # Span, sweep, rise, chord and thickness scales, edge inset.
    stations = (
        (root,       12., -2.,  .90,  .79, 0.),
        (root+1.25,  12., -2.,  .92,  .81, 0.),
        (root+6.,     8., -1.5, .96,  .95, 0.),
        (208.,        6.,  -.7, .95, 1.01, 0.),
        (232.,       4.5,  0.,  .96, 1.,   0.),
        (260.,       2.5,  0., .985, 1.,   0.),
        (end-5.,      0.,  0.,   1., 1.,   0.),
        (end-2.,      0.,  0.,   1., 1.,   0.),
        (end-1.2,     0.,  0.,   1., 1.,   .13),
        (end-.35,     0.,  0.,   1., 1.,   .75),
        (end-.07,     0.,  0.,   1., 1.,   1.44),
        (end,         0.,  0.,   1., 1.,   bevel),
    )
    assert np.all(np.diff([s[0] for s in stations]) > 0.) and bevel > 1.44
    rows = []
    for z, dx, dy, width, height, inset in stations:
        x, y = (section-inset*normal).T
        rows.append(np.column_stack((cx+dx+(x-cx)*width, cy+dy+(y-cy)*height,
                                     np.full(len(section), z))))
    return np.stack(rows)


def parts(car, stock, form=FORM):
    """Return just the two additions, indexed locally before the common pack."""
    assert car.code.replace(' ', '-') == CODE and stock[ROOT].name == 'Roll hoop intake'
    assert len(stock) == IDS[0]
    net = poles(form)
    result = {}
    for i, side in zip(IDS, (-1., 1.), strict=True):
        seat = stock[SEATS[i]]
        cover = stock[SEATS[i]-1]
        assert seat.name == 'Intake access window' and cover.name == 'Intake access bezel'
        assert cover.group == 5 and cover.material == 0 and cover.kind == 'skin'
        assert np.all(seat.data[0][:, :, 2]*side > 0.)
        result[i] = replace(cover, name='Horizontal case', packed_fan=True,
                            data=(net*[1., 1., side], 3, 3))
    return result
