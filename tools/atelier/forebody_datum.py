"""A526 modular upper nose and Halo fit, millimetres, Y up.

Do not move the axle centres, lower nose, endplate joints, monocoque seam,
cockpit mouths or rear fastener datums. Stations are spline controls, not
measured production coordinates. All dimensions refer to the exhibition
model. No other constructor uses this curve.
"""
from dataclasses import replace
import numpy as np

from geometry import sample
from forebody_brow import BOW, POST, LIP, VANE
from forebody_under import NAME as COVER

CODE = 'A526'
LIFT = 44.
# Local part numbers, excluding the 683 shared parts.
SENSOR = (1, 2, 3, 4, 1014, 1015)
ADJUST = (13, 14)
LATCH = (1006, 1007, 1008, 1009, 1010, 1011, 1012, 1013)
SEAT = (17, 18, 25, 35, 36)
NOSE = 'Survival cell and nose'
STATIONS = (0., 12., 53., 55., 30.)
FOOT = -39.
PILLAR = (-34., -28., -14.)
RISE = (.14, .59, .93)
CAMERA = (-43., -1.50, 0.)


def shift(p, delta):
    assert p.kind in ('skin', 'rod')
    d = np.array(delta, float)
    n = 2 if p.kind == 'rod' else 1
    return replace(p, data=(*(v+d for v in p.data[:n]), *p.data[n:]))


def skin(p, v):
    assert p.kind == 'skin' and v.shape == p.data[0].shape
    return replace(p, data=(v, *p.data[1:]))


def nose(p, stations=STATIONS):
    assert p.name == NOSE and p.data[0].shape[1:] == (32, 3)
    v = p.data[0].copy()
    assert np.max(np.abs(v[2:7, 0, 0]-[-2879., -2836., -2465., -2192., -1937.])) < 1.1
    assert len(stations) == 5
    for i, delta in enumerate(stations, 2):
        y = v[i, :, 1]
        # The top pole of a periodic cubic need not lie on its surface.
        knot = (np.roll(y, -1)+4.*y+np.roll(y, 1))/6.
        t = (y-knot.min())/np.ptp(knot)
        # Smoothly turn the lift on at the flank, reaching a constant
        # gradient before the shoulder. Shield the entire keel/pylon seat.
        u = np.maximum(0., t-.44)
        weight = np.where(u < .12, u*u/.24, u-.06)
        weight[17:] = 0.
        centre = (weight[7]+4*weight[8]+weight[9])/6.
        y += delta*weight/centre
    assert np.array_equal(v[7:], p.data[0][7:])
    assert np.array_equal(v[:, 17:], p.data[0][:, 17:])
    return skin(p, v)


def beam(p, height=LIFT, lead=.96):
    assert p.name == BOW and len(p.data[0]) == 19
    v = p.data[0].copy()
    # The first four controls at either side, including the entire
    # support of the end stations, stay in the rear sockets.
    v[4:-4, :, 1] += height
    v[[4, -5], :, 1] -= (1.-lead)*height
    return skin(p, v)


def pillar(p, height=LIFT, dx=PILLAR):
    assert p.name == POST and p.data[0].shape == (14, 16, 3)
    w = p.data[0].copy()
    index = np.arange(16)
    front = (1.-np.sin(index*np.pi/8))*.5
    w[1:4, :, 1] += np.asarray(RISE)[:, None]*height
    w[0, :, 0] += FOOT
    w[1:4, :, 0] += np.asarray(dx)[:, None]*(.40+.60*front)
    w[4:, :, 1] += height
    assert np.array_equal(w[0, :, 1:], p.data[0][0, :, 1:])
    return skin(p, w)


def guide_curve(rail, blade):
    assert blade.name == VANE
    # Follow the rail in section. Both pieces still go through the
    # exact mating cut; the guide is for the unmachined vane alone.
    def support(part):
        rings = sample(replace(part, data=(part.data[0], 40, 2)))[0]
        mid = rings[:len(rings)//2, :, :2].mean(1)
        return mid[:, 0][::-1].copy(), mid[:, 1][::-1].copy()
    a, b = support(rail), support(beam(rail))
    assert np.all(np.diff(a[0]) > 0.) and np.array_equal(a[0], b[0])
    net = blade.data[0].copy()
    # Translate whole sections. A per-pole displacement warps both
    # planar end closures and cannot be sewn as a watertight B-rep.
    net[:, :, 1] += np.interp(net[:, :, 0], a[0], b[1]-a[1]).mean(1)[:, None]
    return skin(blade, net)


def placements(old, new):
    # Evaluate all four tangent frames on the same pair of shells.
    from forebody_cowl import upper
    from geometry import unit
    plan = np.array([[-1771., 0.], [-2588.9, 0.], [-1831., -124.3], [-1831., 124.3]])
    def chart(p):
        rings = sample(replace(p, data=(p.data[0], 44, 16)))[0]
        rings = rings[(rings[:, 0, 0] > -2620.) & (rings[:, 0, 0] < -1750.)]
        assert np.all(np.diff(rings[:, 0, 0]) > 0.)
        x, z = plan.T
        y = upper(rings, x, z)
        assert np.all(y > 150.)
        d = 3.
        dx = upper(rings, x + d, z) - upper(rings, x - d, z)
        dz = upper(rings, x, z + d) - upper(rings, x, z - d)
        normals = unit(np.column_stack((-dx, np.full(len(y), 2.*d), -dz)))
        return np.column_stack((x, y, z)), normals
    a, n = chart(old)
    b, m = chart(new)
    result = dict(mast=float(b[0, 1]-a[0, 1]))
    for j, key in enumerate(('cap', 'left', 'right'), 1):
        x, y, z = np.cross(n[j], m[j])
        s = np.array([[0., -z, y], [z, 0., -x], [-y, x, 0.]])
        r = np.eye(3)+s+(s@s)/(1.+n[j]@m[j])
        assert np.max(abs(r@n[j]-m[j])) < 1.e-10 and abs(np.linalg.det(r)-1.) < 1.e-10
        result[key] = [a[j].tolist(), b[j].tolist(), r.tolist()]
    return result


def seat(piece, frame):
    centre, origin, r = map(np.asarray, frame)
    n = 2 if piece.kind == 'rod' else 1
    assert piece.kind in ('rod', 'skin')
    return replace(piece, data=(*((v-centre)@r.T+origin for v in piece.data[:n]), *piece.data[n:]))


def outfit(items, depths):
    """Seat adjusters and pickups while keeping each small set coaxial."""
    def place(i, p):
        if i in ADJUST:
            assert p.name.startswith('Flush adjuster')
            return seat(p, depths['cap'])
        if i in LATCH:
            assert p.name.startswith('Nose quarter turn')
            return seat(p, depths['left' if i < 1010 else 'right'])
        if i not in SENSOR:
            return p
        if i in (1, 2):
            assert p.name in ('Instrument mast collar', 'Pitot stem')
            v = p.data[0].copy()
            z = np.clip((v[:, :, 1].mean(1)-575.)/(730.-575.), 0., 1.)
            v[:, :, 1] += (depths['mast']+(50.-depths['mast'])*z)[:, None]
            v[:, :, 0] -= 8.*z[:, None]
            return skin(p, v)
        assert p.name.startswith('Pitot ')
        return shift(p, (-8., 50., 0.))
    return [place(i, p) for i, p in enumerate(items)]


def fitted(code, parts, depths=None):
    assert code == CODE and parts[0].name == NOSE
    assert tuple(parts[j].name for j in SEAT) == (BOW, POST, LIP, VANE, VANE)
    body = nose(parts[0])
    if depths is None:
        depths = placements(parts[0], body)
    out = outfit(parts, depths)
    out[0] = body
    for i, name in ((9, 'Nose camera'), (10, 'Camera window')):
        assert parts[i].name == name
        out[i] = shift(parts[i], CAMERA)
    out[17] = beam(parts[17])
    out[18] = pillar(parts[18])
    out[25] = shift(parts[25], (0., LIFT, 0.))
    for i in (35, 36):
        out[i] = guide_curve(parts[17], parts[i])
    if parts[-1].name == COVER:
        out[-1] = shift(parts[-1], (0., LIFT, 0.))
    return out
