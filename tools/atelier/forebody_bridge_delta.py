"""Isolate the five MCL40 part changes inside the installed binary.

The two support seats can pick different closing triangles. Neither the
livery indices, the other ten cars nor the two expanded service kits can
change. Ambient occlusion may respond to the relocated supports.
"""
from pathlib import Path
import numpy as np

from grid import GRID
from ray_tree import read_block
from track_fit import extract
from forebody_fairing_delta import compare, fingerprint
from forebody_mcl_bridge import CODE, BUNDLE


def compare_bridge(before, after, spans):
    (a, f), (b, g) = before, after
    assert a.shape == b.shape and f.shape == g.shape
    assert [v['local'] for v in spans] == list(sorted(BUNDLE))
    assert np.array_equal(a[:, 6], b[:, 6])
    fixed = np.ones(len(a), bool)
    intact = np.ones(len(f), bool)
    changes = []
    for item in spans:
        lo, hi = item['vertices']
        p, q = item['triangles']
        assert fixed[lo:hi].all() and intact[p:q].all()
        fixed[lo:hi] = False
        intact[p:q] = False
        for faces in (f, g):
            assert lo <= faces[p:q].min() and faces[p:q].max() < hi
            assert faces[:p].max() < lo and faces[q:].min() >= hi
        moved = int(np.sum((a[lo:hi, :3] != b[lo:hi, :3]).any(1)))
        assert moved > 0
        recut = int(np.sum((f[p:q] != g[p:q]).any(1)))
        assert recut <= 6 and (item['local'] != 864 or not recut)
        changes.append(dict(item, moved=moved, recut=recut))
    assert np.array_equal(a[fixed, :7], b[fixed, :7])
    assert np.array_equal(f[intact], g[intact])
    return dict(vertices=int(fixed.sum()), triangles=int(intact.sum()),
                aoUpdates=int(np.sum(a[fixed, 7] != b[fixed, 7])), changed=changes)


def survey(previous, proposed, drive, baseline, kits=True):
    a, b = previous/'Atelier.mesh', proposed/'Atelier.mesh'
    assert not a.samefile(b)
    x, y = a.read_bytes(), b.read_bytes()
    assert drive['surface'] and drive['mesh'] == fingerprint(y) != fingerprint(x) == baseline['mesh']
    assert len(x) == len(y) < 100*1024**2
    parts = {'common': compare(read_block(x, 0), read_block(y, 0))}
    for slot, car in enumerate(GRID):
        code = car.code.replace(' ', '-')
        draws = [read_block(v, slot+1) for v in (x, y)]
        if code == CODE:
            parts[code] = compare_bridge(*draws, drive['cars'][code]['bridgeSpans'])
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
