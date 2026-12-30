"""Verify that only the 27 targeted A526 parts changed in the assembled draws.

Compare each untouched interval in its original local index space. Include
all ten other constructors, the common block and both expanded change kits.
Light occlusion is allowed to change independently of position and material.
"""
from pathlib import Path
import numpy as np

from grid import GRID
from ray_tree import read_block
from track_fit import extract
from forebody_fairing_delta import compare, fingerprint
from forebody_datum import CODE, SENSOR, SEAT, LATCH, ADJUST

ORDER = tuple(sorted((0, *SENSOR, *SEAT, *LATCH, *ADJUST, 9, 10, 1143, 1144, 1147)))


def verify_layer(root, items, hashes, *, amendments=None):
    from forebody_photograph import setup
    setup(root)
    from forebody_datum_fit import read, verify, digest, signature
    note = root/'Checks'/'A526-Datum.json'
    entry = read(note)
    verify(entry, root)
    hashes['Datum'] = digest(note)
    revised = {}
    for r in entry['items']:
        i = r['local']
        if amendments and i in amendments:
            # Preserve the wall-to-datum chain as well as the terminal skin.
            q = amendments[i]
            assert q['parent'] == r['net'] and q['id'] == r['id']
            assert (q['material'],q['part'],q['group']) == (r['material'],r['part'],r['group'])
            r = dict(q, parent=r['parent'], predecessorNet=r['net'])
        p = items[i]
        assert (r['part'], r['material'], r['group']) == (p.name, p.material, p.group)
        assert r['id'] == 683+i and i in ORDER
        if i in (9, *SEAT, 1143, 1144):
            assert p.kind == 'installed'
        else:
            assert p.kind in ('skin', 'rod') and signature(p) == r['net']
        revised[i] = r
    assert tuple(sorted(revised)) == ORDER
    return revised


def signed_volumes(revised, shape):
    """Retain screw-heads as separate shells. Compare pooled hardware as a unit."""
    out = {}
    for i, record in revised.items():
        if i == 17:
            continue
        # Small turned heads lose a fraction of a millimetre to the
        # display grid. Report these separately from the sculpted body.
        ratios = [shape(i, n).volume()/record['volume']-1. for n in (0, 1)]
        assert min(ratios) > -1. and np.isfinite(ratios).all()
        if i in (0, 9, 10, 18, 25, 35, 36, 1143, 1144, 1147):
            assert max(map(abs, ratios)) < .025, (i, ratios)
        out[str(i)] = [round(r, 7) for r in ratios]
    return out


def compare_pieces(before, after, old, new):
    assert [r['local'] for r in old] == [r['local'] for r in new] == list(ORDER)
    vt = tr = ao = 0
    tail = [[0, 0], [0, 0]]
    changed = []
    for j in range(len(old)+1):
        keep, bulk = [], []
        for which, ((verts, faces), rows) in enumerate(zip((before, after), (old, new), strict=True)):
            a, t = tail[which]
            if j == len(old):
                b, u = len(verts), len(faces)
            else:
                b, end = rows[j]['vertices']
                u, stop = rows[j]['triangles']
                assert 0 <= a <= b < end <= len(verts)
                assert 0 <= t <= u < stop <= len(faces)
                tail[which] = [end, stop]
                tris = faces[u:stop].astype('i8')-b
                assert tris.min() >= 0 and tris.max() < end-b
                bulk.append((verts[b:end, :7], tris))
            tris = faces[t:u].astype('i8')-a
            if u > t:
                assert tris.min() >= 0 and tris.max() < b-a
            keep.append((verts[a:b], tris))
        match = compare(*keep)
        vt += match['vertices']
        tr += match['triangles']
        ao += match['aoUpdates']
        if j == len(old):
            break
        assert old[j]['name'] == new[j]['name']
        (a, f), (b, g) = bulk
        assert np.array_equal(np.unique(a[:, 6]), np.unique(b[:, 6]))
        assert not np.array_equal(a[:, :3], b[:, :3])
        changed.append(dict(local=ORDER[j], name=old[j]['name'], before=[len(a), len(f)],
                            after=[len(b), len(g)]))
    for key, (verts, faces) in zip(('before', 'after'), (before, after), strict=True):
        assert vt+sum(p[key][0] for p in changed) == len(verts)
        assert tr+sum(p[key][1] for p in changed) == len(faces)
    return dict(vertices=vt, triangles=tr, aoUpdates=ao, changed=changed)


def survey(previous, proposed, drive, baseline, kits=True):
    a, b = previous/'Atelier.mesh', proposed/'Atelier.mesh'
    assert not a.samefile(b)
    x, y = a.read_bytes(), b.read_bytes()
    assert drive['surface'] and drive['mesh'] == fingerprint(y) != fingerprint(x) == baseline['mesh']
    assert len(y) < 100*1024**2
    parts = {'common': compare(read_block(x, 0), read_block(y, 0))}
    for slot, car in enumerate(GRID):
        code = car.code.replace(' ', '-')
        draws = [read_block(v, slot+1) for v in (x, y)]
        if code == CODE:
            parts[code] = compare_pieces(*draws, baseline['spans'], drive['cars'][code]['datumSpans'])
        else:
            parts[code] = compare(*draws)
        if not kits or slot not in (4, 9):
            continue
        filename = 'AMR26.fit' if slot == 4 else 'Atelier.fit'
        prior, candidate = [(directory/filename).read_bytes() for directory in (previous, proposed)]
        assert fingerprint(candidate) == drive['kits'][code]['archive']
        before = extract(prior, 'mesh', x, slot)
        after = extract(candidate, 'mesh', y, slot)
        for variant, base in ((before, x), (after, y)):
            assert all(np.array_equal(s, t) for s, t in
                       zip(read_block(variant, 0), read_block(base, 0), strict=True))
        parts[code+'-kit'] = compare(read_block(before, 1), read_block(after, 1))
    assert len(parts) == (14 if kits else 12)
    return dict(previous=fingerprint(x), current=fingerprint(y), size=len(y),
                unchangedVertices=sum(s['vertices'] for s in parts.values()),
                unchangedTriangles=sum(s['triangles'] for s in parts.values()),
                examiner=fingerprint(Path(__file__).read_bytes()), draws=parts)
