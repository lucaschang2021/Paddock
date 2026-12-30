"""Second-angle inspections on the installed first-surface mesh.

Use the existing wheel-only photographs and point picks.  Neither the scale
nor the lens is fit to a nose or halo point.  Keep the occluded reference
geometry separate.  A silhouette distance is not an inferred CAD correction.
A526 uses this same Suzuka frame in its finer Datum study.
"""
from hashlib import sha256
import json
from pathlib import Path
import os

from PIL import Image
import numpy as np
from alternate_views import (INDEX, GRID, solve, PERTURB, wheels, facing,
                             exposure, extents, project)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def measure(source, ref, case, car):
    path = (ref / case['file']).resolve()
    if ref.resolve() not in path.parents or digest(path) != case['sha256']:
        raise ValueError(f"Photo changed for {car.code}")
    with Image.open(path) as im:
        assert tuple(case['size']) == im.size
    nominal, tyre, hub = solve(car, case)
    variants = [solve(car, case, p)[0] for p in PERTURB]
    hull, axle = wheels(car, case)
    hidden = exposure(car, source, case, nominal, variants, False, True)
    seen = facing(car, source, nominal, variants, case, True, True)
    result = dict(file=case['file'], sha256=case['sha256'], size=case['size'],
                  width=case['width'], lens=nominal.round(8).tolist(),
                  trials=np.round(variants, 8).tolist(), pickedTyres=case['tyres'],
                  pickedHubs=case['hubs'], hubs=project(nominal, axle).round(3).tolist(),
                  tyres=extents(nominal, hull).round(3).tolist(),
                  tyreError=round(float(tyre), 4),
                  hubError=round(float(hub), 4) if hub is not None else None)
    for part in ('nose', 'halo'):
        cut = hidden[part]
        face = seen[part]
        probes = np.array(case[part])
        edges = np.array(face['edge'])
        # Dispersion of nearest locations can be high near an interruption,
        # even when the two distances happen to have similar magnitudes.
        jump = np.linalg.norm(edges - np.array(cut['edge']), axis=1)
        assert len(probes) == len(face['sensitivity']) == len(edges)
        assert np.allclose(np.linalg.norm(edges - probes, axis=1), face['error'], atol=.001)
        assert all(t.startswith('M') for t in face['path'])
        result[part] = dict(face, isolated=cut, points=case[part],
                            locationDelta=jump.round(3).tolist())
    return result


def survey(mesh, ref, study):
    data = json.loads(INDEX.read_bytes())
    keys = [car.code.replace(' ', '-') for car in GRID]
    assert list(data) == keys and len(set(c['sha256'] for c in data.values())) == 11
    photographs = json.loads((INDEX.parents[2]/'assets_ref/index.json').read_bytes())
    primary = {s['sha256'] for team in photographs['teams'].values()
               for s in [team['profile'], *team['photographs']]}
    assert not primary.intersection(c['sha256'] for c in data.values())
    source = mesh.read_bytes()
    report = dict(mesh=sha256(source).hexdigest(), anchors=digest(INDEX),
                  method=digest(Path(__file__)), optics=digest(INDEX.with_suffix('.py')),
                  perturbations=PERTURB, cars={})
    for car, code in zip(GRID, keys):
        row = report['cars'][code] = measure(source, ref, data[code], car)
        print(code, 'wheel', row['tyreError'], 'hub', row['hubError'],
              *(f"{key} {row[key]['mean']} +/-{row[key]['worstShift']} max {max(row[key]['error'])}"
                for key in ('nose','halo')), flush=True)
    report['count'] = {k: sum(len(r[k]['points']) for r in report['cars'].values())
                       for k in ('nose', 'halo')}
    assert report['count'] == dict(nose=53, halo=44)
    dest = study / 'Secondary.json'
    pending = dest.with_suffix('.pending')
    with pending.open('x', encoding='utf8') as stream:
        json.dump(report, stream, separators=(',', ':'), allow_nan=False)
    os.replace(pending, dest)
    print(dest, dest.stat().st_size, report['mesh'], flush=True)


if __name__ == '__main__':
    import argparse
    args = argparse.ArgumentParser(description=__doc__)
    for name in ('mesh', 'reference', 'study'):
        args.add_argument(name, type=Path)
    opt = args.parse_args()
    survey(opt.mesh, opt.reference, opt.study)
