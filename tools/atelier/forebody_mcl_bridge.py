"""MCL40 front bridge. All dimensions in millimetres with Y vertical.

The two fixed supports must stay on the primary foil and outside the
travel of the first moving element. Preserve the complete nose and the
active aero pivots. Fit their load-bearing lands before the curved web.
"""
from dataclasses import replace
from types import SimpleNamespace
import numpy as np

CODE = 'MCL40'
LEGS = (881, 894)
SHOES = (923, 936)
BODY = LEGS+SHOES
PLANE = 864

# Spanwise centres are positive in this table. The two connections on the
# original part have opposite handedness. Never mirror vertex order.
# fraction, chord centre, half span, chord, transverse section width.
SECTIONS = (
    (0.,   -2588.,   142., 38.,    19.),
    (.041, -2589.,   142., 47.246, 25.),
    (.112, -2592.17, 142., 46.332, 23.),
    (.290, -2590.125,144.5,36.990, 18.),
    (.630, -2563.5,  138.5,38.780, 17.),
    (.831, -2561.,    93., 72.306, 19.),
    (.940, -2558.,    78., 98.440, 22.),
    (1.,   -2557.,    71.,104.,    24.),
)


SOCKET = (223.56405832916812, .14107712724956525)


# Half span, longitudinal setback, elevation delta at the leading edge.
# Matched in two views. Preserve the outer endplate joint and both pivots.
EDGE = (
    (0.,   5.7, -18.8),
    (90.,  9.,  -15.),
    (175., 22., -15.),
    (260., 33., -11.),
    (350., 30.,  -2.),
    (430., 37., -10.),
    (510., 28.,  -9.),
    (590., 13.,  -5.),
    (655.,  0.,   0.),
)
BUNDLE = (PLANE,)+BODY


def step(t):
    t = np.clip(t, 0., 1.)
    return t*t*t*(10.-15.*t+6.*t*t)


def spoon(piece):
    """Displace both skins together. Leave the aft mounts in place."""
    from scipy.interpolate import CubicSpline
    net, steps, around = piece.data
    assert (net.shape, steps, around) == ((40, 28, 3), 3, 1)
    span, setback, plunge = np.array(EDGE).T
    z = abs(net[:, :, 2])
    assert abs(z.max()-span[-1]) < 1.e-6
    chord = np.ptp(net[:, :, 0], axis=1, keepdims=True)
    u = (net[:, :, 0]-net[:, :1, 0])/chord
    # Shorter recovery underneath each fixed shoe. Ease the offset back
    # out over the moving flap's full span, keeping the slot clear.
    mix = step((z-137.)/182.)
    ridge = 1.-step((u-.016)/(.545+.482*mix))
    hold = 1.-step((z-28.)/124.)
    x = CubicSpline(span, setback, bc_type='clamped')(z)
    y = CubicSpline(span, plunge, bc_type='clamped')(z)
    # The centre is a single dished section. A fixed-height recess here
    # would flatten the belly and leave a crease across the trailing lip.
    core = CubicSpline([0., .16, .33, .49, .68, .85, 1.],
                       [0., -6., -11.5, -13.25, -7.5, 2.5, -plunge[0]],
                       bc_type=((1, -32.), (1, 92.)))
    out = net.copy()
    out[:, :, 0] += x*ridge
    out[:, :, 1] += y*ridge*(1.-hold)+(plunge[0]+core(u))*hold
    assert np.max(abs(out[[0, -1]]-net[[0, -1]])) < 1.e-7
    assert np.max(abs(out-out[::-1]*[1., 1., -1.])) < 1.e-7
    return replace(piece, data=(out, steps, around))


def arch(piece):
    old, steps, around = piece.data
    assert old.shape == (8, 14, 3) and (steps, around) == (3, 2)
    side = np.sign(old[:, :, 2].mean())
    # Seat the foot on the local gradient of the primary foil. A flat
    # horizontal cut here exits the underside at the trailing corner.
    seat = 118.414
    head, slope = SOCKET
    loft = []
    for (t, x, z, chord, thickness), ring in zip(SECTIONS, old, strict=True):
        along = (ring[:, 0]-ring[:, 0].mean())*chord/np.ptp(ring[:, 0])
        lateral = (ring[:, 2]-ring[:, 2].mean())*thickness/np.ptp(ring[:, 2])
        height = (1.-t)*(seat+.085*along+.082*side*lateral) + t*(head+slope*along)
        loft.append(np.column_stack((x+along, height, side*z+lateral)))
    return replace(piece, data=(np.array(loft), steps, around))


def fittings(items):
    from track_hardware import saddle
    assert items[0].name == 'Survival cell and nose' and items[PLANE].name == 'Main plane'
    out = items.copy()
    out[PLANE] = spoon(items[PLANE])
    for i, j in zip(LEGS, SHOES, strict=True):
        assert items[i].name == 'Nose pylon' and items[j].name == 'Pylon shoe return'
        leg = out[i] = arch(items[i])

        def foot(label, material, rows, steps, around):
            assert (items[j].name, items[j].material) == (label, material)
            assert np.sign(items[j].data[0][:, :, 2].mean()) == np.sign(leg.data[0][:, :, 2].mean())
            out[j] = replace(items[j], data=(np.array(rows), steps, around))

        # The usual return samples the first pole. On a compound seat
        # that pole is inboard on one side and outboard on the other.
        # Take the true sectional station as the mould's height datum.
        net, steps, around = leg.data
        centre = net.copy()
        centre[:, :, 1] = net[:, :, 1].mean(1, keepdims=True)
        saddle(SimpleNamespace(skin=foot), replace(leg, data=(centre, steps, around)))
    for i, j in (LEGS, SHOES):
        mirrored = np.roll(out[j].data[0][:, ::-1], 8, axis=1)*[1., 1., -1.]
        assert np.max(abs(out[i].data[0]-mirrored)) < 1.e-7
    return out
