"""MCL40 detachable main plane and two-stage supports. Millimetres.

Recheck the assembled nose mount, both motion stops, the full flap arc
and two independent photographic apertures before issuing a STEP layer.
"""
from pathlib import Path
import json
import math
import numpy as np

from forebody_wall_fit import setup, inputs, digest, read
from forebody_mcl_bridge import CODE, PLANE, LEGS, SHOES, BUNDLE, fittings

KIT = dict(study='Main plane and front bridge',
           modules={0: 'Leading section', 1: 'Saddle supports'})


def authors():
    return {name: digest(Path(__file__).with_name(name)) for name in
            ('forebody_mcl_bridge.py', 'forebody_bridge_fit.py',
             'forebody_bridge_sight.py')}


def parents(root):
    return {k: digest(root/k) for k in ('MCL40.step', 'MCL40-Cap.step',
            'Checks/MCL40-Cap.json', 'MCL40-Wall.step', 'Checks/MCL40-Wall.json')}


def verify(root, row):
    assert row['code'] == CODE and row['file'] == CODE+'-Bridge.step'
    assert row['sha256'] == digest(root/row['file'])
    assert row['authors'] == authors() and row['source'] == parents(root)
    assert [p['local'] for p in row['items']] == sorted(BUNDLE)
    for p in row['items']:
        assert p['id'] == 683+p['local'] and p['replace'] and p['group'] == 1
        assert p['sg'] == int(p['local'] != PLANE)
    check = row['validation']
    assert check['travel']['poses'] == 25 and check['travel']['newContacts'] == 0
    assert check['flap']['minimumMM'] > 5. and check['flap']['samples'] == 101
    for info in row['photo'].values():
        assert info['after']['blocked'][0] == 0 and info['before']['blocked'][0] == info['pixels']
        assert np.all(np.array(info['after']['mae']) < info['before']['mae'])


def stroke(car, layers):
    """Minimum distance to the actual nearest moving element on each side."""
    import trimesh
    from white_kinematics import fore, hinge_transform
    from manifold3d import Manifold, Mesh

    def shape(pair):
        mesh = trimesh.Trimesh(*pair)
        assert mesh.is_volume and mesh.is_watertight
        result = Manifold(Mesh(np.ascontiguousarray(mesh.vertices, 'f'),
                               np.ascontiguousarray(mesh.faces, 'u4')))
        assert not result.is_empty()
        return result

    table = {}
    angles = np.linspace(0., 3.35, 101)
    for sign in (-1, 1):
        _, _, pivot, axis = fore(car, sign)
        def same(row):
            points = row[1][0]
            if row[0].name == 'First flap':
                # One full-width moving blade plus two fixed outboard tips.
                return points[:, 2].min() < 0. < points[:, 2].max()
            return points[:, 2].mean()*sign > 0.
        def one(label):
            part, = [r for r in layers if r[0].name == label and same(r)]
            return part
        flap = one('First flap')
        for k, precision in enumerate(('native', 'compact'), 1):
            blade = shape(flap[k])
            supports = [shape(one(name)[k]) for name in ('Nose pylon', 'Pylon shoe return')]
            gap = []
            for a in angles:
                r, t = hinge_transform(pivot, axis, math.radians(-a))
                moved = blade.transform(np.column_stack((r, t)))
                gap.append([body.min_gap(moved, 25.) for body in supports])
            table[str(sign)+'/'+precision] = dict(minimum=np.min(gap, axis=0).round(5).tolist(),
                                                 closest=angles[np.argmin(gap, axis=0)].tolist())
    value = float(min(min(s['minimum']) for s in table.values()))
    assert value > 5., table
    return dict(minimumMM=value, samples=len(angles), terminal=3.35, pairs=table)


def crossing(car, old, new):
    import trimesh
    from forebody_checks import mesh_verify, static_pairs, travel, sample_layers
    from track_bridge_check import embed
    from sculpt import part_mesh
    stats = {}
    for i in BUNDLE:
        item = new[i]
        result = stats[str(i)] = mesh_verify(item, True)
        assert result['mobileFaces'] == result['faces']
        # The automatic ear triangulator may change cap diagonals on
        # the two compound seats. All sidewalls and both cap perimeters
        # must keep their exact original indices.
        a, b = (part_mesh(p)[1] for p in (old[i], item))
        assert a.shape == b.shape
        changed = np.flatnonzero((a != b).any(1))
        if len(changed):
            assert i != PLANE and np.min(changed) >= len(a)-2*(28-2)
            def contour(faces):
                pairs = np.vstack((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
                edges, counts = np.unique(np.sort(pairs, axis=1), axis=0, return_counts=True)
                assert counts.max() <= 2
                return edges[counts == 1]
            assert np.array_equal(contour(a[changed]), contour(b[changed]))
        result['capChanges'] = changed.tolist()
        packed = trimesh.Trimesh(*sample_layers([item])[0][2])
        assert packed.is_volume and packed.is_watertight and packed.euler_number == 2
        result['packedVolume'] = float(packed.volume)
    assert all(new[i] is old[i] for i in range(len(old)) if i not in BUNDLE)
    prior, n = static_pairs(car, old, BUNDLE)
    revised, m = static_pairs(car, new, BUNDLE)
    assert prior == revised and len(prior) == 14, prior ^ revised
    layers = sample_layers(new)
    check = [embed(layers, i, 'Main plane') for i in (1, 2)]
    print('Static and both support seats verified', flush=True)
    movement = travel(car, new, 25)
    gap = stroke(car, layers)
    return dict(mesh=stats, contacts=sorted(revised), tested=[n, m],
                embedded=check, travel=movement, flap=gap)


def candidate(root, study, ref, path):
    from forebody_bridge_sight import survey_fit
    from forebody_rear_package import export, reimport
    from forebody_front_package import fingerprint
    from forebody_arch import overlap
    from forebody_checks import validate_solid, number
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    from sculpt import part_mesh
    from step import build, check

    car, _, old, _ = inputs(root, CODE)
    new = fittings(old)
    photo = survey_fit(root, study, ref)
    print('Leading edge', *(k['after']['mae'] for k in photo.values()), flush=True)
    validation = crossing(car, old, new)
    print('Full flap travel', validation['flap'], flush=True)
    solids = {i:build(new[i], 0) for i in BUNDLE}
    modes = {i:(int(i != PLANE), 'leading' if i == PLANE else 'stay' if i in LEGS else 'return')
             for i in BUNDLE}
    packet = dict(work=solids, parts={i:new[i] for i in BUNDLE}, modes=modes, original=len(old))
    items = export(path, car, packet, **KIT)
    loaded = reimport(path, car, items, **KIT)
    for row in items:
        i = row['local']
        vol = validate_solid(car, new[i])
        solid = loaded[i]
        si = BOPAlgo_CheckerSI()
        si.AddArgument(solid)
        si.SetLevelOfCheck(5)
        si.SetRunParallel(False)
        si.SetNonDestructive(True)
        si.Perform()
        assert not si.HasErrors() and si.DS().Interferences().Extent() == 0
        assert abs(check(solid)-vol) < max(.002, 2.e-6*vol)
        row.update(net=fingerprint(new[i].data[0]), baseline=fingerprint(old[i].data[0]),
                   facets=fingerprint(part_mesh(new[i])[1].astype('<i4')))
    # Use the delivered (already seated) nose rather than an approximation
    # of the inner shell. Attachment overlaps are deliberate insertion
    # depths. A return itself must not run through the primary foil.
    cap = read(root/'Checks'/'MCL40-Cap.json')['step']
    assert cap['items'][0]['net'] == fingerprint(old[0].data[0])
    from forebody_arch import FRONT
    loaded[0] = reimport(root/cap['file'], car, cap['items'],
                         study='Front details', modules={0:FRONT[0]})[0]
    seats = []
    for leg, shoe in zip(LEGS, SHOES, strict=True):
        section = [overlap(loaded[a], loaded[b]) for a, b in
                   ((0, leg), (PLANE, leg), (leg, shoe), (PLANE, shoe))]
        assert min(section[:3]) > 1. and section[-1] == 0., section
        seats.append(section)
    assert np.allclose(*seats, rtol=.00001, atol=.001), seats
    record = dict(code=CODE, source=parents(root), authors=authors(), photo=photo,
                  file=CODE+'-Bridge.step', sha256=digest(path), items=items, validation=validation,
                  jointVolumes=dict(fields=['collar', 'foot', 'return', 'foilReturn'], mm3=seats))
    return json.loads(json.dumps(record, default=number, allow_nan=False))


def issue(root, work, trial=False):
    setup(root)
    assert __debug__ and root.name == 'Forebody' and work.name == 'latest'
    asset = root/(CODE+'-Bridge.step')
    receipt = root/'Checks'/(CODE+'-Bridge.json')
    staged = work.parent/'shared'/'exchange'/'Bridge.pending.step'
    mark = receipt.with_suffix('.pending')
    assert all(q.resolve() == q and not q.is_symlink() for q in (asset, receipt, staged, mark))
    if asset.exists() or receipt.exists():
        verify(root, read(receipt))
        print('Current', asset.name)
        return
    assert not staged.exists() and not mark.exists()
    with staged.open('xb'):
        pass
    try:
        record = candidate(root, work/'checks', work.parent/'shared'/'reference', staged)
        assert not asset.exists() and not receipt.exists()
        staged.rename(asset)
        try:
            verify(root, record)
            if not trial:
                with mark.open('x', encoding='utf8') as fp:
                    json.dump(record, fp, indent=1, allow_nan=False)
                assert read(mark) == record
                mark.rename(receipt)
        finally:
            if not receipt.exists():
                assert digest(asset) == record['sha256'] and not staged.exists()
                asset.rename(staged)
        print('Trial' if trial else 'Issued', record['file'], record['jointVolumes'], flush=True)
    finally:
        for path in (mark, staged):
            if path.is_file() and not path.is_symlink() and path.resolve() == path:
                path.unlink()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('--trial', action='store_true')
    args = parser.parse_args()
    issue(args.folder.resolve(), args.work.resolve(), args.trial)
