"""Photographic checks for the two SF-26 lower camera fairings.

Picks are in full-resolution source pixels, including the fifth row of
test-1.jpg. Even indices informed the fit. Odd indices check interpolation.
These are manual edge readings, not subpixel measurements of the real car.
The reverse photograph shows only the far fairing. At Suzuka a dark edge
merges with the rear wing and light. Report its discrepancy independently
without assuming the same equipment is visible.
"""
import numpy as np
from scipy.interpolate import LinearNDInterpolator

from geometry import sample
from grid import GRID
from track_projection import project, side_lens
from forebody_sf_pods import CODE, LIP, TABS
from forebody_sf_survey import CROWN, poses
from forebody_sf_vane_survey import FILES_SHA, VIEW, reverse
from forebody_wall_fit import read, digest

SIDE = 'test-1.jpg'
SIDE_SHA = '5263f2d7c12a2e7e911727f67e7069e113230b958c24fb91105915cfaee2ef09'
RECT = ((1700, 220, 2180, 540), (1610, 180, 2150, 540),
        (959, 0, 1601, 428), (444, 18, 558, 94))
UPPER_X = (473.6, 496.7)

# Only the closed rim on the Bahrain near side can be traced all around.
# Elsewhere sample the exposed envelope of the whole fairing.
RIM = (
    (2134,396.5), (2131.5,401), (2128.5,405.5), (2125,411), (2121,416),
    (2117,421), (2113,425), (2109,429), (2105.5,432.5), (2102,433.5),
    (2098,431.5), (2096,428.5), (2095.5,423), (2096,418), (2098.5,413.5),
    (2101,409.5), (2104,405.5), (2108.5,401.5), (2114.5,398.5),
    (2121,396.5), (2127,396),
)
ROOT = (
    (1987,415), (1987,419), (1989,424), (1992,428), (1989,408),
    (1992,401), (1995,397.5), (2000,394.5), (2005,393),
)
NEAR = (
    (2025,393), (2035,393), (2045,393), (2060,393), (2070,394),
    (2080,394), (2090,395), (2100,395), (1998,428.5), (2008,428.5),
    (2020,429), (2030,430), (2040,430), (2050,430.5), (2060,431),
    (2070,431.5), (2080,431.5), (2090,431.5),
)
FAR = (
    (1782,412), (1782.5,404), (1786,397), (1790.5,392.5), (1796,388.5),
    (1801,386.5), (1808,385), (1818,384), (1830,384), (1840,385),
    (1850,385), (1788,418), (1796,418.5), (1807,419), (1818,419),
    (1830,420), (1840,420), (1850,420), (1860,420.5), (1870,420.5),
)
REVERSE = (
    (1420,227), (1440,228), (1460,229), (1480,229), (1500,230),
    (1520,230), (1530,232), (1540,233), (1550,238), (1558,244),
    (1562,251), (1563,259), (1562,267), (1558,273), (1553,279),
    (1545,283), (1535,285), (1520,285), (1500,285), (1480,284),
    (1460,283), (1440,283), (1420,282),
)
PROFILE = (
    (481,1269.5), (484,1268.5), (487.5,1267.5), (490.5,1266.5),
    (495.5,1265.5), (501.5,1264), (506.5,1264), (511.5,1264.5),
    (516,1264.5), (519.5,1265.5), (521.5,1266.5), (522.5,1268.5),
    (522,1270), (520,1272), (516.5,1273), (511.5,1273.5),
    (506.5,1274), (501.5,1274), (496.5,1273.5), (491.5,1272.5),
    (487.5,1271.5), (484.5,1270.5),
)
AMBIGUOUS = (
    (1958,464), (1965,463), (1970,463), (1975,462.5), (1980,462),
    (1985,461.5), (1990,460), (1995,460), (2000,460), (2005,460), (2010,460.5),
)


def side_camera(parts, work):
    # Same orthographic camera as the full-car elevation. Keep the frame
    # origin local. The photograph's vertical offset enters only the reads.
    checks = work / 'checks'
    trace = checks / 'WheelTrace.json'
    camera = checks / 'WheelCamera.json'
    info = read(trace)['cars'][CODE]
    cal = read(camera)
    assert cal['trace'] == digest(trace)
    assert info['file'] == SIDE and info['sha256'] == SIDE_SHA
    assert info['frame'] == [1200, 300] and info['offset'] == 1200
    for end in ('front', 'rear'):
        info[end] = cal['cars'][CODE]['probes'][end]['fitted']
    car, = [c for c in GRID if c.code == CODE]
    uv, origin, back, scale = side_lens(car, info)
    # The registered upper return supplies one local horizontal datum.
    # No change to wheel pose, angle, scale, height, or either geometry.
    assert parts[250].name == 'Intake upper flick'
    x = sample(parts[250])[0][-1] @ uv[0] + origin[0]
    ends = np.array([x.min(), x.max()])
    shift = np.array([(ends - UPPER_X).mean(), 0.])
    row = dict(file=SIDE, sha256=SIDE_SHA, rect=list(RECT[3]), offset=info['offset'],
               uv=uv.tolist(), origin=origin.tolist(), back=back.tolist(), scale=float(scale),
               translation=shift.tolist(), registration='wheel pose, local upper return X',
               upperPickedX=list(UPPER_X), upperProjectedX=ends.tolist(),
               wheelCamera=digest(camera), wheelTrace=cal['trace'],
               front=info['front'], rear=info['rear'])
    return row


def cameras(parts, work):
    axis, housing = reverse(parts)
    crown = sample(parts[LIP])[0][17]
    for i, eye in enumerate((*poses(work), axis)):
        # Preserve the original seven parameters and name the subtraction
        # used for local registration, just as in the vane proof.
        shift = project(eye, crown)[18] - CROWN[i] if i < 2 else np.zeros(2)
        row = dict(file=VIEW[i], sha256=FILES_SHA[i], lens=eye.tolist(),
                   translation=shift.tolist(), rect=list(RECT[i]), offset=0)
        if i < 2:
            row.update(registration='wheel pose, local intake crown', crown=list(CROWN[i]))
        else:
            row.update(registration='housing, intake and wheel', housing=housing)
        yield row
    yield side_camera(parts, work)


def exposed(parts, wall):
    # Each generator exits the intake once, within the first sampled
    # interval. Interpolate the crossing to omit the buried root cap.
    result = {}
    for i in TABS:
        skin = sample(parts[i])[0].copy()
        assert skin.shape == (10, 32, 3)
        a, b = skin[:2]
        gap = abs(skin[:2, :, 2]) - wall(skin[:2, :, :2])
        assert np.all(gap[0] < 0.) and np.all(gap[1] > 0.)
        skin[0] = a + (b - a) * (gap[0] / (gap[0] - gap[1]))[:, None]
        result[i] = skin
    assert np.allclose(result[251], result[253] * [1., 1., -1.], atol=1.e-7, rtol=0.)
    return result


def outline(grid):
    # Sample both extremes at every projected vertex column. Include the
    # same diagonal as sculpt.strip. A convex hull bridges the part's
    # concave shoulders and biases the reverse and installation readings.
    lo, hi = grid[:-1], grid[1:]
    a = np.vstack([p.reshape(-1, 2) for p in (grid, lo, lo)])
    b = np.vstack([p.reshape(-1, 2) for p in (np.roll(grid, -1, 1), hi, np.roll(hi, -1, 1))])
    x = np.unique(grid[:, :, 0])
    left, right = np.minimum(a[:, 0], b[:, 0]), np.maximum(a[:, 0], b[:, 0])
    k, j = np.nonzero((left < right) & (x[:, None] >= left) & (x[:, None] <= right))
    weight = (x[k] - a[j, 0]) / (b[j, 0] - a[j, 0])
    y = a[j, 1] + weight * (b[j, 1] - a[j, 1])
    lower, upper = np.full(len(x), np.inf), np.full(len(x), -np.inf)
    np.minimum.at(lower, k, y)
    np.maximum.at(upper, k, y)
    assert np.isfinite(lower).all() and np.isfinite(upper).all()
    poly = np.vstack((np.c_[x, lower], np.c_[x, upper][::-1]))
    return poly[np.any(poly != np.roll(poly, -1, axis=0), axis=1)]


def nearest(poly, points):
    delta = np.roll(poly, -1, axis=0) - poly
    w = ((points[:, None] - poly) * delta).sum(2) / (delta * delta).sum(1)
    foot = poly + delta * np.clip(w, 0., 1.)[:, :, None]
    distance = np.linalg.norm(foot - points[:, None], axis=2)
    index = np.arange(len(points)), distance.argmin(1)
    return distance[index], foot[index]


def compare(skins, row, regions):
    shift = np.array(row['translation'])
    contours = {}
    detail = {}
    local, raw = [], []
    for name, i, picks in regions:
        if i not in contours:
            p = skins[i].reshape(-1, 3)
            if 'lens' in row:
                xy = project(row['lens'], p)
            else:
                xy = p @ np.array(row['uv']).T + row['origin'] + [0., row['offset']]
            grid = xy.reshape(10, 32, 2)
            contours[i] = (outline(grid), grid[-1])
        poly = contours[i][int(name == 'rim')]
        points = np.array(picks, float)
        dist, foot = nearest(poly - shift, points)
        unshifted, _ = nearest(poly, points)
        local.append(dist)
        raw.append(unshifted)
        detail[name] = dict(part=i, points=foot.round(4).tolist(), errors=dist.round(4).tolist(),
                            bounds=(np.r_[poly.min(0) - shift, poly.max(0) - shift]).tolist(),
                            meanPx=float(dist.mean()), maxPx=float(dist.max()),
                            holdoutPx=float(dist[1::2].mean()), rawMeanPx=float(unshifted.mean()))
    d = np.concatenate(local)
    return dict(regions=detail, count=len(d), meanPx=float(d.mean()), maxPx=float(d.max()),
                fitPx=float(np.concatenate([g[::2] for g in local]).mean()),
                holdoutPx=float(np.concatenate([g[1::2] for g in local]).mean()),
                rawMeanPx=float(np.concatenate(raw).mean()),
                rawHoldoutPx=float(np.concatenate([g[1::2] for g in raw]).mean()))


def assess(old, new, work):
    assert np.array_equal(old[LIP].data[0], new[LIP].data[0])
    # One flank of the outer return in the installed intake, mirrored for
    # both pods. The estimate here does not replace the STEP seat check.
    flank = sample(old[LIP])[0][22:].reshape(-1, 3)
    patch = flank[(flank[:, 2] > 30.) & (flank[:, 1] > 850.) &
                  (flank[:, 0] > 129.) & (flank[:, 0] < 520.)]
    wall = LinearNDInterpolator(patch[:, :2], patch[:, 2])
    before, after = exposed(old, wall), exposed(new, wall)
    regions = (
        (('rim', 253, RIM), ('root', 253, ROOT), ('near', 253, NEAR), ('far', 251, FAR)),
        (('ambiguous', 253, AMBIGUOUS),),
        (('far', 253, REVERSE),),
        (('profile', 251, PROFILE),),
    )
    rows = []
    for i, (row, groups) in enumerate(zip(cameras(old, work), regions, strict=True)):
        assert digest(work.parent / 'shared' / 'reference' / row['file']) == row['sha256']
        l, t, r, b = row['rect']
        assert (r - l) * 2 == (b - t) * 3
        row.update(absoluteRect=[l, t + row['offset'], r, b + row['offset']],
                   scored=i != 1, holdout='odd indices within each region',
                   picked={k: [list(p) for p in points] for k, _, points in groups},
                   before=compare(before, row, groups), after=compare(after, row, groups))
        if i == 1:
            row['restriction'] = 'Rear wing and light overlap. Pod outline not independently resolved.'
        if i == 2:
            row['restriction'] = 'Only the far fairing is visible in this equipment configuration.'
        if row['scored']:
            a, z = row['before'], row['after']
            for metric in ('meanPx', 'holdoutPx', 'maxPx'):
                assert z[metric] < a[metric], (row['file'], metric, a[metric], z[metric])
            if i == 3:
                assert z['rawMeanPx'] < a['rawMeanPx'] and z['rawHoldoutPx'] < a['rawHoldoutPx']
        rows.append(row)
    return rows
