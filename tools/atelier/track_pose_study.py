"""Study the effect of the steering and tyre model on the held camera.

The original lens and every published before/after view stay fixed. A
second solve sees the same visible wheel bounds and the mounted contact
geometry. Body landmarks, camera tips and all image colours are withheld.
This tests sensitivity of the measurement, not uniqueness of the camera.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull

from edition import ASSETS, TRACK
from grid import GRID
from oblique import evaluate, extents
from ray_tree import read_block
from track_projection import steered, project

HERE = Path(__file__).resolve().parent
SUB = HERE / 'support_views.json'
OBLIQUE = HERE / 'oblique.json'
HEAD = HERE / 'camera_targets.json'


def wheel_hulls(raw):
    coords, _ = read_block(raw, 0)
    result = []
    for group in range(8, 12):
        tyre = coords[coords[:, 6] == group*32 + 5, :3].astype(float)*.125
        tyre = np.unique(tyre, axis=0)
        result.append(tyre[ConvexHull(tyre).vertices])
    return result


def mounted(car, base, turn=True):
    axles = []
    for j, hull in enumerate(base):
        q = hull.copy()
        if j < 2:
            q[:, 0] += 3390.-car.wheelbase
            if turn:
                pivot, r, angle = steered(car, -1 if j == 0 else 1)
                q = (q-pivot) @ r.T + pivot
        axles.append(q)
    return axles


def alternative(data, axles):
    original = np.asarray(data['lens'])
    observations = np.asarray(data['tyres'], float)
    def residual(theta):
        err = extents(theta, axles)-observations
        return np.r_[err[np.isfinite(err)], .68*(theta[:3]-original[:3]),
                     4.*np.log(theta[3]/original[3])]
    # A local sensitivity test. Do not let a partially visible axle
    # launch an unconstrained search for a completely different lens.
    box = np.array([3., 3., 2., 0., .10*original[4], 30., 30.])
    lo, hi = original-box, original+box
    lo[3], hi[3] = .625*original[3], 1.6*original[3]
    fit = least_squares(residual, original, loss='soft_l1', f_scale=3.,
                        bounds=(lo,hi), max_nfev=80)
    if fit.status < 1:
        raise ValueError('Wheel-only solve did not converge')
    return fit.x, np.abs(fit.active_mask).tolist()


def inspect(data, axles, theta, bar=None):
    mask = np.asarray(data['tyres'], float)
    err = abs(extents(theta, axles)-mask)
    row = dict(lens=theta.tolist(), wheelCoordinates=int(np.isfinite(err).sum()),
               wheels=round(float(np.nanmean(err)), 4),
               frontWheels=round(float(np.nanmean(err[:2])), 4))
    if bar:
        predicted = project(theta, np.array(bar['priorMM']['ends']))
        observed = np.reshape(bar['ends'], (2, 2))
        delta = predicted*bar['width']/data.get('frame', [768])[0]-observed
        row.update(ends=round(float(np.linalg.norm(delta, axis=1).mean()), 3),
                   centre=round(float(np.linalg.norm(delta.mean(0))), 3),
                   delta=delta.mean(0).round(3).tolist())
    return row


def collect(track):
    assert TRACK
    raw = (ASSETS/'Atelier.mesh').read_bytes()
    wheels = wheel_hulls(raw)
    cases = json.loads(OBLIQUE.read_bytes())
    aux = {r['id']:r for r in json.loads(SUB.read_bytes())}
    front = {r['id']:r for r in json.loads(HEAD.read_bytes())['front']}
    frozen = json.loads((track/'Checks/Angles.json').read_bytes())
    assert sha256(raw).hexdigest() == frozen['mesh']
    rows = []
    for car, data, angles in zip(GRID, cases, frozen['cars'], strict=True):
        key = car.id
        assert key == data['id'] == angles['id']
        row = dict(id=key, code=car.code.replace(' ', '-'))
        bar = front.get(key)
        support = bar and bar['angle'] == 'support'
        for camera, study in [('oblique',data)] + ([('support',aux[key])] if support else []):
            targets = bar if bar and bar['angle']==camera else None
            axles = mounted(car, wheels, camera == 'oblique')
            theta, limit = alternative(study, axles)
            a = inspect(study, axles, np.array(study['lens']), targets)
            b = inspect(study, axles, theta, targets)
            if camera == 'oblique':
                proposed = evaluate(raw, car, dict(study,lens=theta.tolist()))
                assert len(proposed['points'])==len(angles['points'])
                a.update(body=angles['meanPixels'])
                b.update(body=proposed['meanPixels'])
            row[camera] = dict(reference=a, wheelFit=b, onBounds=limit)
        rows.append(row)
        primary = row['oblique']
        print(row['code'], primary['reference']['body'], primary['wheelFit']['body'],
              a.get('ends'), b.get('ends'), flush=True)
    def average(view, which):
        sample = [case[which][view] for row in rows for case in
                  ([row['oblique']] if view in ('body','wheels') else [row.get('support',row['oblique'])])
                  if view in case[which]]
        return round(float(np.mean(sample)), 4)
    scores = {which: {metric:average(metric,which) for metric in ('body','wheels','centre','ends')}
              for which in ('reference','wheelFit')}
    print(scores)
    output = dict(mesh=frozen['mesh'], poses=sha256(OBLIQUE.read_bytes()).hexdigest(),
                  support=sha256(SUB.read_bytes()).hexdigest(), targets=sha256(HEAD.read_bytes()).hexdigest(),
                  scope='Counterfactual only. Published cameras unchanged. Body MAE at 768 px for '
                        '11 fixed obliques. Wheel MAE from the same 11 oblique vehicle poses. MCL40 '
                        'uses its support lens. Centre and ends in native photograph pixels for '
                        'nine cameras. Refit sees wheel contours and a lens prior only.',
                  scores=scores,cars=rows)
    (track/'Checks/WheelPose.json').write_text(json.dumps(output,indent=1,allow_nan=False)+'\n',encoding='utf8')


if __name__ == '__main__':
    cli = ArgumentParser()
    cli.add_argument('track',type=Path)
    collect(cli.parse_args().track)
