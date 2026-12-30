"""Check installed wing accessories, then issue only those small STEP solids.

The control-point file is shared with the app. X points aft, the second
component points up. STEP uses (x,-z,y). Replacements retain the global
component numbers of the Forebody assembly. The two new VF-26 covers
start immediately after the Halo housing, including all trim layers.
"""
from pathlib import Path
import json
import sys
import numpy as np

import forebody_flick as mod
import forebody_flick_witness as test
import forebody_wall_fit as panel
from forebody_wall_fit import read, digest

CASE = dict(study='Outboard instruments', modules={1: 'Vane supports'})


def authors():
    return {f.name: digest(f) for f in (
        Path(mod.__file__), Path(test.__file__), Path(__file__), Path(panel.__file__))}


def source(root, code):
    parts = [code+'-Wall.step', 'Checks/'+code+'-Wall.json',
             code+'-Under.step', 'Checks/'+code+'-Under.json']
    return {name: digest(root/name) for name in parts}


def verify(root, code):
    p = read(root/'Checks'/(code+'-Flick.json'))
    assert p['code'] == code and p['authors'] == authors() and p['sources'] == source(root, code)
    assert p['file'] == code+'-Flick.step' and digest(root/p['file']) == p['sha256']
    assert p['travel']['poses'] == 25 and not p['travel']['newContacts']
    assert p['contacts']['delta'] == [] and p['witness']['mesh']['ratio'] < 1.
    assert sum(not r['replace'] for r in p['items']) == (2 if code == 'VF-26' else 0)
    return p


def measure(layers, code):
    from track_links_check import ray_hits
    from sculpt import part_mesh
    from geometry import periodic
    # Shoot rays toward both surfaces at the entire mounting chord. The
    # innermost control plane must end in the wall, never at the inboard skin.
    c, before, after, ids = layers
    record = dict(window=test.BOOK[code])
    for key, packed in (('mesh', False), ('packed', True)):
        a, b = (test.read_side(code, ps, packed) for ps in (before, after))
        row = record[key] = dict(before=a, after=b, ratio=b['vanePx']/a['vanePx'])
        print(code, key, 'vane', round(a['vanePx'], 4), round(b['vanePx'], 4), flush=True)
        assert all(b[t] < a[t] for t in ('vanePx', 'sectionPx', 'spanPx'))
        assert b.get('podPx', 0.) < a.get('podPx', 2.)
        walls = {}
        for p in after:
            if p.name == 'Front endplate' and p.group == 1:
                v, f = part_mesh(p)
                if packed:
                    v = np.rint(v.astype('f')*8)/8.
                walls[int(np.sign(v[0, 2]))] = v[:, :3].copy(), f
        assert set(walls) == {1, -1}
        checks = []
        for i in ids:
            item = after[i]
            if item.name not in (mod.VANE, mod.STEM):
                continue
            ctrl = item.data[0][0]
            a = periodic(len(ctrl), 12)[0]@ctrl
            if packed:
                a = np.rint(a.astype('f')*8)/8.
            sign = int(np.sign(a[0, 2]))
            v, f = walls[sign]
            cuts = []
            for origin, direction in ((585., 1.), (715., -1.)):
                q = a.copy()
                q[:, 2] = sign*origin
                d, _ = ray_hits(v, f, q, np.tile([0., 0., sign*direction], (len(a), 1)))
                assert np.isfinite(d).all(), (code, i, key, 'unseated')
                cuts.append(origin+d*direction)
            inner, outer = cuts
            stem = abs(a[:, 2])
            result = dict(local=i, part=item.name, count=len(a), root=float(stem.min()),
                          inboardMM=float((stem-inner).min()), minSeatMM=float((outer-stem).min()),
                          maxSeatMM=float((outer-stem).max()))
            print('Mount', code, key, i, round(result['inboardMM'], 3),
                  round(result['minSeatMM'], 3), round(result['maxSeatMM'], 3), flush=True)
            assert result['inboardMM'] > 2. and result['minSeatMM'] > .6 and result['maxSeatMM'] < 8.
            checks.append(result)
        assert len(checks) == (4 if code in mod.OFFSETS else 2)
        row['roots'] = checks
    if code in test.CHECK:
        view = record['secondCamera'] = test.read_check(code, before, after)
        assert view['after']['spanPx'] < view['before']['spanPx']
        assert view['after']['podPx'] < 5.
    return record


def positions(root, code):
    c, _, before, _ = panel.inputs(root, code)
    after = mod.installed(code, before)
    ids = [i for i, p in enumerate(after) if i >= len(before) or p is not before[i]]
    changed = [after[i].name for i in ids]
    assert changed.count(mod.VANE) == 2 and changed.count(mod.SHOE) == (2 if code == 'VF-26' else 0)
    assert changed.count(mod.POD) == changed.count(mod.STEM) == (2 if code in mod.OFFSETS else 0)
    for name in set(changed):
        a, b = (after[i].data[0].reshape(-1, 3) for i in ids if after[i].name == name)
        assert np.allclose(np.sort(a, 0), np.sort(b*[1., 1., -1.], 0), atol=.00001, rtol=0.)
    return c, before, after, ids


def accessories(c, stock, new, ids, root, code, path):
    from forebody_front_package import shared, fingerprint, validate_solid, mesh_verify, build, export, reimport
    from forebody_cowl_fit import spacing
    from forebody_joint_mesh import tessellate
    limit = read(root/'Checks'/(code+'-Under.json'))['items'][0]['local']+1
    pockets, reports, parts = {}, {}, {}
    for i in ids:
        p = new[i]
        assert p.group == 1 and p.kind == 'skin'
        j = i if i < len(stock) else limit+i-len(stock)
        assert i < len(stock) or p.name == mod.SHOE
        parts[j] = p
        reports[j] = dict(solid=validate_solid(c, p), mesh=mesh_verify(p, True),
                          net=fingerprint(p.data[0]),
                          baseline=fingerprint(stock[i].data[0]) if i < len(stock) else None)
        pockets[j] = build(p, 0)
    pack = dict(work=pockets, parts=parts, modes={j: (1, 15) for j in parts}, original=limit)
    entries = export(path, c, pack, **CASE)
    bodies = reimport(path, c, entries, **CASE)
    assert set(bodies) == set(parts)
    for r in entries:
        j = r['local']
        r.update(reports[j])
        assert r['replace'] == (j < limit) and r['id'] == j+len(shared())
        if r['part'] == mod.SHOE:
            facing = parts[j].data[0][0, 0, 2]
            k, = (k for k, item in parts.items() if item.name == mod.VANE and item.data[0][0, 0, 2]*facing > 0.)
            gap = spacing(bodies[k], bodies[j])
            print('Cover seat', r['id'], gap, flush=True)
            assert .12 < gap < .39
            rec, _ = tessellate(bodies[j], mod.SHOE)
            assert rec['fallbackCount'] == 0 and rec['error'] < .003
            r.update(standMM=gap, seat=k, meshError=rec['error'])
    return dict(file=code+'-Flick.step', sha256=digest(path), items=entries)

def run(root, work, code, stage):
    from forebody_checks import static_pairs, travel, number
    assert stage in ('probe', 'study', 'issue', 'verify') and code in mod.STATIONS and __debug__
    step = root/(code+'-Flick.step')
    report = root/'Checks'/(code+'-Flick.json')
    if report.exists() or stage == 'verify':
        print('Verified', code, verify(root, code)['sha256'][:14], flush=True)
        return
    panel.validated(root, code)
    layers = positions(root, code)
    c, before, after, ids = layers
    record = dict(code=code, authors=authors(), sources=source(root, code),
                  witness=measure(layers, code))
    if stage == 'probe':
        return
    prior, n = static_pairs(c, before, [i for i in ids if i < len(before)])
    target, m = static_pairs(c, after, ids)
    assert target == prior, sorted(prior ^ target)
    record['contacts'] = dict(before=n, after=m, seated=sorted(target), delta=[])
    record['travel'] = travel(c, after)
    hold = work/'profile'/'Flick.pending.step'
    note = hold.with_suffix('.json')
    for p in (hold, note, step, report):
        assert not p.is_symlink() and not p.exists() and p.resolve() == p
    try:
        record.update(accessories(c, before, after, ids, root, code, hold))
        with note.open('x', encoding='utf8') as fp:
            json.dump(record, fp, default=number, indent=2, allow_nan=False)
        r = read(note)
        assert r['sha256'] == digest(hold)
        if stage == 'issue':
            hold.rename(step)
            try:
                note.rename(report)
            except Exception:
                if digest(step) == r['sha256']:
                    step.rename(hold)
                raise
            verify(root, code)
        else:
            result = work/'checks'/(code+'-FlickStudy.json')
            assert result.resolve() == result and not result.is_symlink()
            note.replace(result)
    finally:
        for p in (hold, note):
            if p.exists() and not p.is_symlink():
                p.unlink()
    print('Vane', code, stage, len(ids), record['sha256'][:12], flush=True)


if __name__ == '__main__':
    root, work, mode, *keys = sys.argv[1:]
    panel.setup(Path(root))
    failed = []
    for label in keys:
        try:
            run(Path(root), Path(work), label, mode)
        except Exception:
            import traceback
            traceback.print_exc()
            failed.append(label)
    if failed:
        raise SystemExit('Review '+' '.join(failed))
