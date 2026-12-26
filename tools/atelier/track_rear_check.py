"""Rear endplate audit for the eleven Bahrain cars.

Use the locked side camera and a second, tyre-only perspective fit. Optical
rows are image estimates. Measure both the source skin and the independently
decoded mobile mesh, including the working LED aperture and all fixings.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull

from edition import ASSETS, TRACK
from grid import GRID
from ray_tree import read_block
from sculpt import part_mesh
from track_body import race_parts
from track_endplate_check import digest, layer, overlap, scan
from track_pose_study import wheel_hulls, mounted
from track_projection import side_lens, project
from track_rear_wall import WALL, PINS, SEAT, SIGNAL, EXPECTED
from track_wheels import mount

TARGET = Path(__file__).with_name('rear_targets.json')
WINDOWS = ((0, 96, 578, 706), (3518, 928, 4096, 1538))


def name(car):
    return car.code.replace(' ', '-')


def original(car):
    return mount(race_parts(car, before_rear=True, prior_plan=True))


def verify_rear(car, pieces, installed):
    """Validate each modified part and both neighbouring assembly digests."""
    record = json.loads(TARGET.read_bytes())['cars'][name(car)]
    assert installed == record['installed'], car.id
    prev = original(car)
    changes, h = Counter(), sha256()
    for a, b in zip(prev, pieces, strict=True):
        assert (a.group, a.name, a.material) == (b.group, b.name, b.material)
        v, f = part_mesh(a)
        if not a.name.startswith('Mirror '):
            digest(h, a, v, f)
        new, indices = part_mesh(b)
        if not np.array_equal(v, new) or not np.array_equal(f, indices):
            assert a.group == 2 and a.name in EXPECTED
            changes[a.name] += 1
    assert changes == EXPECTED and h.hexdigest() == record['prior']
    return prev, h.hexdigest()


def replay_transfer(car, art, printed):
    """Recover the protected pre-transfer plate, proving all other pixels."""
    from io import BytesIO
    from flanks import flank
    from wing_print import front_panel
    changes=[]
    for k in range(2):
        fields=[((0,k*832),flank(car,bool(k)),flank(car,bool(k),prior_roll=True))]
        if car.id=='redbull':
            fields.append(((2072+664*k,2280),front_panel(car,bool(k)),
                           front_panel(car,bool(k),prior_mark=True)))
        for (u,v),new,old in fields:
            rect=(u,v,u+new.width,v+new.height)
            assert art.crop(rect).tobytes()==new.tobytes()
            y,x=np.where(np.any(np.asarray(old)!=np.asarray(new),axis=2))
            bounds=[int(x.min()+u),int(y.min()+v),int(x.max()+1+u),int(y.max()+1+v)]
            changes.append([len(x),*bounds])
            art.paste(old,rect)
    out=BytesIO()
    art.save(out,format='PNG',compress_level=6)
    prior=sha256(out.getvalue()).hexdigest()
    assert prior!=printed
    return dict(prior=prior,windows=changes)


def replay_ink(car, art, path):
    """Reconstruct the exact pre-rear plate inside two windows only.

    Validate both versions byte-for-byte, then leave the original RGBA
    plate in the caller for the earlier, independent mirror check.
    """
    from flanks import flank
    target = json.loads(TARGET.read_bytes())['cars'][name(car)]
    ink = target['print']
    # The A526's top print changed after the two endplate trials. Recover
    # the exact earlier plate in memory. Every other pixel is protected by
    # both historical digests, and every new pixel by a fresh nose draw.
    printed = sha256(path.read_bytes()).hexdigest()
    lip = rolled = None
    if car.id in ('redbull','rb'):
        rolled = replay_transfer(car, art, printed)
        printed = rolled['prior']
    if car.id == 'alpine':
        from io import BytesIO
        from nose_print import nose
        box = (0, 1664, 2560, 2272)
        top = nose(car)
        assert art.crop(box).tobytes() == top.tobytes()
        old = nose(car, prior_lip=True)
        y, x = np.where(np.any(np.asarray(old) != np.asarray(top), axis=2))
        bounds = [int(x.min()), int(y.min()+box[1]), int(x.max()+1), int(y.max()+1+box[1])]
        assert len(x) == 270609 and bounds == [0, 1664, 851, 2272]
        art.paste(old, box)
        buffer = BytesIO()
        art.save(buffer, format='PNG', compress_level=6)
        prior = sha256(buffer.getvalue()).hexdigest()
        assert prior != printed
        lip = dict(prior=prior, samples=len(x), bounds=bounds)
        printed = prior
    assert printed == ink['printed'] != target['priorPrint'], car.id
    assert sha256(art.tobytes()).hexdigest() == ink['after']
    changed = []
    for i, rect in enumerate(WINDOWS):
        old = flank(car, bool(i), before_rear=True).crop((rect[0], 96, rect[2], 706))
        delta = np.asarray(old) != np.asarray(art.crop(rect))
        changed.append(int(delta.any(2).sum()))
        art.paste(old, rect)
    assert sha256(art.tobytes()).hexdigest() == ink['before']
    assert changed == ink['samples'] and min(changed) > 0
    return changed, lip, rolled


def camera(car, row, z):
    """Fit roll, pixels/metre and principal offset to the two near hubs."""
    a, b, r = z
    theta = np.array([90-np.degrees(a), np.degrees(b), 0., 1e3/max(1e-9, r), 1., 0., 0.])
    probes = np.array([[1745., 355., -932.], [car.front, 353., -930.]])
    f = project(theta, probes)
    u, v = f[1]-f[0], np.subtract(row['front'], row['rear'])
    theta[2] = np.degrees(np.arctan2(v[1], v[0])-np.arctan2(u[1], u[0]))
    theta[4] = np.linalg.norm(v)/np.linalg.norm(u)
    theta[5:] = row['rear']-project(theta, probes)[0]
    assert np.allclose(project(theta, probes), [row['rear'], row['front']])
    return theta


def tyre_camera(car, row, base, marks):
    """Regularised diagnostic. No endplate coordinates enter this solve."""
    wheels = mounted(car, base, False)[1::2]
    prior = np.array([row['azimuth'], row['elevation'], 0.])

    def residual(z, weighted=True):
        theta = camera(car, row, z)
        err = []
        for q, samples, key in zip(wheels, marks, ('front', 'rear'), strict=True):
            pix = project(theta, q)-np.round(row[key])
            hull = ConvexHull(pix).equations
            a, b, offset = hull[hull[:, 1] < -1e-6].T
            x, y = np.asarray(samples).T
            upper = ((-x[:, None]*a-offset)/b).max(1)
            err.extend(upper+y)
        if weighted:
            err.extend([(z[0]-prior[0])/.038, (z[1]-prior[1])/.019, z[2]/24])
        return np.asarray(err)

    fit = least_squares(residual, prior+[0., 0., 11.], x_scale=[.1, .03, 24.],
                        bounds=([prior[0]-.1, .001, 3.5], prior+[.1, .029, 65.]),
                        loss='soft_l1', f_scale=2., xtol=.00002)
    assert fit.success
    values = [round(float(abs(residual(z, False)).mean()), 4) for z in (prior, fit.x)]
    return camera(car, row, fit.x), values


def edge(car, row, theta, mesh, target, heights):
    v, tri = mesh
    uv, centre, _, _ = side_lens(car, row)
    result = {}
    for label, xy in (('fixed', v@uv.T+centre), ('perspective', project(theta, v))):
        edges = xy[tri][:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2, 2)
        x = []
        for y in np.asarray(heights)+row['points'][-2][1]-40.:
            cut = edges[(edges[:, 0, 1] < y) != (edges[:, 1, 1] < y)]
            dx, dy = (cut[:, 1]-cut[:, 0]).T
            x.append((cut[:, 0, 0]+dx*(y-cut[:, 0, 1])/dy).min())
        residual = np.round(np.subtract(x, target), 4)
        result[label] = dict(error=residual.tolist(), mean=round(float(abs(residual).mean()), 4))
    return result


def choose(table, key, side):
    return [pair for pair in table[key] if side*pair[0][:, 2].mean() > 0.]


def optical_datum(signal, bezel, side):
    """Envelope and best-fit lamp axis, not an OEM lens/photometry test.

    Include the bezel and use the project's provisional 36 mm reference
    height above the contact plane. Sample only the central 2 mm band,
    away from the lens edge fillets. Keep the full-face occlusion test.
    """
    xyz = np.vstack((signal[0], bezel[0]))
    low, high = float(xyz[:, 1].min()-36.), float(xyz[:, 1].max()-36.)
    rear = float(xyz[:, 0].max()-1745.)
    assert 700. <= low < high <= 870. and rear <= 750.
    lo, hi = signal[0][:, 1].min(), signal[0][:, 1].max()
    y = np.linspace(lo+8., hi-8., 23)
    z = side*(559.+2.*(y-lo)/(hi-lo))
    rays = np.column_stack((2600.+y*0., y, z))
    samples = np.vstack([rays+[0., 0., i] for i in (-1., 0., 1.)])
    depth = scan(signal, samples, (-1., 0., 0.))
    assert np.isfinite(depth).all()
    samples[:, 0] -= depth
    offset = samples-samples.mean(0)
    axis = np.linalg.svd(offset, full_matrices=False)[2][-1]
    tilt = float(np.degrees(np.arccos(np.clip(abs(axis[0]), 0., 1.))))
    deviation = float(abs(offset@axis).max())
    assert tilt <= 5. and deviation < .28
    return dict(aboveDatumMM=[round(low, 4), round(high, 4)], xrMM=round(rear, 4),
                fittedAxisDeg=round(tilt, 4), planeErrorMM=round(deviation, 4), readings=len(samples))


def mounting(table, side):
    wall, = choose(table, WALL, side)
    pins = choose(table, PINS, side)
    bezel, = choose(table, SEAT, side)
    signal, = choose(table, SIGNAL, side)
    assert len(pins) == 3 and all(overlap(wall, p) for p in pins)
    assert overlap(wall, bezel) and overlap(bezel, signal)
    lo, hi = signal[0][:, 1].min(), signal[0][:, 1].max()
    height, width = np.meshgrid(np.linspace(lo+3., hi-3., 33), np.linspace(557.5, 562.5, 7))
    origins = np.stack((height*0.+2600., height, side*width), -1).reshape(-1, 3)
    d, b, s = (scan(m, origins, (-1., 0., 0.)) for m in (wall, bezel, signal))
    assert np.isfinite(d+b+s).all() and np.min(b-s) > 1.5 and np.min(d-s) > 3.
    centres = np.array([[v[:, 0].mean(), v[:, 1].mean(), side*600.] for v, _ in pins])
    depth = 600.-scan(wall, centres, (0., 0., -side))-562.
    assert np.isfinite(depth).all() and depth.min() > 8.
    return dict(lens=optical_datum(signal, bezel, side), rays=len(origins),
                fasteners=len(pins), signalMM=[round(float(t), 4) for t in (lo, hi)],
                faceMM=round(float(np.min(b-s)), 4), edgeMM=round(float(np.min(d-s)), 4),
                landMM=round(float(depth.min()), 4), maxX=round(float(wall[0][:, 0].max()), 4))


# Read marks in placement order, including the two-deck logos treated as
# single articulated graphics in the reference. The opposite face has
# separate registration but no matching photograph for this measurement.
def imprints(car, wall, targets, row):
    from embreex.mesh_construction import TriangleMesh
    from embreex.rtcore_scene import EmbreeScene
    from print_frame import Board
    from track_finprint import dress

    class Capture(Board):
        def __init__(self):
            super().__init__(588, 832, '121528', sx=-.73, ox=1901.5, oy=815, back=False, aa=2)
            self.coverage = []

        def place(self, image, x, y, w, h, *args, **kwargs):
            before = np.asarray(self.canvas)
            super().place(image, x, y, w, h, *args, **kwargs)
            change = np.abs(before[:, :, :3].astype('i2')-np.asarray(self.canvas)[:, :, :3])
            v, u = np.where(change.max(2) > 40)
            self.coverage.append((u, v))

    if not targets:
        return {}
    capture = Capture()
    dress(capture, car)
    groups = {'redbull': [[0], [1, 2, 3]], 'alpine': [[0], [1, 2]], 'haas': [[0], [1, 2]]}
    layout = groups.get(car.id, [[i] for i in range(len(targets))])
    scene = EmbreeScene()
    mesh = TriangleMesh(scene, wall[0].astype('f'), wall[1].astype('i'))
    uv, origin, _, _ = side_lens(car, row)
    result = {}
    for (key, target), ids in zip(targets.items(), layout, strict=True):
        u, v = [np.concatenate(t) for t in zip(*(capture.coverage[i] for i in ids), strict=True)]
        start = np.column_stack(((1901.5-(u+.5)/2)/.73, (815.-(v+.5)/2)/.73, -700.+u*0)).astype('f')
        rays = np.broadcast_to(np.array([0., 0., 1.], dtype='f'), start.shape).copy()
        hits = scene.run(start, rays, output=1)
        ok = hits['primID'] >= 0
        pos = start[ok]+rays[ok]*hits['tfar'][ok, None]
        xy = pos@uv.T+origin-[0., row['points'][-2][1]-40.]
        rect = np.round(np.r_[xy.min(0), xy.max(0)], 2)
        delta = rect-np.array(target)
        offset = np.linalg.norm(.5*(delta[:2]+delta[2:]))
        result[key] = dict(rect=rect.tolist(), offset=round(float(offset), 3),
                           coverage=round(float(ok.mean()), 5))
        assert ok.mean() >= .999 and offset < 6.2, (key, offset, ok.mean())
    assert mesh is not None
    return result


def inspect(car, packed, row, base, target):
    key = name(car)
    obs = target['cars'][key]
    theta, fit = tyre_camera(car, row, base, obs['tyres'])
    original_parts = original(car)
    prior = next(p for p in original_parts if p.group == 2 and p.name == WALL
                 and p.data[0][0, :, 2].mean() < 0.)
    v, f = part_mesh(prior)

    def profile(pair):
        return edge(car, row, theta, pair, obs['aftX'], target['rows'])

    before = profile((v[:, :3], f))
    doc = dict(camera=theta.tolist(), tyreErrorPx=fit, before=before)
    for key, table in zip(('source', 'installed'), layer(car, packed, 2, EXPECTED), strict=True):
        assert {k: len(v) for k, v in table.items()} == EXPECTED
        left, = choose(table, WALL, -1)
        right, = choose(table, WALL, 1)
        assert abs(left[0][:, 0].max()-right[0][:, 0].max()) < .14
        if key == 'installed':
            doc['ink'] = imprints(car, left, obs['ink'], row)
        result = profile(left)
        for k in result:
            assert result[k]['mean'] < before[k]['mean'], (car.id, k, result[k], before[k])
        assert result['fixed']['mean'] < 1.7 and max(map(abs, result['fixed']['error'])) < 3.1
        doc[key] = dict(edge=result, installation=[mounting(table, s) for s in (-1, 1)])
    return doc


def main(folder):
    assert TRACK
    raw = (ASSETS/'Atelier.mesh').read_bytes()
    base = wheel_hulls(raw)
    target = json.loads(TARGET.read_bytes())
    registration = TARGET.with_name('bahrain.json').read_bytes()
    cases = {r['id']: r for r in json.loads(registration)['studies']}
    result = dict(mesh=sha256(raw).hexdigest(), target=sha256(TARGET.read_bytes()).hexdigest(),
                  cameras=sha256(registration).hexdigest(), cars={})
    for i, car in enumerate(GRID):
        info = inspect(car, read_block(raw, i+1), cases[car.id], base, target)
        result['cars'][name(car)] = info
        print(name(car), info['before']['fixed']['mean'], info['installed']['edge']['fixed']['mean'],
              info['tyreErrorPx'], flush=True)
    (folder/'Stern.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('checks', type=Path)
    main(cli.parse_args().checks)
