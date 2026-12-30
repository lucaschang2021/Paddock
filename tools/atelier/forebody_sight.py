"""Probe the lower front body from the eleven locked Bahrain side cameras.

Run with --glb Track/GLB to read a delivery, or without it to check the
mounted source. The hand-picked strips are fit targets, not an independent
accuracy test. Only annotated pixel centres are queried. Parked wheel pose.
"""
from argparse import ArgumentParser
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

import numpy as np

os.environ.setdefault('ATELIER_SERIES', 'track')
from edition import TRACK
from grid import GRID
from track_projection import side_lens

HERE = Path(__file__).parent
WINDOWS = json.loads((HERE / 'forebody_windows.json').read_bytes())
CAMERAS = (HERE / 'bahrain.json').read_bytes()
if sha256(CAMERAS).hexdigest() != WINDOWS['survey']:
    raise ValueError('The side camera survey changed. Register the observation strips again.')
VIEWS = {item['id']: item for item in json.loads(CAMERAS)['studies']}
OCCUPIED = {'body', 'board', 'bar', 'tie', 'solid'}


@lru_cache(None)
def _targets(team):
    w, h = VIEWS[team]['frame']
    xy, labels = [], []
    for label, spans in WINDOWS['cars'][team].items():
        if label not in OCCUPIED | {'open', 'tyre'}:
            raise ValueError((team, label))
        for y, start, stop in spans:
            if not (0 <= start <= stop < w and 0 <= y < h):
                raise ValueError((team, y, start, stop))
            xy.extend((x, y) for x in range(start, stop + 1))
            labels.extend([label] * (stop - start + 1))
    if len(xy) != len(set(xy)) or not {'open', 'body', 'tyre'} <= set(labels):
        raise ValueError((team, 'repeated or missing probes'))
    return np.asarray(xy, dtype=int), np.asarray(labels)


@lru_cache(1)
def _common():
    from assembly import shared
    return shared()


def _source(c, parts, bounds):
    """Follow glb.panels, applying the short wheelbase offset exactly once."""
    from assembly import offset
    from sculpt import part_mesh
    if not TRACK:
        raise ValueError('Set ATELIER_SERIES=track before importing the modelling modules')
    low, high = bounds
    for p in [*_common(), *parts]:
        dx = offset(c, p.group)
        # Conservative longitudinal control hull. The margin covers local
        # mould seams. Remaining piece types use their real triangulation.
        if p.kind == 'machined' and p.name in ('Skid plank', 'Metal skid sector', 'M6 recessed skid screw'):
            # All three live inside the plank guard verified before tracing.
            continue
        if p.kind in ('skin', 'periodic', 'tyre'):
            x = p.data[0][:, :, 0]
            if x.max() + dx < low - 40 or x.min() + dx > high + 40:
                continue
        elif p.kind == 'rod':
            a, b, r, s, _ = p.data
            if max(a[0], b[0]) + dx + max(r, s) < low or min(a[0], b[0]) + dx - max(r, s) > high:
                continue
        vertices, faces = part_mesh(p)
        xyz = vertices[:, :3]
        xyz[:, 0] += dx
        yield xyz, faces, p.group, p.material in (1, 19), p.name


def _installed(c, path, bounds):
    """The Track GLB has identity group nodes and unstrided SI positions."""
    from track_glb_check import decode
    from assembly import GROUPS
    doc, views = decode(Path(path).read_bytes())
    if doc['asset']['extras'] != dict(atelierSeries='track', code=c.code):
        raise ValueError(('Wrong Track export', c.code))
    if doc['nodes'] != [dict(name=name, mesh=i) for i, name in enumerate(GROUPS)]:
        raise ValueError('Unexpected assembly transforms')

    def read(i):
        acc = doc['accessors'][i]
        dtype = {5126: '<f4', 5125: '<u4', 5123: '<u2'}[acc['componentType']]
        n = {'SCALAR': 1, 'VEC3': 3}[acc['type']]
        return np.frombuffer(views[acc['bufferView']], dtype).reshape(acc['count'], n)

    for group, mesh in enumerate(doc['meshes']):
        for part in mesh['primitives']:
            pos = part['attributes']['POSITION']
            acc = doc['accessors'][pos]
            if acc['max'][0] * 1000 < bounds[0] or acc['min'][0] * 1000 > bounds[1]:
                continue
            mat = doc['materials'][part['material']]
            if mat.get('alphaMode', 'OPAQUE') != 'OPAQUE':
                raise ValueError('An unmasked surface is required')
            name = mat['name']
            yield (read(pos).astype(float) * 1000, read(part['indices']).reshape(-1, 3),
                   group, name.startswith('Livery.'), name)


def _visible(c, xy, source):
    """Orthographic ray/triangle first hits. Larger camera-axis depth wins."""
    uv, origin, back, scale = side_lens(c, VIEWS[c.id])
    dots = xy + .5
    lo, high = dots.min(0), dots.max(0)
    base = (dots - origin) @ uv / scale**2
    # track_plank has a 125 mm half-width and 44 mm fastener tips.
    # Do not score road shadows or rely on hiding the lowest body parts.
    plank = base[:, 1:2] + ([-125., 125.] - base[:, 2:3]) * (back[1] / back[2])
    if np.min(plank) <= 45.:
        raise ValueError((c.code, 'probe falls in plank band'))
    # Both sides, including the far brake shroud and the far vane stack.
    ends = base[:, 0:1] + ([-1100., 1100.] - base[:, 2:3]) * (back[0] / back[2])
    bounds = (ends.min(), ends.max())
    tris, tags, keys = [], [], []
    for xyz, faces, group, paint, name in source(bounds):
        if xyz[:, 0].max() < bounds[0] or xyz[:, 0].min() > bounds[1]:
            continue
        p = xyz @ uv.T + origin
        if (p.max(0) < lo).any() or (p.min(0) > high).any():
            continue
        q = p[faces]
        keep = (q.max(1) >= lo).all(1) & (q.min(1) <= high).all(1)
        if not keep.any():
            continue
        tris.append(np.column_stack((p, xyz @ back))[faces[keep]])
        tags.append(np.full(keep.sum(), len(keys), dtype=int))
        keys.append((group, paint, name))
    tri, ids = np.concatenate(tris), np.concatenate(tags)
    start, stop = tri[:, :, 1].min(1), tri[:, :, 1].max(1)
    labels = np.full(len(dots), 'open', dtype='<U24')
    names = np.full(len(dots), '', dtype=object)
    for y in np.unique(dots[:, 1]):
        indices = np.flatnonzero(dots[:, 1] == y)
        use = (start <= y) & (y <= stop)
        if not use.any():
            continue
        a, b, d = tri[use].transpose(1, 2, 0)
        b, d = b - a, d - a
        dx, dy = dots[indices, 0, None] - a[0], y - a[1]
        det = b[0] * d[1] - b[1] * d[0]
        det = np.where(abs(det) > 1.e-12, det, np.nan)
        u = (dx * d[1] - dy * d[0]) / det
        v = (dy * b[0] - dx * b[1]) / det
        inside = (u >= -1.e-9) & (v >= -1.e-9) & (u + v <= 1.000000001)
        depth = np.where(inside, a[2] + u * b[2] + v * d[2], -np.inf)
        winners = depth.argmax(1)
        hits = ids[use][winners]
        for i, t, hit in zip(indices, depth.max(1), hits):
            if np.isfinite(t):
                group, paint, name = keys[hit]
                labels[i] = _label(group, paint, name, base[i] + back * t)
                names[i] = name
    return labels, names


def _label(group, paint, name, point):
    # GLB merges material batches, so component identity for unlabelled
    # carbon parts comes from the actual intersection, not screen X.
    _, height, lateral = point
    face = 'near' if lateral < 0 else 'far'
    if group in (8, 9):
        return face + ('Tyre' if name.startswith('Slick') else 'Wheel')
    if group == 0 and (paint or name == 'Survival cell and nose'):
        return 'body'
    if group == 7:
        if abs(lateral) > 500:
            return face + ('Board' if paint else 'Rail')
        if 'tie' in name.lower() or name.startswith('Tie '):
            return 'tie'
        return 'bib' if height > 86 else 'splitter'
    return 'chassis' if group == 0 else 'other'


def _spans(points):
    result = []
    for x, y in sorted(points.tolist(), key=lambda p: (p[1], p[0])):
        if result and result[-1][0] == y and x == result[-1][2] + 1:
            result[-1][2] = x
        else:
            result.append([y, x, x])
    return result


def _pixels(spans):
    return {(x, y) for y, start, stop in spans for x in range(start, stop + 1)}


def _difference(c, result):
    previous = WINDOWS['baseline'][c.code.replace(' ', '-')]
    baseline = dict(glb=previous['glb'], intrusionPx=previous['wheelOnSolid'])
    for field, counter, restored, lost in (
        ('misses', 'missPx', 'closedPx', 'newLeaksPx'),
        ('blocked', 'blockedPx', 'reopenedPx', 'newBlocksPx'),
    ):
        before = _pixels(previous[field])
        after = _pixels(result[field])
        baseline[counter] = len(before)
        result[restored] = len(before - after)
        result[lost] = len(after - before)
    result['baseline'] = baseline


def _report(c, source):
    xy, targets = _targets(c.id)
    first, names = _visible(c, xy, source)
    occupied = np.isin(targets, tuple(OCCUPIED))
    wheel = np.isin(first, ['nearTyre', 'farTyre', 'nearWheel', 'farWheel'])
    misses = occupied & (first == 'open')
    blocked = (targets == 'open') & (first != 'open')
    intrusion = occupied & wheel

    def counts(values):
        return dict(Counter(values.tolist()))

    result = dict(code=c.code, solidPx=int(occupied.sum()), missPx=int(misses.sum()),
                  openPx=int((targets == 'open').sum()), blockedPx=int(blocked.sum()),
                  tyrePx=int((targets == 'tyre').sum()), intrusionPx=int(intrusion.sum()),
                  wheelBlockedPx=int((blocked & wheel).sum()),
                  misses=_spans(xy[misses]), blocked=_spans(xy[blocked]),
                  byTarget={}, parts={})
    for key in sorted(set(targets.tolist())):
        selection = targets == key
        result['byTarget'][key] = counts(first[selection])
        result['parts'][key] = counts(names[selection & (first != 'open')])
    _difference(c, result)
    return result


def measure(c, parts):
    """Probe mount(race_parts(c)). Shared wheel pieces are included internally."""
    return _report(c, lambda bounds: _source(c, parts, bounds))


def measure_glb(c, path):
    """Probe a delivered Track/GLB/<code>.glb without loading the source car."""
    return _report(c, lambda bounds: _installed(c, path, bounds))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--glb', type=Path, help='Track/GLB directory')
    parser.add_argument('--car', help='model code or team id')
    parser.add_argument('--verify-baseline', action='store_true',
                        help='confirm both the original GLB digests and the exact old rays')
    parser.add_argument('--json', action='store_true', help='include spans and first-hit counts')
    opts = parser.parse_args()
    cars = [c for c in GRID if opts.car in (None, c.code, c.code.replace(' ', '-'), c.id)]
    if not cars:
        parser.error('unknown team or car code')
    if opts.verify_baseline and not opts.glb:
        parser.error('--verify-baseline needs the retained --glb directory')
    if not opts.json:
        print('Model     Missing/solid   Blocked/open    Wheel on solid    Closed/new leaks    Reopened/new blocks')
    output = []
    for c in cars:
        if opts.glb:
            path = opts.glb / (c.code.replace(' ', '-') + '.glb')
            r = measure_glb(c, path)
            if opts.verify_baseline:
                old = r['baseline']
                if (sha256(path.read_bytes()).hexdigest() != old['glb']
                        or r['intrusionPx'] != old['intrusionPx']
                        or any(r[k] for k in ('closedPx', 'newLeaksPx', 'reopenedPx', 'newBlocksPx'))):
                    raise ValueError((c.code, 'retained geometry or sight lines changed'))
        else:
            from assembly import specific
            r = measure(c, specific(c))
        output.append(r)
        if not opts.json:
            print(f"{c.code:<10}{r['missPx']:4}/{r['solidPx']:<8}"
                  f"{r['blockedPx']:4}/{r['openPx']:<8}{r['intrusionPx']:5}"
                  f"{r['closedPx']:16}/{r['newLeaksPx']:<4}"
                  f"{r['reopenedPx']:16}/{r['newBlocksPx']:<4}")
    if opts.json:
        print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
