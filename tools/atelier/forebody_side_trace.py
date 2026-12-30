"""Project fitted nose and Halo tools on the original wheel-registered side frames.

All coordinates in this file use a native 1200 x 250 or 1200 x 300 frame. The two wheel
centres fix scale, translation and roll. Neither the nose nor the Halo may
translate in order to minimise the displayed error. No new image is saved.
"""
import argparse
import json
from dataclasses import replace
from pathlib import Path
import numpy as np
from PIL import Image

from forebody_wall_fit import setup, inputs, read, digest
from forebody_front_package import fingerprint
from forebody_under_fit import (CARS, BOW, POST, LIP, under, apply_to, IMAGES, START)
from forebody_fairing import rolled
from track_root_check import SIDES, lens, bounds, HALO, RAIL, REFERENCE
from geometry import sample, periodic


def envelope(grids, left, right):
    """Line intersections at half-pixel spacing, including non-monotone rims."""
    spacing = .5
    xs = np.arange(2*left, 2*right+1, dtype=float)*spacing
    values = np.tile([np.inf, -np.inf], (len(xs), 1))
    for grid in grids:
        for a, b in ((grid[1:], grid[:-1]), (grid, np.roll(grid, -1, axis=1))):
            a, b = a.reshape(-1, 2), b.reshape(-1, 2)
            ends = np.ceil((np.column_stack([a[:, 0], b[:, 0]])-left)/spacing).astype(int)
            lo, hi = np.sort(np.clip(ends, 0, len(xs)), axis=1).T
            for d in range((hi-lo).max()):
                mask = lo+d < hi
                j = lo[mask]+d
                dx, dy = (b[mask]-a[mask]).T
                ys = a[mask, 1]+dy*(xs[j]-a[mask, 0])/dx
                np.minimum.at(values[:, 0], j, ys)
                np.maximum.at(values[:, 1], j, ys)
    valid = np.isfinite(values).all(1)
    assert np.array_equal(np.diff(xs[valid]), np.full(sum(valid)-1, spacing))
    out = np.column_stack([xs[valid], values[valid]])
    test = out[::max(1, len(out)//9)]
    assert np.allclose(test[:, 1:], bounds(grids, test[:, 0]).T, atol=1.e-6)
    return out


def design(root, code):
    from tip_pair_study import exterior
    checks = root/'Checks'
    signed = lambda tag: read(checks/(code+'-'+tag+'.json'))
    c, _, parts, _ = inputs(root, code)
    s = SIDES[c.id]
    uv, origin, _, _ = lens(c, s)
    net = parts[0].data[0]
    item = signed('Wall' if code == 'A526' else 'Cap')['step']['items'][0]
    assert item['net'] == fingerprint(net) == signed('Complete')['nose']['net']
    ds = np.r_[np.linspace(.01, 20., 50), np.arange(21., 2122., 2.)]
    surface = periodic(32, 8)[0] @ exterior(net, ds)[0]
    xy = surface@uv.T+origin
    nose = envelope([xy], 650, 1199)
    parts = apply_to(code, parts)
    bow, post, lip = [next(p for p in parts if p.name == k) for k in (BOW, POST, LIP)]
    fairing = rolled(code, post, lip)
    cover = under.make(code, bow, post)
    assert fingerprint(cover.data[0]) == signed('Under')['items'][0]['net']
    assert fingerprint(fairing.data[0]) == signed('Fairing')['items'][0]['net']
    cover = replace(cover, data=(cover.data[0], 12, 4))
    targets = [fairing if p is lip else p for p in parts if p.name in HALO|{RAIL}]+[cover]
    rails = [sample(p)[0]@uv.T+origin for p in targets]
    halo = envelope(rails, 398, 900)
    return s, nose, halo, xy[:, :, 0].max()


def locate(image, marks):
    # Lateral averaging over 3 sensor columns reduces ringing from the JPEG.
    # Select edges from the photograph alone, without using CAD as a prior.
    keys = []
    for x, y in zip(*marks, strict=True):
        ys = np.arange(y-4, y+5)
        cols = image[y-5:y+5, x-1:x+2].mean(1)
        size = np.linalg.norm(np.diff(cols, axis=0), axis=-1)
        score = size*np.exp(-.5*((ys-y)/1.22)**2)
        peak = np.argmax(score)
        band = np.abs(ys-ys[peak]) <= 1
        strength = size[band].sum()
        val = np.average(ys[band], weights=size[band])
        keys.append([x+.5, round(float(val), 3), round(float(strength), 2)])
    return keys


def strip(ref, s):
    path = ref/('test-%d.jpg' % s['plate'])
    assert digest(path) == IMAGES[path.name]
    y = (s['row']-1)*s['frame'][1]
    with Image.open(path) as photo:
        assert s['frame'] in ([1200, 250], [1200, 300]) and photo.width == s['frame'][0]
        return np.asarray(photo.crop((0, y, 1200, y+s['frame'][1])).convert('RGB'), float)


def group(curve, item, side, readings):
    pts = []
    for x, y, contrast in readings:
        if y is None:
            continue
        assert curve[0, 0] <= x <= curve[-1, 0], (x, curve[[0, -1], 0])
        pred = float(np.interp(x, curve[:, 0], curve[:, side]))
        pts.append([float(x), float(y), round(pred, 4), contrast])
    if not pts:
        return dict(item=item, side=side, points=[])
    assert np.all(np.diff([q[0] for q in pts]) > 0.)
    e = np.array([q[2]-q[1] for q in pts])
    return dict(item=item, side=side, points=pts, mae=round(float(abs(e).mean()), 4),
                max=round(float(abs(e).max()), 4), bias=round(float(e.mean()), 4))


def compare(root, ref, code, hints, projection):
    s, n, h, tip = design(root, code)
    pixels = strip(ref, s)
    groups = {}
    for key in ('root', 'crest', 'chin'):
        pts = locate(pixels, hints[key])
        assert all(t > 32 for _, _, t in pts)
        assert all(abs(y-hint) < 2.1 for (_, y, _), hint in zip(pts, hints[key][1]))
        groups[key] = group(n, 'nose', 1 if key != 'chin' else 2, pts)
    assert len(groups['root']['points']) == 7 and len(groups['crest']['points']) == 12
    x0, y0 = s['points'][7]
    for j, key in enumerate(('top', 'lower')):
        values = REFERENCE['cars'][code]['edge'][j]
        readings = [(x0+x, y0+y, None) for x, y in zip(REFERENCE['bowX'][j], values, strict=True)
                    if y is not None]
        groups[key] = group(h, 'halo', 1+j, readings)
    cert = projection['fitted']
    assert cert['row'] == s['row'] and cert['sha256'] == IMAGES[cert['file']]
    readings = [(x0+START[code]+j, y0+y, weight) for j, (y, weight) in
                enumerate(zip(cert['lower'], cert['contrast'], strict=True))]
    groups['window'] = group(h, 'halo', 2, readings)
    for record, names in [('halo', ('top', 'lower')), ('housing', ('window',))]:
        expected = cert['after'][record]
        error = [b-a for key in names for _, a, b, _ in groups[key]['points']]
        assert len(error) == expected['readings']
        assert np.max(np.abs(np.subtract(error, expected['deltaPx']))) < .001
    anchor = root/'Checks'/(code+'-Complete.json')
    nose = read(anchor)['nose']
    windows = dict(all=[414, 14, 784, 229], halo=[444, 26, 360, 125],
                   root=[x0-20, max(0, y0-6), 237, 125],
                   crest=[min(943, int(tip)-199), int(groups['crest']['points'][0][1])-23, 249, 121])
    for x, y, w, height in windows.values():
        assert x >= 0 and y >= 0 and x+w <= s['frame'][0] and y+height <= s['frame'][1]
    def pack(contour):
        assert (np.diff(contour[:, 0]) == .5).all()
        return [float(contour[0, 0]), *contour[:, 1:].T.round(3).tolist()]
    return dict(code=code, nose=nose['net'], fairing=projection['fairing'],
                file=cert['file'], sha256=cert['sha256'], frame=s['frame'],
                offset=(s['row']-1)*s['frame'][1], projectedTip=round(float(tip), 4),
                rear=s['rear'], front=s['front'], azimuth=s['azimuth'], elevation=s['elevation'],
                curves=dict(nose=pack(n), halo=pack(h)), windows=windows, groups=groups)


def run(root, ref, study):
    setup(root)
    here = Path(__file__).resolve()
    recipe = here.with_name('forebody_trace_points.json')
    traces = study/'FairingProjection.json'
    archive = read(traces)
    hints = read(recipe)
    assert set(hints) == set(CARS) == set(archive['cars'])
    cars = {}
    for code in CARS:
        row = compare(root, ref, code, hints[code], archive['cars'][code])
        cars[code] = row
        print(code, *[f"{key} {data['mae']:.2f}" for key, data in row['groups'].items() if data['points']],
              flush=True)
    counts = {k: sum(len(v['groups'][k]['points']) for v in cars.values()) for k in row['groups']}
    assert counts['top']+counts['lower']+counts['window'] == archive['combined']['samples']
    return dict(cars=cars, samples=counts, projection=digest(traces),
                sources={name: digest(here.with_name(name)) for name in
                         (here.name, recipe.name, 'track_projection.py', 'forebody_points.json',
                          'bahrain.json', 'track_root_check.py')})


def main():
    parser = argparse.ArgumentParser()
    for key in ('forebody', 'ref', 'study'):
        parser.add_argument(key, type=Path)
    parser.add_argument('--check', action='store_true')
    opt = parser.parse_args()
    root, out = opt.forebody.resolve(), opt.study.resolve()
    assert __debug__ and root.name == 'Forebody'
    data = run(root, opt.ref.resolve(), out)
    path = out/'WheelTrace.json'
    assert not path.is_symlink()
    if not opt.check and not path.exists():
        blob = json.dumps(data, allow_nan=False, separators=(',', ':'))+'\n'
        with path.open('x', encoding='utf8', newline='\n') as f:
            f.write(blob)
    assert read(path) == data
    print(data['samples'])


if __name__ == '__main__':
    main()
