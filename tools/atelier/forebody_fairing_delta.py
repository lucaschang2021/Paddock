"""Check the actual packed draws immediately before installing an updated skin.

The previous and proposed files are read in place. The two service kits
can relocate vertices, so expand each against its own parent first.
One welded fairing range per draw is allowed to differ. Baked occlusion
can respond to the change on any part and is accounted for separately.
"""
from pathlib import Path
from hashlib import sha256
import argparse
import json
import numpy as np

from grid import GRID
from ray_tree import read_block
from track_fit import extract


def fingerprint(data):
    return sha256(data).hexdigest()


def compare(before, after, span=None):
    old, back = before
    new, front = after
    assert old.shape[1] == new.shape[1] == 8
    if span is None:
        assert np.array_equal(new[:, :7], old[:, :7]) and np.array_equal(front, back)
        return dict(vertices=len(new), triangles=len(front),
                    aoUpdates=int(np.count_nonzero(old[:, 7] != new[:, 7])))
    lo, hi = span['vertices']
    first, last = span['triangles']
    offset, delta = len(new)-len(old), len(front)-len(back)
    cut, stop = hi-offset, last-delta
    assert 0 < first < stop < len(back) and 0 < first < last < len(front)
    assert 0 < lo < cut < len(old) and 0 < lo < hi < len(new)
    assert np.array_equal(old[:lo, :7], new[:lo, :7])
    assert np.array_equal(old[cut:, :7], new[hi:, :7])
    assert not np.array_equal(old[lo:cut, :7], new[lo:hi, :7])
    assert np.array_equal(np.unique(old[lo:cut, 6]), np.unique(new[lo:hi, 6]))
    for mesh, end, rear in ((back, cut, stop), (front, hi, last)):
        assert mesh[:first].max() < lo and mesh[rear:].min() >= end
        assert mesh[first:rear].min() >= lo and mesh[first:rear].max() < end
    assert np.array_equal(back[:first], front[:first])
    assert np.array_equal(back[stop:].astype('i8')+offset, front[last:])
    changed = np.count_nonzero(old[:lo, 7] != new[:lo, 7])+np.count_nonzero(old[cut:, 7] != new[hi:, 7])
    return dict(vertices=len(new)-(hi-lo), triangles=len(front)-(last-first),
                before=[cut-lo, stop-first], after=[hi-lo, last-first], aoUpdates=int(changed))


def survey(previous, proposed, drive, kits=True):
    a, b = previous/'Atelier.mesh', proposed/'Atelier.mesh'
    assert not a.samefile(b)
    x, y = a.read_bytes(), b.read_bytes()
    assert drive['surface'] and drive['mesh'] == fingerprint(y) != fingerprint(x)
    assert len(y) < 100*1024**2
    parts = {'common': compare(read_block(x, 0), read_block(y, 0))}
    for slot, car in enumerate(GRID):
        code = car.code.replace(' ', '-')
        span = drive['cars'][code]['fairingSpan']
        parts[code] = compare(read_block(x, slot+1), read_block(y, slot+1), span)
        if not kits or slot not in (4, 9):
            continue
        filename = 'AMR26.fit' if slot == 4 else 'Atelier.fit'
        prior, candidate = [(directory/filename).read_bytes() for directory in (previous, proposed)]
        assert fingerprint(candidate) == drive['kits'][code]['archive']
        before = extract(prior, 'mesh', x, slot)
        after = extract(candidate, 'mesh', y, slot)
        for variant, base in ((before, x), (after, y)):
            assert all(np.array_equal(s, t) for s,t in
                       zip(read_block(variant, 0), read_block(base, 0), strict=True))
        parts[code+'-kit'] = compare(read_block(before, 1), read_block(after, 1),
                                     drive['kits'][code]['fairingSpan'])
    assert len(parts) == (14 if kits else 12)
    return dict(previous=fingerprint(x), current=fingerprint(y), size=len(y),
                unchangedVertices=sum(s['vertices'] for s in parts.values()),
                unchangedTriangles=sum(s['triangles'] for s in parts.values()),
                examiner=fingerprint(Path(__file__).read_bytes()), draws=parts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('drive', type=Path)
    args = parser.parse_args()
    assert __debug__
    print(json.dumps(survey(args.before, args.after, json.loads(args.drive.read_bytes())), indent=1))
