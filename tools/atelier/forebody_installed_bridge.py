"""Refresh registered bridge contours without changing the MCL40 fit protocol.

All camera, contact and visibility tests use the original measurement library.
Join both the VCARB webs and A526 revised spars and collars to the STEP IDs.
"""
from pathlib import Path
from hashlib import sha256
import json
import numpy as np

from forebody_wall_fit import setup, inputs
from forebody_vcarb_arch import CODE,installed as fit
from forebody_bridge_sight import (registration as base_registration, BRIDGE, keys, cameras,
                                    render_paths, rays, CUTS, orthographic, oblique, window)


def registration(fore, code, raw, installed=True):
    from registration import parts as split
    from forebody_drive import resample
    from sculpt import part_mesh
    from forebody_front_package import fingerprint
    from forebody_web import CODE as A526, apply as web
    if code not in (CODE,A526):
        return base_registration(fore, code, raw, installed)
    assert installed
    car, _, group, _ = inputs(fore, code)
    if code==A526:
        from forebody_chin_fit import signature
        from forebody_spoon import apply as leading
        group=leading(car,web(car,group))
        plane,=json.loads((fore/'Checks/A526-Spoon.json').read_bytes())['items']
        assert signature(group[plane['local']])==plane['net']
        fitted=json.loads((fore/'Checks/A526-Web.json').read_bytes())
        assert all(signature(group[r['local']])==r['net'] for r in fitted['items'])
    else:
        group=fit(car,group)
    v, f, masks = split(raw, car)
    marks = np.full(len(f), 7, 'u1')
    marks[masks['plane']] = 6
    marks[masks['nose']] = 1
    ids = np.flatnonzero(masks['plane'])
    fk = keys(v)[f[ids]]
    receipt = []
    legs = []
    for i, part in enumerate(group):
        if part.group != 1 or part.name not in BRIDGE:
            continue
        xyz, triangles = part_mesh(resample(part))
        active = np.unique(keys(xyz))
        assert np.isin(active, fk).all(), (code, part.name)
        match = ids[np.isin(fk, active).all(1)]
        assert len(match) >= .55*len(triangles) and (marks[match] == 6).all()
        marks[match] = BRIDGE[part.name]
        if part.name == 'Nose pylon':
            legs.append(xyz[:, :3])
        receipt.append(dict(part=part.name, index=i, net=fingerprint(part.data[0]),
                            nodes=len(active), triangles=len(match)))
    assert len(legs) == 2 and len([r for r in receipt if r['part'] == 'Pylon shoe return']) == 2
    assert (marks[masks['car']] == 2).any()
    full = masks['car']
    return car, v, f[full], marks[full], np.vstack(legs), receipt


def publication(fore, mesh, ref, study):
    setup(fore)
    raw = mesh.read_bytes()
    digest = sha256(raw).hexdigest()
    reports = {}
    for name in ('WheelTrace', 'WheelCamera', 'Secondary'):
        reports[name] = sha256((study/(name+'.json')).read_bytes()).hexdigest()
    document = json.loads((study/'Secondary.json').read_bytes())
    assert digest == document['mesh'] and len(document['cars']) == 11
    methods=('forebody_bridge_sight.py','forebody_vcarb_arch.py','forebody_web.py','forebody_installed_bridge.py')
    report = dict(mesh=digest, inputs=reports, method=sha256(Path(__file__).read_bytes()).hexdigest(),
                  modules={k:sha256(Path(__file__).with_name(k).read_bytes()).hexdigest() for k in methods},
                  cars={})
    for code in document['cars']:
        rows = cameras(study, ref, code)
        *geometry, parts = registration(fore, code, raw)
        result = report['cars'][code] = dict(parts=parts)
        for key in ('side', 'angle'):
            result[key] = render_paths(geometry, rows, key)
        if code == 'MCL40':
            old = json.loads((fore/'Checks'/'MCL40-Bridge.json').read_bytes())
            car, v, f, marks, _ = geometry
            stock = rays(v, f, marks)
            for key, bounds in CUTS.items():
                metrics = old['photo'][key]
                opt = orthographic(car, *rows[:2]) if key == 'side' else oblique(rows[-1])
                blocked = int(np.count_nonzero(window(stock, opt, bounds)))
                result[key]['measured'] = dict(metrics, installedBlocked=blocked)
                assert blocked < .1*metrics['pixels'], (key, blocked)
        print(code, *(f"{k}: {result[k]['visible']} / {result[k]['samples']}"
                      for k in ('side', 'angle')), flush=True)
    dest = study/'BridgeSight.json'
    tmp = dest.with_suffix('.pending')
    assert not dest.is_symlink() and not tmp.exists() and not tmp.is_symlink()
    with tmp.open('x', encoding='utf8') as fp:
        json.dump(report, fp, separators=(',', ':'), allow_nan=False)
    assert json.loads(tmp.read_bytes()) == report
    tmp.replace(dest)


if __name__ == '__main__':
    import sys
    assert __debug__
    publication(*(Path(q).resolve() for q in sys.argv[1:]))
