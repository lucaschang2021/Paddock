"""A526 registration experiment. Never refit a camera to body geometry.

The Bahrain frame is evaluated with the independent wheel centres. The
Suzuka view uses the tyre and hub fit with perturbed starts. The two views
have different native scales and should never be averaged together.
"""
from dataclasses import replace
from pathlib import Path
import numpy as np
from PIL import Image

from forebody_front_package import fingerprint
from forebody_datum import CODE, SEAT, fitted
from forebody_fairing import rolled
from forebody_under_fit import under, apply_to, BOW, POST, LIP
from forebody_side_trace import envelope, locate, group
from forebody_wall_fit import inputs, read, digest
from track_root_check import SIDES, lens, bounds
from geometry import periodic, sample
from tip_pair_study import exterior

MARKS = {"halo": [[1442,1470,1498,1530,1558,1586,1614,1642,1670,1694,1718,1740],
                   [798,801,804,810,816,822,829,841,858,880,905,934]],
         "under": [[1490,1520,1550,1580],
                   [835,840,848,857]],
         "nose": [[2410,2440,2470,2500,2530,2560,2590,2620,2660,2700,2740,2860,2900,2940,2980,3020,3060,3080],
                   [1161,1174,1186,1198,1210,1223,1238,1252,1270,1292,1309,1369,1390,1410,1434,1456,1484,1501]]}


def surfaces(root):
    car, _, stock, _ = inputs(root, CODE)
    prior = apply_to(CODE, stock)
    assert [prior[i].name for i in SEAT[:3]] == [BOW, POST, LIP]
    prior[25] = rolled(CODE, prior[18], prior[25])
    prior.append(under.make(CODE, prior[17], prior[18]))
    return car, prior, fitted(CODE, prior)


def samples(model):
    net = model[0].data[0]
    stations = np.r_[np.linspace(.01, 20., 50), np.arange(21., 2122., 2.)]
    nose = periodic(32, 8)[0] @ exterior(net, stations)[0]
    lower = replace(model[-1], data=(model[-1].data[0], 12, 4))
    halo = [sample(model[i])[0] for i in SEAT]+[sample(lower)[0]]
    # The dark return at the oblique inspection is on the driver's
    # near side. Including the far arm would measure through the car.
    beam = halo[0]
    near = beam[:len(beam)//2+1]
    assert near[:, :, 2].mean() < 0.
    return nose, halo, near


def side(car, samples, reference):
    nose, halo, _ = samples
    frame = SIDES[car.id].copy()
    for end in ('front', 'rear'):
        frame[end] = reference['probes'][end]['fitted']
    uv, origin, _, _ = lens(car, frame)
    curves = dict(nose=envelope([nose@uv.T+origin], 650, 1199),
                  halo=envelope([p@uv.T+origin for p in halo], 395, 900))
    groups = {}
    for k, g in reference['groups'].items():
        raw = [(x, y, score) for x, y, _, score in g['points']]
        groups[k] = group(curves[g['item']], g['item'], g['side'], raw)
    bow = [z-y for k in ('top', 'lower') for _, y, z, _ in groups[k]['points']]
    def pack(q):
        assert np.all(np.diff(q[:, 0]) == .5)
        return [float(q[0, 0]), *q[:, 1:].T.round(3).tolist()]
    return dict(code=CODE, curves={k: pack(q) for k, q in curves.items()}, groups=groups,
                arch=round(float(np.abs(bow).mean()), 4), points=len(bow))


def japan(grid, pose, target, scale):
    from track_projection import project
    nose, halo, near = grid
    def screen(g):
        return project(pose, g.reshape(-1, 3)).reshape(*g.shape[:2], 2)*scale
    regions = dict(nose=([nose], 0), halo=(halo, 0), under=([near], 1))
    result = {}
    for tag, (raw, j) in regions.items():
        xy = target[tag]
        y = bounds([screen(g) for g in raw], xy[:, 0])[j]
        error = y-xy[:, 1]
        assert np.isfinite(error).all()
        result[tag] = dict(mae=round(float(np.abs(error).mean()), 4),
                           bias=round(float(error.mean()), 4), max=round(float(abs(error).max()), 4),
                           prediction=y.round(4).tolist())
    return result


def survey(root, ref, study):
    from alternate_views import solve, PERTURB
    car, old, new = surfaces(root)
    old_grid, new_grid = samples(old), samples(new)
    catalog = Path(__file__).with_name('alternate_views.json')
    seed = read(catalog)[CODE]
    photo = ref/seed['file']
    assert digest(photo) == seed['sha256']
    reg = study/'WheelCamera.json'
    trace = study/'WheelTrace.json'
    record = read(reg)
    assert digest(trace) == record['trace']
    camera = record['cars'][CODE]
    anchor = read(trace)['cars'][CODE]
    assert digest(ref/anchor['file']) == anchor['sha256']
    assert anchor['nose'] == fingerprint(old[0].data[0])
    assert set(camera['review']) == {'front', 'rear'}
    primary = [side(car, g, camera) for g in (old_grid, new_grid)]
    for k, group in camera['groups'].items():
        # Reproject in 3-D instead of rotating the cached 2-D extrema.
        assert abs(primary[0]['groups'][k]['mae']-group['mae']) < .15, k
    for key in ('crest', 'lower', 'top', 'window'):
        assert primary[1]['groups'][key]['mae'] < .34*primary[0]['groups'][key]['mae']
    for key in ('chin', 'root'):
        assert abs(primary[1]['groups'][key]['mae']-primary[0]['groups'][key]['mae']) < .04
    with Image.open(photo) as im:
        size = im.size
        assert size == (3200, 1800)
        pixels = np.asarray(im.convert('RGB'), np.float32)
    scale = size[0]/512.
    target = {k: np.array(locate(pixels, v)) for k, v in MARKS.items()}
    rows = []
    for offset in [(0., 0., 0., 1.), *PERTURB]:
        pose, deviation, hub = solve(car, seed, offset)
        before, after = (japan(g, pose, target, scale) for g in (old_grid, new_grid))
        print('View', len(rows), *(f"{k} {before[k]['mae']:.2f} -> {after[k]['mae']:.2f}"
                                  for k in target), flush=True)
        rows.append(dict(start=list(offset), pose=pose.tolist(), tyre=deviation*scale,
                         hub=hub*scale, before=before, after=after))
    for k in target:
        assert all(r['after'][k]['mae'] < r['before'][k]['mae'] for r in rows)
    return dict(code=CODE, method=digest(Path(__file__)), registration=digest(reg),
                geometry=digest(Path(__file__).with_name('forebody_datum.py')),
                trace=record['trace'], nose=fingerprint(new[0].data[0]),
                fairing=fingerprint(new[25].data[0]), source=digest(catalog),
                before=primary[0], after=primary[1], oblique=dict(
                    file=photo.name, sha256=seed['sha256'], size=list(size),
                    target={k: p.tolist() for k, p in target.items()}, views=rows))
