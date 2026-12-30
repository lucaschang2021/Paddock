"""Measure and round-trip the detachable outboard panels and A526 nose.

The photos stay in the user's library. The 12 picks per car refer to the
native row, with the fixed camera from bahrain.json. No registration is
performed during this comparison. Recheck on the quantized surface too.
"""
from collections import defaultdict
from pathlib import Path
import hashlib
import json
import sys
import numpy as np

from forebody_photograph import setup, mounted
from forebody_wall import WALL, recipe, apply, limits, PROFILE


def digest(p):
    with p.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def authors():
    return {name: digest(PROFILE.with_name(name)) for name in
            ('forebody_wall.py', PROFILE.name, 'forebody_wall_fit.py',
             'endplate_targets.json', 'bahrain.json', 'track_endplate_check.py')}


def inputs(root, code):
    from forebody_live_mesh import seal
    from forebody_front_package import fingerprint
    c, earlier = mounted(code)
    stock = seal(code, earlier)
    cap = read(root/'Checks'/(code+'-Cap.json'))
    assert cap['step']['items'][0]['net'] == fingerprint(stock[0].data[0])
    fitted = apply(code, stock)
    indices = [i for i, p in enumerate(fitted) if p is not stock[i]]
    assert [stock[i].name for i in indices] == (['Survival cell and nose'] if code == 'A526' else [])+[WALL]*2
    assert all(np.array_equal(stock[i].data[0].shape, fitted[i].data[0].shape) for i in indices)
    a, b = (fitted[i].data[0] for i in indices[-2:])
    if not np.allclose(np.sort(a.reshape(-1, 3), axis=0),
                       np.sort((b*[1, 1, -1]).reshape(-1, 3), axis=0), rtol=0., atol=1.e-6):
        raise ValueError('Unsymmetrical panels on '+code)
    return c, stock, fitted, indices


def tables(parts):
    from sculpt import part_mesh
    from compact_faces import display_faces
    tables = [defaultdict(list) for _ in range(2)]
    for p in parts:
        if p.group != 1:
            continue
        v, f = part_mesh(p)
        src = v.astype('f')
        compact = np.rint(np.column_stack((src[:, :3]*8., src[:, 3:6]*32767., src[:, 6]))).astype('<i2')
        faces = display_faces(compact, f, src)
        tables[0][p.name].append((v[:, :3], f))
        tables[1][p.name].append((compact[:, :3].astype(float)/8., faces))
    return tables


def inspect(c, table, camera, code, views, target, second):
    import track_endplate_check as ep
    shell, = ep.one(table, WALL, -1)
    marks = target['side'][code]
    a = ep.silhouette(shell, c, camera, marks+second)
    dist = np.linalg.norm(np.subtract(a['closest'], marks+second), axis=1)
    a['series'] = [round(float(t.mean()), 5) for t in np.split(dist, 2)]
    a['limits'] = limits(c, shell[0]).min(0).round(5).tolist()
    a['joints'] = []
    a['mounts'] = []
    if code in target['crest']:
        sign = -np.sign(views['reference']['lens'][0])
        part, = ep.one(table, WALL, sign)
        a['oblique'] = {key: ep.crest_projection(part, target, code, views[key]['lens'])
                        for key in ('reference', 'wheelFit')}
    for side in (-1, 1):
        wall, = ep.one(table, WALL, side)
        row = ep.shell_landings(table, side)
        if code == 'W17':
            row.update(ep.wall_test(c, table, side, target))
        a['mounts'].append(row)
        hits = {name: [i for i, pair in enumerate(ep.one(table, name, side))
                       if ep.overlap(wall, pair)] for name in table if name != WALL}
        a['joints'].append({k: v for k, v in hits.items() if v})
    return a


def fairing(c, piece):
    # Dense independent strips over the control net, including both caps.
    from geometry import axial, periodic
    a = piece.data[0]
    m = axial(len(a), 72)[0]
    uv = periodic(a.shape[1], 12)[0]@(m@a.reshape(len(a), -1)).reshape(len(m), -1, 3)
    space = limits(c, uv.reshape(-1, 3)).min(0)
    top = uv[np.arange(len(uv)), uv[:, :, 1].argmax(1)]
    chord = np.diff(top, axis=0)
    travel = np.linalg.norm(chord, axis=1)
    assert travel.min() > 0
    return dict(points=len(uv)*uv.shape[1], limits=space.round(6).tolist(),
                ridge=top[::18].round(5).tolist())


def measure(root, code, c, before, after, ids):
    target = read(PROFILE.with_name('endplate_targets.json'))
    camera, = (q for q in read(PROFILE.with_name('bahrain.json'))['studies'] if q['id'] == c.id)
    source = root.parent/'Track'/'Checks'/'WheelPose.json'
    pose, = (q for q in read(source)['cars'] if q['code'] == code)
    sample = recipe(code)['samples']
    rec = dict(pose=digest(source), plate=camera['plate'], row=camera['row'],
               primary=target['side'][code], second=sample)
    for tag, parts in [('before', before), ('after', after)]:
        raw, compact = tables(parts)
        rec[tag] = {key: inspect(c, t, camera, code, pose['oblique'], target, sample)
                    for key, t in [('source', raw), ('mobile', compact)]}
        rec[tag]['wall'] = fairing(c, parts[ids[-2]])
    assert min(rec['after']['wall']['limits']) > .1
    for key in ('source', 'mobile'):
        old, now = [rec[t][key] for t in ('before', 'after')]
        print('Endplate', code, key, old['series'], now['series'], flush=True)
        assert now['joints'] == old['joints'], (code, key, 'contact change')
        assert min(now['limits']) > .1 and now['meanPx'] < old['meanPx']
        assert max(np.subtract(now['series'], old['series'])) < .03
        if code == 'W17':
            assert all(p['meanPx'] <= q['meanPx']+.055
                       for p, q in zip(now['mounts'], old['mounts']))
        for label, item in now.get('oblique', {}).items():
            prev = old['oblique'][label]
            for metric in ('spanError', 'shape', 'error'):
                assert item[metric] <= prev[metric]+(.12 if key == 'mobile' else .045), (
                    code, key, metric, prev[metric], item[metric])
    return rec


def alpine(c, original, updated):
    from forebody_cap_trials import alpine_views
    from forebody_photograph import measure as score, review
    from forebody_checks import gauge, bridges, section_report
    from tip_sweep import states
    from geometry import periodic
    from tip_pair_study import exterior
    scan = alpine_views(c)
    result = {}
    for label, parts in [('before', original), ('after', updated)]:
        part = parts[0]
        row = review(c, parts)
        row['paired'] = {key: dict(all=score(v), odd=score(v[1::2])) for key, (v, _) in scan(part).items()}
        row['flow'] = states(part.data[0]).tolist()
        result[label] = row
    first, last = result['before'], result['after']
    assert first['halo'] == last['halo']
    for key, r in last['paired'].items():
        for tag in ('all', 'odd'):
            assert r[tag]['mae'] < first['paired'][key][tag]['mae']
    assert last['upper']['meanPx'] < first['upper']['meanPx']+.03
    flow = np.subtract(last['flow'], first['flow'])
    assert max(flow[:4]) <= .381 and flow[4] <= 25 and min(last['flow'][-2:]) > .1
    ds = np.r_[np.arange(.5, 81., .5), np.arange(81., 711., 1.), np.arange(720., 1851., 10.)]
    a, b = (periodic(32, 6)[0]@exterior(p[0].data[0], ds)[0] for p in (original, updated))
    diff = np.ptp(b[:, :, 1], axis=1)-np.ptp(a[:, :, 1], axis=1)
    assert np.abs((a-b)[ds >= 710.]).max() < .0001
    assert diff.min() >= -.005
    sec = section_report(c, updated[0])
    guide = gauge(c, updated[0])[0]
    pack = bridges(c, updated)
    assert min(guide.values()) > 0 and guide['radius'] > 45.
    for state in pack.values():
        assert state['faces']['zero'] == state['faces']['reversed'] == 0
    for item in [sec, *(r['limits'] for r in pack.values())]:
        assert min(item[k] for k in ('reach','clearanceFront','minimumCover','side','keel','crown')) > .25
    assert sec['radius950'] >= 20. and sec['radiusXA'] >= 45.
    assert sec['minimumCurvaturePerM'] > 0 and sec['flankAngleDeg'] < .0001
    result.update(gauge=guide, bridges=pack, limits=sec,
                  change=dict(thickest=float(diff.max()), at=float(ds[diff.argmax()]),
                              minimum=float(diff.min()), count=len(ds),
                              halfWidth=float(np.abs((b-a)[:, :, 2]).max())))
    return result

def fixed_sections(note, body, original, origin):
    # Parameter shifts along the centreline require two independent inversions.
    from forebody_contour import surface, points
    a, b = surface(original)[0], surface(body)[0]
    def locate(curve):
        u, _, start, end = curve.Bounds()
        stamps = np.linspace(start, end, 4097)
        xx = np.array([curve.Value(u, float(t)).X() for t in stamps])
        j = int(xx.argmin())
        assert np.diff(xx[j:]).min() > 0
        def section(d):
            x = origin+d
            n = j+int(np.searchsorted(xx[j:], x))
            lo, hi = stamps[n-1:n+1]
            for _ in range(40):
                mid = float((lo+hi)*.5)
                if curve.Value(u, mid).X() < x:
                    lo = mid
                else:
                    hi = mid
            q = points(curve, mid, 1024)
            assert np.max(abs(q[:, 0]-x)) < .00001
            return q
        return section
    aa, bb = locate(a), locate(b)
    cuts = []
    for d in (2.,5.,10.,15.,20.,25.,30.,35.,35.5,45.,52.,55.,70.,100.,160.,235.,300.,425.,600.,710.,850.,1090.,1136.,1281.):
        p, q = aa(d), bb(d)
        if d >= 710:
            assert np.max(abs(p-q)) < .0001
        z = np.ptp(q[:, 2])
        assert z+.005 >= np.ptp(p[:, 2])
        cuts.append(dict(setback=d, old=np.ptp(p[:, 2]), new=z, width=np.ptp(q[:, 1]),
                         upper=q[:, 2].max()-p[:, 2].max(), lower=q[:, 2].min()-p[:, 2].min()))
    note['sections'] = cuts


def module(temp, code, c, base, new, ids):
    from forebody_front_package import fingerprint, build, export, reimport, shared
    from forebody_checks import validate_solid, mesh_verify
    work, groups, reports = {}, {}, {}
    for i in ids:
        p = new[i]
        assert p.kind == 'skin' and p.group == int(i != 0)
        groups[i] = (p.group, 14+p.group)
        reports[i] = dict(solid=validate_solid(c, p), mesh=mesh_verify(p, True),
                          net=fingerprint(p.data[0]), baseline=fingerprint(base[i].data[0]))
        work[i] = build(p, 0)
    names = {1: 'Wing and vane'}
    if 0 in ids:
        names[0] = 'Forebody shell'
    desc = dict(study='Front details', modules=names)
    parts = dict(work=work, parts=new, modes=groups, original=len(base))
    entries = export(temp, c, parts, **desc)
    reopened = reimport(temp, c, entries, **desc)
    assert set(reopened) == set(ids)
    for entry in entries:
        i = entry['local']
        entry.update(reports[i])
        assert entry['replace'] and entry['id'] == i+len(shared())
        if i == 0:
            fixed_sections(entry, reopened[i], build(base[i], 0), base[i].data[0][:, :, 0].min())
    return dict(file=code+'-Wall.step', sha256=digest(temp), items=entries)


def parents(root, code):
    paths = [code+'.step', code+'-Cap.step', 'Checks/'+code+'-Cap.json']
    if (root/(code+'-Front.step')).exists():
        paths += [code+'-Front.step', 'Checks/'+code+'-Front.json']
    return {p: digest(root/p) for p in paths}


def validated(root, code):
    r = read(root/'Checks'/(code+'-Wall.json'))
    assert r['code'] == code and r['plan'] == recipe(code) and r['authors'] == authors()
    assert r['source'] == parents(root, code)
    assert r['step']['file'] == code+'-Wall.step' and digest(root/r['step']['file']) == r['step']['sha256']
    assert r['contacts']['delta'] == [] and r['travel']['poses'] == 25
    return r


def run(root, work, code, mode):
    from forebody_checks import static_pairs, travel, number
    assert mode in ('study', 'issue', 'verify') and __debug__
    step = root/(code+'-Wall.step')
    report = root/'Checks'/(code+'-Wall.json')
    if report.exists() or mode == 'verify':
        r = validated(root, code)
        print('Checked', code, r['step']['sha256'][:12], flush=True)
        return
    c, first, last, ids = inputs(root, code)
    results = measure(root, code, c, first, last, ids)
    data = dict(code=code, plan=recipe(code), source=parents(root, code), authors=authors(), audit=results)
    if code == 'A526':
        data['lip'] = alpine(c, first, last)
    incoming, n = static_pairs(c, first, ids)
    final, m = static_pairs(c, last, ids)
    data['contacts'] = dict(before=n, after=m, seated=len(final), delta=sorted(incoming ^ final))
    print(code, 'Assembly', data['contacts'], flush=True)
    assert incoming == final
    data['travel'] = travel(c, last)
    trial = work/'profile'/'Wall.pending.step'
    hold = work/'profile'/'Wall.pending.json'
    for path in (trial, hold, step, report):
        assert not path.exists() and not path.is_symlink() and path.resolve() == path
    try:
        data['step'] = module(trial, code, c, first, last, ids)
        with hold.open('x', encoding='utf8') as file:
            json.dump(data, file, default=number, allow_nan=False, indent=2)
        value = read(hold)
        assert value['step']['sha256'] == digest(trial)
        if mode == 'issue':
            trial.rename(step)
            try:
                hold.rename(report)
            except Exception:
                if digest(step) == value['step']['sha256']:
                    step.rename(trial)
                raise
            validated(root, code)
        else:
            path = work/'checks'/(code+'-WallStudy.json')
            assert not path.is_symlink() and path.resolve() == path
            hold.replace(path)
    finally:
        for f in (trial, hold):
            if f.exists() and not f.is_symlink():
                f.unlink()
    print('Panel', code, mode, ids, flush=True)


if __name__ == '__main__':
    root, work, mode, *codes = sys.argv[1:]
    setup(Path(root))
    errors = []
    for code in codes:
        try:
            run(Path(root), Path(work), code, mode)
        except Exception:
            import traceback
            traceback.print_exc()
            errors.append(code)
    if errors:
        raise SystemExit('Review required for '+' '.join(errors))
