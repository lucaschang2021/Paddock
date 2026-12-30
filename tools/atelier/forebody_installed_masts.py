"""Audit the actual eleven mounted T-cameras and both sampling densities.

Retain the original pre-installation results in Track/Checks. Look up
complete parts in *installed* order, including extra cuts and fasteners.
Do not count a fitted image as a second independent observation.
"""
from pathlib import Path
from hashlib import sha256
import json
import os

import numpy as np

from track_mast_check import (GRID, TRACK, HERE, TARGETS, SHELL, POST, PLINTH,
                              get_parts, specific, read_block, stations,
                              mounting, sample, heights, front, plan)
from forebody_joint_plate import write_json


def collars(items, layer):
    # Three rolled collars captured with the W17 beam. Keep the fastener
    # survey of the other ten models separate from this optical package.
    shell, = [item[layer] for item in items if item[0].name == SHELL]
    pins = [item for item in items if item[0].name in POST]
    seats = [item for item in items if item[0].name == PLINTH[-1]]
    assert len(pins) == len(seats) == 3
    result = []
    for pin, seat in zip(pins, seats, strict=True):
        n, inside, above = 0, [], []
        for top, bottom in ((seat, shell), (pin, seat[layer])):
            m, k = sample(top[0])[0].shape[:2]
            bands = top[layer][0][:m*k].reshape(m, k, 3)
            low, high = heights(bottom, bands[0])
            n += k
            inside.extend(np.minimum(high - bands[0,:,1], bands[0,:,1] - low))
            above.extend(bands[-1,:,1] - high)
        assert min(inside) > 0 and min(above) > 0, (min(inside), min(above))
        result.append(dict(rimRays=n, depthMM=round(float(min(inside)),4),
                           revealMM=round(float(min(above)),4)))
    return result


def load(p):
    return json.loads(p.read_bytes())


def review(file):
    assert __debug__ and TRACK and os.environ.get('ATELIER_DRIVE_PASS') == 'installed'
    assert os.environ.get('ATELIER_BODY_PASS') == 'surface'
    data = load(TARGETS)
    face = {p['id']: p for p in data['front']}
    roof = {p['id']: p for p in data['top']}
    files = {'oblique': HERE/'oblique.json', 'support': HERE/'support_views.json'}
    lenses = {k: {p['id']: p for p in load(f)} for k, f in files.items()}
    raw = file.read_bytes()
    rows, signatures = [], set()
    for index, car in enumerate(GRID, 1):
        key = car.id
        code = car.code.replace(' ', '-')
        row = dict(code=code, id=key)
        parts = get_parts(specific(car), read_block(raw, index))
        expected = None
        for j, label in enumerate(('surface', 'packed'), 1):
            p = stations(parts, j)
            windows, tips, ends = p['windows'], p['tips'], p['ends']
            assert len(tips) == 3
            if code == 'W17':
                # The added mirror station occupies the final service ID.
                tips = p['tips'] = tips[[0, 2, 1]]
                assert np.allclose(tips[:, 2], [-42.5, 42.5, 0.], atol=.01)
            else:
                assert len(p['bases']) == 3
            assert abs(tips[2, 2]) < .01
            assert abs(tips[0, 2] + tips[1, 2]) < .01
            assert 78 < tips[1, 2] - tips[0, 2] < 92 and tips[2, 1] < tips[0, 1]
            single = code in ('MCL40','RB22','VCARB-03','VF-26','R26','MAC-26')
            assert len(windows) == (1 if single else 2)
            assert np.all(np.abs(windows[:, 2]) > 94)
            assert np.all(np.abs(windows[:, 2]) < np.abs(ends[:, 2]).max())
            contacts = (collars if code=='W17' else mounting)(parts, j)
            z = row[label] = dict(ends=ends.round(4).tolist(), tips=tips.round(4).tolist(),
                                  windows=windows.round(4).tolist(), contact=contacts,
                                  span=round(float(np.ptp(ends[:, 2])), 3))
            if key in face:
                target = face[key]
                view = lenses[target['angle']][key]
                old = {k: np.array(p) for k, p in target['priorMM'].items()}
                row['prior'] = front(view, target, old)
                z['front'] = f = front(view, target, p)
                assert abs(f['targetPx']-f['spreadPx']) < 3
                assert f['tipErrorPx'] < .5*row['prior']['tipErrorPx']
            if key in roof:
                z['plan'] = plan(lenses['support'][key], roof[key], p)
                assert z['plan']['centredPx'] < 3, (code, z['plan'])
            if expected is None:
                expected = p
            else:
                delta = np.linalg.norm(np.vstack([p[k]-expected[k] for k in p if p[k].size]), axis=1)
                assert np.max(delta) < .11
                row['maxSampleDeltaMM'] = round(float(np.max(delta)), 5)
                signatures.add(tuple(tips.round(2).ravel()))
        print(code, z['span'], len(tips), len(windows), z.get('front',{}).get('tipErrorPx'),
              z.get('plan',{}).get('centredPx'), flush=True)
        rows.append(row)
    assert len(rows) == len(signatures) == 11
    return dict(mesh=sha256(raw).hexdigest(), units='mm; photo residuals in source pixels',
                targets=sha256(TARGETS.read_bytes()).hexdigest(), cars=rows,
                poses={k:sha256(p.read_bytes()).hexdigest() for k,p in files.items()},
                method='The optical window count is for the modeled lens surrounds. '
                       'Front errors register two end caps, raw errors do not. '
                       'Rim depths are installed intersections at the sampled attachment rims.')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('mesh', type=Path)
    parser.add_argument('study', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = review(args.mesh)
    dest = args.study / 'InstalledHeads.json'
    if args.check:
        assert result == load(dest)
    else:
        write_json(dest, result)
    print('Heads', len(result['cars']), result['mesh'])
