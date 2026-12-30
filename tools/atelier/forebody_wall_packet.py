"""Generate only the changed corners for the four painted views.

Keep one small UV-aware patch per vehicle. The welded white assembly is
handed directly to Blender through a single rolling, disposable packet.
"""
from pathlib import Path
import json
import sys
import numpy as np
from forebody_wall_fit import inputs, digest, read, validated, setup


def paint(c, old, new):
    from forebody_front_package import panels
    a, b = panels(c, old), panels(c, new)
    assert a.keys() == b.keys()
    fields = {}
    for name, (xyz, faces) in a.items():
        v, f = b[name]
        assert v.shape == xyz.shape and f.shape == faces.shape
        ids = np.flatnonzero((xyz != v).any(axis=1)).astype('i')
        corners = np.flatnonzero(faces.ravel() != f.ravel()).astype('i')
        if not len(ids):
            assert not len(corners)
            continue
        assert name.split('-')[0] in ('1', '0')
        rule = dict(dims=np.asarray([len(xyz), len(faces)], 'i'), ids=ids,
                    old=xyz[ids, :3], new=v[ids, :3],
                    prior=xyz[ids, 3:6], normal=v[ids, 3:6])
        if len(corners):
            rule.update(corners=corners, oldCorner=faces.ravel()[corners],
                        newCorner=f.ravel()[corners])
        fields.update({name+'_'+k: arr for k, arr in rule.items()})
        print('Matched', c.code, name, len(ids), len(corners), flush=True)
    assert fields
    return fields


def gypsum(c, old, new, indices):
    from white_packet import crc_surface, appearance
    from white_audit import assembly
    result = {}
    for i in indices:
        for term, p in (('before', old[i]), ('now', new[i])):
            _, pos, normal, faces, material, *_ = assembly(c, parts=[p])
            v, f, n, sizes, paint, vol = crc_surface(p, pos, normal, faces, appearance(p, material))
            v[:, 0] -= c.front
            for key, field in zip('PFNSMV', (v[:, [0, 2, 1]]*[.001, -.001, .001], f,
                                            n[:, [0, 2, 1]]*[1., -1., 1.], sizes, paint, vol)):
                result[f'{i}_{term}_{key}'] = np.asarray(field)
    return result


def dense_clay(root, snap, c, old, new, indices):
    """Preserve the original sampling at the blade seals and test the denser white surfaces.

    The paint mesh and controls are locked. Only the tessellation of the
    analytic white display changes. Contact tests have to hold at that
    density too. Never force the old (x4 on MCL40) clay to a coarse cage.
    """
    from dataclasses import replace
    from forebody_checks import static_pairs, travel
    from forebody_wall import WALL
    code = snap['code']
    sample = root/'Checks'/(code+'-Sampling.json')
    before = old.copy()
    table = {}
    if sample.exists():
        stock = read(sample)
        assert stock['source'] == snap['source'][code+'-Front.step']
        table = stock['rows']

    def at(piece, k):
        ctrl, n, m = piece.data
        return replace(piece, data=(ctrl, int(n*k), int(m*k)))

    volumes = {j['local']: j['volume'] for j in snap['step']['items']}
    for i in indices:
        if str(i) in table:
            row = table[str(i)]
            assert old[i].name == row['part'] == WALL
            before[i] = at(old[i], row['scale'])
    target, _ = static_pairs(c, new, indices)
    assert len(target) == snap['contacts']['seated']
    for factor in (4, 3, 2, 1):
        chosen = new.copy()
        for i in indices:
            if new[i].name == WALL:
                chosen[i] = at(new[i], factor)
        try:
            fields = gypsum(c, before, chosen, indices)
            rows = {}
            for i in indices:
                v = float(fields[str(i)+'_now_V'])
                rows[str(i)] = dict(vertices=len(fields[str(i)+'_now_P']),
                                    before=len(fields[str(i)+'_before_P']),
                                    scale=factor if new[i].name == WALL else 1,
                                    volumeError=abs(v/volumes[i]-1))
        except (ValueError, AssertionError, ArithmeticError) as e:
            if factor == 1:
                raise
            print('Density', code, factor, str(e)[:150], flush=True)
            continue
        pairs, _ = static_pairs(c, chosen, indices)
        if pairs != target or travel(c, chosen) != snap['travel']:
            print('Seating limit', code, factor, flush=True)
            continue
        print('White sampling', code, factor, rows, flush=True)
        return fields, rows
    raise ValueError('Unresolved intersections in white model '+code)


def archive(path, fields, temporary):
    assert path.resolve() == path and not path.is_symlink()
    if path.is_file():
        with np.load(path, allow_pickle=False) as z:
            if set(z.files) == set(fields) and all(np.array_equal(z[k], x) for k, x in fields.items()):
                return
        if not temporary:
            raise ValueError('Preserve existing wall patch '+str(path))
    hold = path.with_suffix('.pending')
    assert not hold.exists() and not hold.is_symlink()
    try:
        with hold.open('xb') as fp:
            np.savez_compressed(fp, **fields)
        with np.load(hold, allow_pickle=False) as z:
            assert all(np.array_equal(z[k], x) for k, x in fields.items())
        hold.replace(path)
    finally:
        if hold.is_file() and not hold.is_symlink():
            hold.unlink()


def prepare(root, work, code, stage):
    from forebody_front_package import fingerprint
    from forebody_wall import recipe
    assert stage in ('study', 'issue') and work.name == 'latest' and __debug__
    c, old, new, indices = inputs(root, code)
    trial = stage == 'study'
    log = work/'checks'/(code+'-WallStudy.json') if trial else root/'Checks'/(code+'-Wall.json')
    snap = read(log) if trial else validated(root, code)
    assert recipe(code) == snap['plan']
    jobs = snap['step']['items']
    assert sorted(q['local'] for q in jobs) == indices
    for job in jobs:
        i = job['local']
        assert (job['baseline'], job['net']) == (fingerprint(old[i].data[0]), fingerprint(new[i].data[0]))
    dst = work/'profile' if trial else root
    file = dst/(code+'-WallPatch.npz')
    archive(file, paint(c, old, new), trial)
    white = work/'profile'/(code+'-WallClay.npz')
    fields, rows = dense_clay(root, snap, c, old, new, indices)
    archive(white, fields, True)
    meta = dict(code=code, test=trial, source=snap['step']['sha256'], checks=digest(log),
                patch=digest(file), white=digest(white), sampling=rows, reader=digest(Path(__file__)))
    path = work/'checks'/(code+'-WallPacket.json')
    assert not path.is_symlink() and path.resolve() == path
    path.write_text(json.dumps(meta, indent=2)+'\n', encoding='utf8')
    print('Packet', code, stage, file.stat().st_size, white.stat().st_size, flush=True)


if __name__ == '__main__':
    root, stage, mode, *keys = sys.argv[1:]
    setup(Path(root))
    for key in keys:
        prepare(Path(root), Path(stage), key, mode)
