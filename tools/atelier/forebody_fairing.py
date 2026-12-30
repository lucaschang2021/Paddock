"""Shape the small windward shoulder of the Halo fairing, in millimetres.

The beam and the central post are separate, fixed parts. Only the skin
which meets them changes. One extra clamped cubic span eases its entry
onto the post. Downstream controls and the complete seating of the two
crown vanes are retained, as are the assembly and material identifiers.
"""
from dataclasses import replace
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from forebody_brow import LIP, POST
from geometry import periodic
from track_mould import basis, spline


# Extra stock length, width of the buried section, width at the next
# station. These describe a fairing study, not published car dimensions.
GUIDE = {
    'W17': (23., .62, 1.15),
    'SF-26': (23., .62, 1.15),
    'MCL40': (22., .6, 1.13),
    'RB22': (23., .62, 1.15),
    'AMR26': (21., .56, 1.05),
    'A526': (23., .62, 1.15),
    'FW48': (22., .6, 1.13),
    'VCARB-03': (23., .62, 1.15),
    'VF-26': (19., .52, .88),
    'R26': (23., .62, 1.15),
    'MAC-26': (23., .62, 1.15),
}


def rail(net, index):
    """Axial B-spline on the upper meridian up to its first reversal."""
    knots = spline(len(net))
    t = np.linspace(0, knots[-1], 2048)
    b, _ = basis(knots, t)
    n = net.shape[1]
    assert n in (16, 32)
    index *= n//16
    rows = periodic(n, 1)[0] @ net
    p = b @ rows[:, index]
    last = 1+int(np.flatnonzero(np.r_[np.diff(p[:, 0]) <= 0, True])[0])
    assert last > 600 and np.max(abs(p[:, 2])) < .00001
    return p[:last, 0], p[:last, 1], t[:last]


def extend(post, hood, params):
    length, front, second = params
    assert post.shape == (14, 16, 3) and hood.shape == (13, 16, 3)
    assert 13 <= length <= 25 and .4 < front < .8 and .65 <= second <= 1.2
    x, y, _ = rail(post, 12)
    net = np.concatenate((hood[:1], hood))
    # The first face must finish inside the upright. The second must still
    # be below the skin, the third just above. Use each team's actual
    # tangent and height instead of a shared intercept in chassis space.
    for j, run, width, margin in [(0, length, front, -.8),
                                  (1, length*.4, second, -.32), (2, 0., 1., .5)]:
        p = net[j]
        p[:, 2] *= width
        p[:, 0] -= run
        edge = p[4, 0]
        assert x[0] < edge < x[-1]
        height = p[4, 1]*2/3+(p[3, 1]+p[5, 1])/6
        weight = 1.
        if j == 2:
            a = np.minimum((np.arange(16)-4) % 16, (4-np.arange(16)) % 16)
            weight = np.array([1., 1., .83, .64, .42, .27, .11, .04, 0.])[a]
        p[:, 1] += weight*(np.interp(edge, x, y)-height+margin)
    assert np.array_equal(net[3:], hood[2:]) and np.array_equal(net[2, 12], hood[1, 12])
    assert np.max(abs(net-net[:, (8-np.arange(16)) % 16]*[1., 1., -1.])) < .00001
    return net


def refine_ring(net):
    """Uniform cubic knot insertion, exactly preserving the old surface."""
    assert net.shape[1:] == (16, 3)
    fine = np.empty((len(net), 32, 3))
    following = np.roll(net, -1, axis=1)
    fine[:, 0::2] = (np.roll(net, 1, axis=1)+6.*net+following)/8.
    fine[:, 1::2] = (net+following)/2.
    return fine


@lru_cache(None)
def returns():
    # Distances from the windward contact fit, in 1e-5 mm units. Explicit
    # control offsets avoid a numerical solve at every mobile mesh rebuild.
    data = json.loads(Path(__file__).with_name('forebody_fairing_side.json').read_bytes())
    assert set(data) == set(GUIDE)
    return data


def side(code, base):
    old = refine_ring(base)
    new = old.copy()
    controls = np.array(returns()[code], dtype=float)/1.e5
    assert controls.shape == (7, 12, 2) and np.isfinite(controls).all()
    for j in range(-7, 5):
        d = controls[:, j+7]
        new[1:8, j, 1:] += d
        new[1:8, (16-j) % 32, 1:] += d*[1., -1.]
    # Keep the complete longitudinal parametrisation, upper meridian,
    # bottom, first cap and all aft seat controls.
    assert np.array_equal(new[:, :, 0], old[:, :, 0])
    assert np.array_equal(new[:, 5:12], old[:, 5:12])
    assert np.array_equal(new[:, 24], old[:, 24])
    assert np.array_equal(new[0], old[0]) and np.array_equal(new[8:], old[8:])
    assert np.max(abs(new-new[:, (16-np.arange(32)) % 32]*[1., 1., -1.])) < .00001
    return new


def rolled(code, post, hood):
    assert post.name == POST and hood.name == LIP
    v = extend(post.data[0], hood.data[0], GUIDE[code])
    assert hood.data[2] == 2
    return replace(hood, data=(side(code, v), hood.data[1], 1))


def surface(net, v, u):
    """Return the exact point and its two derivatives at axial v, circular u."""
    t = u-np.floor(u)
    t2 = t*t
    weights = np.array([(1-t)**3, 4-6*t2+3*t2*t, 1+3*t+3*t2-3*t2*t, t2*t])/6.
    slopes = np.array([-(1-t)**2, 3*t2-4*t, 1+2*t-3*t2, t2])/2.
    j = (int(np.floor(u))+np.arange(-1, 3)) % net.shape[1]
    b, d = basis(spline(len(net)), [v])
    columns = net[:, j].transpose(1, 2, 0)
    points = columns @ b[0]
    return weights @ points, weights @ (columns @ d[0]), slopes @ points


def seam(post, lip, z, state):
    # Four coordinates, three equal position constraints, one side plane.
    for _ in range(16):
        p, du, dv = surface(post, *state[:2])
        q, ds, dt = surface(lip, *state[2:])
        r = np.r_[p-q, p[2]-z]
        if np.max(abs(r)) < 1.e-8:
            break
        matrix = np.vstack((np.column_stack((du, dv, -ds, -dt)), [du[2], dv[2], 0., 0.]))
        state -= np.linalg.solve(matrix, r)
        assert 0. < state[0] < len(post)-3 and 0. < state[2] < len(lip)-3
    else:
        raise ValueError('Contact not converged')
    # At the top, u increases towards +Z on the post, -Z on the hood.
    # Compare the two outward normals, not their parameter orientations.
    n1 = np.cross(dv, du)
    n2 = np.cross(ds, dt)
    assert n1[1] > 0. and n2[1] > 0.
    cosine = np.dot(n1, n2)/(np.linalg.norm(n1)*np.linalg.norm(n2))
    angle = np.degrees(np.arccos(np.clip(cosine, -1., 1.)))
    return [float(z), float(p[0]), float(p[1]), float(angle)]


def meridians(post, lip):
    x, y, v = rail(post, 12)
    q, h, u = rail(lip, 4)
    first = int(np.flatnonzero(h > np.interp(q, x, y))[0])
    assert first > 0
    start = np.array([np.interp(q[first], x, v), 12., u[first], lip.shape[1]/4.])
    rows = []
    for sign in (-1., 1.):
        current = start.copy()
        side = [seam(post, lip, z*sign, current) for z in np.arange(0., 6.1, .25)]
        if rows:
            assert np.allclose(np.asarray(rows)[:, 1:], np.asarray(side)[:, 1:], atol=1.e-5, rtol=0.)
            return rows[:0:-1]+side
        rows = side


def trace(post, lip, reach, step=.3):
    """Walk the intersection around the side, including its turn near the tip.

    X and Z can both reverse near the tip. Using either as a monotonic
    parameter there can jump to the opposite side of the fitted lip.
    Project one short step along the previous spatial tangent instead.
    """
    x, y, v = rail(post, 12)
    q, h, u = rail(lip, 4)
    j = int(np.flatnonzero(h > np.interp(q, x, y))[0])
    state = np.array([np.interp(q[j], x, v), 12., u[j], lip.shape[1]/4.])
    direction = np.array([0., 0., 1.])
    origin = surface(post, *state[:2])[0]
    points = []
    for index in range(int(160/step)):
        for _ in range(16):
            p, pu, pv = surface(post, *state[:2])
            q0, qu, qv = surface(lip, *state[2:])
            r = np.r_[p-q0, (p-origin)@direction-(step if index else 0.)]
            if np.max(abs(r)) < 1.e-7:
                break
            mat = np.vstack((np.column_stack((pu, pv, -qu, -qv)),
                             [pu@direction, pv@direction, 0., 0.]))
            state -= np.linalg.solve(mat, r)
            assert 0. < state[0] < len(post)-3 and 0. < state[2] < len(lip)-3
        else:
            raise ValueError('Side contact not converged')
        n1 = np.cross(pv, pu)
        n2 = np.cross(qu, qv)
        n1 /= np.linalg.norm(n1)
        n2 /= np.linalg.norm(n2)
        angle = np.degrees(np.arccos(np.clip(n1@n2, -1., 1.)))
        t = np.cross(n1, n2)
        t /= np.linalg.norm(t)
        direction = -t if t@direction < 0 else t
        origin = p
        points.append(np.r_[index*step, p, angle, state, n1, n2])
        if p[0] >= reach:
            return np.asarray(points)
    raise ValueError('Post-to-cover contact is too short')


def flank(post, lip, positions):
    curve = trace(post, lip, positions[-1]+.3)
    rows = curve[np.argmin(curve[:, 1]):]
    assert rows[0, 1] < positions[0] and np.all(np.diff(rows[:, 1]) > 0.)
    # The walk gives a unique branch. Resolve on precisely the same 50
    # car-space station planes for both the old part and its replacement.
    sampled = []
    for x in positions:
        state = np.array([np.interp(x, rows[:, 1], rows[:, k]) for k in range(5, 9)])
        for _ in range(8):
            p, pu, pv = surface(post, *state[:2])
            q, qu, qv = surface(lip, *state[2:])
            r = np.r_[p-q, p[0]-x]
            if np.max(abs(r)) < 1.e-8:
                break
            mat = np.vstack((np.column_stack((pu, pv, -qu, -qv)), [pu[0], pv[0], 0., 0.]))
            state -= np.linalg.solve(mat, r)
        else:
            raise ValueError('Lateral section failed')
        left, right = np.cross(pv, pu), np.cross(qu, qv)
        cosine = left@right/(np.linalg.norm(left)*np.linalg.norm(right))
        angle = np.degrees(np.arccos(np.clip(cosine, -1., 1.)))
        assert p[2] > 0. and 0. < angle < 90.
        sampled.append([float(x), float(p[1]), float(p[2]), float(angle)])
    return np.asarray(sampled)


def skin_check(base, finished):
    rings, circum = periodic(32, 6)
    b, d = basis(spline(len(base)), np.linspace(0., 8., 129))
    def fields(net):
        p = net.reshape(len(net), -1)
        stations = (b@p).reshape(len(b), 32, 3)
        dv = rings @ (d@p).reshape(len(b), 32, 3)
        du = circum @ stations
        return rings @ stations, np.cross(dv, du)
    x, n = fields(refine_ring(base))
    y, m = fields(finished)
    area = np.linalg.norm(n, axis=2)
    updated = np.linalg.norm(m, axis=2)
    cosine = (n*m).sum(axis=2)/(area*updated)
    stretch = updated/area
    movement = np.linalg.norm(y-x, axis=2)
    assert movement.max() < 3.5 and cosine.min() > .68
    assert .40 < stretch.min() and stretch.max() < 1.9
    return dict(count=int(movement.size), maxMM=float(movement.max()), minCos=float(cosine.min()),
                areaRange=[float(stretch.min()), float(stretch.max())])


def survey(post, before, after, params):
    # Test contact and surface flow on both sides. The outer meridian at
    # 0 mm controls the visible top edge. A physical seam is retained.
    a = np.asarray(meridians(post, before))
    b = np.asarray(meridians(post, after))
    assert a.shape == b.shape == (49, 4)
    assert 0 < b[24, 3] < min(4.8, a[24, 3])
    assert np.all(b[:, 3] < a[:, 3])
    assert abs(b[24, 1]-a[24, 1]) < 18.
    lower, upper = a[24, 1]-50, a[24, 1]+102
    grid = np.linspace(lower, upper, 761)
    def path(net, index):
        x, y, _ = rail(net, index)
        return np.interp(grid, x, y, left=-np.inf, right=-np.inf)
    front = path(post, 12)
    change = np.maximum(front, path(after, 4))-np.maximum(front, path(before, 4))
    assert np.isfinite(change).all() and np.max(abs(change)) < 1.3
    # The new clamped span does not alter the rear seating. Test actual
    # spline coordinates as well as the support of the control points.
    t = np.linspace(7, len(before)-3, 101)
    left = basis(spline(len(before)), t)[0] @ refine_ring(before).reshape(len(before), -1)
    right = basis(spline(len(after)), t+1)[0] @ after.reshape(len(after), -1)
    assert np.max(abs(left-right)) < 1.e-8
    skin = skin_check(extend(post, before, params), after)
    pos = a[24, 1]+np.arange(6., 56.)
    old = flank(post, before, pos)
    new = flank(post, after, pos)
    side_means = [float(q[:, 3].mean()) for q in (old, new)]
    assert side_means[1] < side_means[0]*.68
    side_report = dict(before=old.tolist(), after=new.tolist(), meanDegrees=side_means)
    return dict(before=a.tolist(), after=b.tolist(), minMM=float(change.min()), maxMM=float(change.max()),
                side=side_report, skin=skin,
                centreDegrees=[float(a[24, 3]), float(b[24, 3])],
                meanDegrees=[float(a[:, 3].mean()), float(b[:, 3].mean())])
