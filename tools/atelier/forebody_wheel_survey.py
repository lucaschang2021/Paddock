"""Remeasure the two visible wheel centres independently of the body and Halo.

Use the coherent radial edges of the hub and, separately, the outer wheel
barrel. The outer tyre is diagnostic only: camber, tyre deflection, the
ground, suspension and wings all break its rotational symmetry.
"""
from pathlib import Path
import json
import numpy as np
from scipy.ndimage import map_coordinates
from PIL import Image


def sample_lights(image, x0, y0):
    span = 104
    x, y = int(round(x0)), int(round(y0))
    crop = image.crop((x-span, y-span, x+span, y+span)).convert('L')
    power = np.log(15.+np.asarray(crop, float))
    return power, np.array([x-span+.5, y-span+.5])


def rings(grey, offsets, p, radii, yaw, count, omit=None):
    theta = (np.arange(count)+.25)*(np.pi*2/count)
    if omit is not None:
        theta = theta[np.arange(count)*8//count != omit]
    unit = np.array([np.cos(theta)*np.cos(yaw), np.sin(theta)])
    disk = unit[:, :, None]*radii
    rays = disk[:, None]+(p-offsets).T[:, :, None, None]
    v = map_coordinates(grey, rays[::-1], order=1, mode='nearest')
    # Normalise by total angular contrast. A spoke or an isolated patch
    # of lettering should not outweigh an edge around the whole wheel.
    g = np.diff(v, axis=-1)
    mean = g.mean(axis=1)
    return np.sum(mean**2/(.074+np.abs(g).mean(axis=1)), axis=1)


def centre(image, origin, yaw, region, seed=None, omit=None):
    grey, offsets = sample_lights(image, *origin)
    p = np.asarray(origin if seed is None else seed)
    steps = [(2., 7, 32), (.5, 5, 56), (.125, 5, 96)] if seed is None else [(.375, 4, 48), (.125, 4, 80)]
    for spacing, n, size in steps:
        span = spacing*np.arange(-n, n+1)
        rays = np.arange(region[0], region[1]+.01, .8)
        candidates = p+np.array(np.meshgrid(span, span)).reshape(2, -1).T
        merit = rings(grey, offsets, candidates, rays, yaw, size, omit)
        p = candidates[np.argmax(merit)]
    return p


def frames(side, ref):
    x, y = side['frame']
    j = (side['row']-1)*y
    path = ref/('test-%d.jpg' % side['plate'])
    with Image.open(path) as image:
        return image.crop((0, j, x, j+y))


ROSTER = dict(zip(["W17","SF-26","MCL40","RB22","AMR26","A526","FW48","VCARB-03","VF-26","R26","MAC-26"],
                   ['mercedes','ferrari','mclaren','redbull','aston_martin','alpine',
                    'williams','rb','haas','audi','cadillac']))


def measure(img, pos, yaw, *, jackknife=True):
    result = {}
    for key, interval in [('hub', (1., 19.)), ('rim', (28., 55.)), ('tread', (56., 79.))]:
        point = centre(img, pos, yaw, interval)
        item = dict(centre=point.round(4).tolist())
        if jackknife:
            variants = [centre(img, pos, yaw, interval, point, j) for j in range(8)]
            item['omittedOctants'] = np.round(variants, 4).tolist()
            item['maxDeparture'] = round(float(np.linalg.norm(variants-point, axis=1).max()), 4)
        result[key] = item
    # Use both rotating features. The tread is withheld as an external check.
    # Preserve the legacy convention for the virtual hub plane. Unknown race
    # camber, recess depths and pit-lane perspective can all affect this fit.
    ctr = np.mean([result[k]['centre'] for k in ('hub', 'rim')], axis=0)
    check = np.array(result['tread']['centre'])
    return dict(origin=pos, fitted=ctr.round(5).tolist(), delta=(ctr-pos).round(5).tolist(),
                crossCheck=round(float(np.linalg.norm(ctr-check)), 4), features=result)


def survey(side, ref, *, jackknife=True):
    image = frames(side, ref)
    return {key: measure(image, side[key], side['azimuth'], jackknife=jackknife)
            for key in ('rear', 'front')}


def transfer(source, probes):
    """Similarity from the old wheel pair to the independent measurements.

    Exactly equivalent to updating roll, offset and scale in a side lens.
    A common transformation is required on the tub, nose, wings and Halo.
    """
    s, t = (np.array([probes[k][v] for k in ('rear', 'front')])
            for v in ('origin', 'fitted'))
    assert np.array_equal(s, np.array([source[k] for k in ('rear', 'front')]))
    z = complex(*(t[1]-t[0])) / complex(*(s[1]-s[0]))
    matrix = np.array([[z.real, -z.imag], [z.imag, z.real]])
    offset = t[0]-matrix@s[0]
    assert np.allclose(s@matrix.T+offset, t, rtol=0, atol=1.e-7)
    return matrix, offset


def profile(trace, probes):
    matrix, offset = transfer(trace, probes)
    curves, groups = {}, {}
    for k, (start, top, bottom) in trace['curves'].items():
        u = start+np.arange(len(top))*.5
        sides = [np.column_stack((u, v))@matrix.T+offset for v in (top, bottom)]
        # Preserve both edges of the return at the aft face. Where a short
        # segment folds back across a sample, intersect both branches.
        edge = np.vstack((sides[0], sides[1][::-1], sides[0][0]))
        a, b = edge[:-1], edge[1:]
        first = np.ceil(2*edge[:, 0].min())*.5
        x = np.arange(first, edge[:, 0].max(), .5)
        lower, upper = np.full(len(x), -np.inf), np.full(len(x), np.inf)
        indices = np.ceil((np.column_stack([a[:, 0], b[:, 0]])-first)*2).astype(int)
        lo, hi = np.sort(indices.clip(0, len(x)), axis=1).T
        for gap in range(int((hi-lo).max())):
            hit = lo+gap < hi
            j = lo[hit]+gap
            dx, dy = (b[hit]-a[hit]).T
            y = a[hit, 1]+dy*(x[j]-a[hit, 0])/dx
            np.minimum.at(upper, j, y)
            np.maximum.at(lower, j, y)
        assert np.isfinite([upper, lower]).all() and np.all(upper <= lower)
        curves[k] = [float(first), upper.round(3).tolist(), lower.round(3).tolist()]
        for tag, record in trace['groups'].items():
            if record['item'] != k:
                continue
            g = dict(item=k, side=record['side'], points=[])
            groups[tag] = g
            if not record['points']:
                continue
            for px, py, _, strength in record['points']:
                val = np.interp(px, x, curves[k][g['side']], left=np.nan, right=np.nan)
                if not np.isfinite(val):
                    raise ValueError((trace['code'], tag, px, x[0], x[-1]))
                g['points'].append([px, py, round(float(val), 4), strength])
            errors = np.array([v-w for _, w, v, _ in g['points']])
            g.update(mae=round(float(abs(errors).mean()), 4), max=round(float(abs(errors).max()), 4),
                     bias=round(float(errors.mean()), 4))
    return dict(curves=curves, groups=groups, matrix=matrix.tolist(), offset=offset.tolist())


def diagnose(file, ref, trace):
    from hashlib import sha256
    def signature(path):
        return sha256(path.read_bytes()).hexdigest()
    studies = json.loads(file.read_bytes())['studies']
    raw = json.loads(trace.read_bytes())
    by_id = {case['id']: case for case in studies}
    assert set(raw['cars']) == set(ROSTER) and set(by_id) == set(ROSTER.values())
    cars = {}
    hashes = {}
    for code, key in ROSTER.items():
        row, side = raw['cars'][code], by_id[key]
        photo = 'test-%d.jpg' % side['plate']
        assert photo == row['file'] and row['offset'] == (side['row']-1)*row['frame'][1]
        assert all(row[k] == side[k] for k in ('front','rear','frame','elevation','azimuth'))
        if photo not in hashes:
            hashes[photo] = signature(ref/photo)
        assert hashes[photo] == row['sha256']
        probes = survey(side, ref)
        revised = profile(row, probes)
        assert set(revised['groups']) == set(row['groups'])
        for group, state in revised['groups'].items():
            locked = row['groups'][group]
            assert len(locked['points']) == len(state['points'])
            assert all((a[:2], a[3]) == (b[:2], b[3])
                       for a, b in zip(locked['points'], state['points']))
        # A longitudinally biased side frame can align one part and bias
        # another. Report every component, including all regressions.
        raw_halo = np.array([p[2]-p[1] for k in ('top','lower') for p in revised['groups'][k]['points']])
        flags = []
        for which, record in probes.items():
            t = record['features']
            shifts = [np.array(t[g]['centre'])-record['origin'] for g in t]
            if abs(record['delta'][1]) > 3. and min(abs(v[1]) for v in shifts) > 3.:
                flags.append(which)
            assert record['crossCheck'] < 4., (code, which, record)
        revised.update(code=code, probes=probes, review=flags,
                       arch=round(float(np.mean(np.abs(raw_halo))), 4), points=len(raw_halo))
        cars[code] = revised
        print(code, 'fit delta', *(p['delta'] for p in probes.values()),
              'upper / bow', revised['groups']['crest']['mae'], revised['arch'], flags, flush=True)
    return dict(cars=cars, photographs=hashes, method=signature(Path(__file__)),
                trace=signature(trace), cameras=signature(file))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('ref', type=Path)
    parser.add_argument('study', type=Path)
    parser.add_argument('--check', action='store_true')
    params = parser.parse_args()
    root = params.study.resolve()
    path = root/'WheelCamera.json'
    assert __debug__ and not path.is_symlink()
    result = diagnose(Path(__file__).with_name('bahrain.json'), params.ref, root/'WheelTrace.json')
    if not params.check and not path.exists():
        out = json.dumps(result, allow_nan=False, separators=(',', ':'))+'\n'
        with path.open('x', encoding='utf8', newline='\n') as f:
            f.write(out)
    assert json.loads(path.read_bytes()) == result


if __name__ == '__main__':
    main()
