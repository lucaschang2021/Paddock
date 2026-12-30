"""A small companion to WallPatch. Never replicate a complete car.

Only changed corners are carried over for the live livery. For the clay
study resample the wings independently and recheck them with the newly
densified endplates. The new covers use the re-opened B-reps directly.
"""
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import numpy as np

from forebody_flick_fit import CASE, mod, read, digest, verify, positions


def scale(p, factor):
    ctrl, a, b = p.data
    return replace(p, data=(ctrl, int(a*factor), int(b*factor)))


def white_parts(root, code, layers, issue, wall):
    from forebody_wall_packet import gypsum
    from forebody_checks import static_pairs, travel
    c, stock, fresh, ids = layers
    changes = [i for i in ids if i < len(stock)]
    before = stock.copy()
    lut = root/'Checks'/(code+'-Sampling.json')
    if lut.exists():
        book = read(lut)
        for i in changes:
            if str(i) in book['rows']:
                row = book['rows'][str(i)]
                assert row['part'] == before[i].name == mod.VANE
                before[i] = scale(stock[i], row['scale'])
    exact = {e['local']: e['volume'] for e in issue['items'] if e['replace']}
    assert sorted(exact) == changes
    expected = set(issue['contacts']['seated'])
    for k in (4, 5, 6):
        after = fresh.copy()
        # Compact sensor caps have a much tighter radius than the long
        # aerofoil. Their old polygon count is insufficient for a close-up.
        rates = {i: k if fresh[i].name == mod.VANE else k+6 for i in changes}
        for i in changes:
            after[i] = scale(fresh[i], rates[i])
        for i, report in wall['sampling'].items():
            if after[int(i)].name == 'Front endplate':
                after[int(i)] = scale(fresh[int(i)], report['scale'])
        try:
            fields = gypsum(c, before, after, changes)
            table = {}
            for i in changes:
                key = str(i)
                vol = float(fields[key+'_now_V'])
                n, old = (len(fields[key+t]) for t in ('_now_P', '_before_P'))
                table[key] = dict(vertices=n, before=old, scale=rates[i],
                                  volumeError=abs(vol/exact[i]-1.))
        except (ValueError, AssertionError, ArithmeticError) as e:
            if k == 6:
                raise
            print('Refine', code, k, str(e)[:170], flush=True)
            continue
        if max(r['volumeError'] for r in table.values()) > .0015:
            if k == 6:
                raise ValueError((code, k, table))
            continue
        seen, _ = static_pairs(c, after, ids)
        assert seen == expected, (code, k, seen ^ expected)
        assert travel(c, after) == issue['travel']
        return fields, table
    raise ValueError('No display sampling for '+code)


def prepare(root, work, code, study):
    from forebody_wall_packet import paint, archive
    from forebody_front_package import fingerprint
    layers = positions(root, code)
    c, stock, fresh, ids = layers
    wall = read(work/'checks'/(code+'-WallPacket.json'))
    assert not wall['test'] and wall['checks'] == digest(root/'Checks'/(code+'-Wall.json'))
    if study:
        source = work/'checks'/(code+'-FlickStudy.json')
        data = read(source)
    else:
        source = root/'Checks'/(code+'-Flick.json')
        data = verify(root, code)
    for e in data['items']:
        if e['replace']:
            i = e['local']
            assert e['net'] == fingerprint(fresh[i].data[0])
            assert e['baseline'] == fingerprint(stock[i].data[0])
    fields = paint(c, stock, fresh[:len(stock)])
    assert all(key.startswith('1-') for key in fields)
    path = (work/'profile' if study else root)/(code+'-FlickPatch.npz')
    archive(path, fields, study)
    rows, stats = white_parts(root, code, layers, data, wall)
    tmp = work/'profile'/(code+'-FlickClay.npz')
    archive(tmp, rows, True)
    out = work/'checks'/(code+'-FlickPacket.json')
    assert out.resolve() == out and not out.is_symlink()
    seal = dict(source=data['sha256'], code=code, test=study, reader=digest(Path(__file__)),
                patch=digest(path), white=digest(tmp), sampling=stats, checks=digest(source))
    out.write_text(json.dumps(seal, indent=2)+'\n', encoding='utf8')
    print('Transfer', code, len(stats), path.stat().st_size, tmp.stat().st_size,
          max(t['volumeError'] for t in stats.values()), flush=True)


def covers(root, code):
    import contextlib
    with contextlib.redirect_stdout(sys.stderr):
        from forebody_front_package import CARS, reimport
        from forebody_joint_mesh import tessellate
        record = verify(root, code)
        car = CARS[code]
        parts = reimport(root/record['file'], car, record['items'], **CASE)
        jobs = []
        fields = {}
        assert code == 'VF-26'
        for e in record['items']:
            if e['replace']:
                continue
            assert e['part'] == mod.SHOE and e['group'] == 1
            rec, (v, f, n, _) = tessellate(parts[e['local']], mod.SHOE)
            assert rec['error'] < .003 and rec['fallbackCount'] == 0
            assert abs(rec['exact']/e['volume']-1.) < .000002
            p = v+np.asarray(rec['origin'])
            rec.update(id=e['id'], part=e['part'], group=e['group'], net=e['net'],
                       title=e['title'], extent=[p.min(0).tolist(), p.max(0).tolist()])
            fields.update({str(e['id'])+s: t for s, t in zip('vfn', (v, f, n), strict=True)})
            jobs.append(rec)
        assert len(jobs) == 2
        manifest = dict(code=code, source=record['sha256'], checks=digest(root/'Checks'/(code+'-Flick.json')),
                        script=digest(Path(__file__)), jobs=jobs)
        fields['manifest'] = np.frombuffer(json.dumps(manifest, allow_nan=False).encode(), dtype='u1')
        payload = io.BytesIO()
        np.savez_compressed(payload, **fields)
    sys.stdout.buffer.write(payload.getvalue())


if __name__ == '__main__':
    base = Path(sys.argv[1])
    assert __debug__
    if len(sys.argv) == 3:
        import os
        sys.path.insert(0, str(Path(os.environ['ATELIER_WORK_ROOT'])/'shared/validation'))
        covers(base, sys.argv[2])
    else:
        from forebody_wall_fit import setup
        setup(base)
        out, phase, *cars = sys.argv[2:]
        assert phase in ('study', 'issue')
        for car in cars:
            prepare(base, Path(out), car, phase == 'study')
