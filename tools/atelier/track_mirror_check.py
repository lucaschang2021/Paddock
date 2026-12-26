"""Compare the installed mirror assemblies to their design and frozen neighbours.

TRACK only. Measurements are display-model checks. The driver eye line and
XC are estimated, not a visibility assessment for a real racing car. The
restricted supplier RV surface is not used or certified here.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import math

from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
import numpy as np
from PIL import Image
from OCP.gp import gp_Pnt, gp_Vec

from compact_faces import display_faces
from assembly import specific as complete
from edition import ASSETS, TRACK
from grid import GRID
from mobile_geometry import common_part
from ray_tree import read_block
from sculpt import part_mesh
from step import skin_surface
from track_mirrors import ELEMENTS, FLOOR, SWEEP, XC, datums, lamp_points

PRIOR = Path(__file__).with_name('mirror_targets.json')
GLASS = 'Mirror glass'
HOUSING = 'Mirror shell'
BEAD = 'Mirror signal lens'
GASKET = 'Mirror back seal'
WELL = 'Mirror signal well'


def measured_surface(part):
    """Read the exact STEP builder's periodic B-spline.

    Its exposed area is a ruled surface with one direction parallel to
    CAD Z. Test that property at 13 heights. The other principal curvature
    follows the horizontal curve. A vertical corner cut is not optical sag.
    """
    s = skin_surface(part.data[0], 0.)
    assert s.IsUPeriodic() and s.UDegree() == s.VDegree() == 3
    _, n, a, b = s.Bounds()
    assert n == 14.
    vs = np.linspace(a, b, 201)
    def values(u):
        return np.array([s.Value(u, v).Coord() for v in vs])
    high, low = values(0.), values(n-3.)
    for u in np.linspace(n-3., n, 13):
        assert np.max(abs(values(u)[:, :2] - high[:, :2])) < 1e-7
    curve = s.UIso(n-1.5)
    p, first, second = gp_Pnt(), gp_Vec(), gp_Vec()
    direction = math.copysign(1., high[0, 1])
    angles, radii = [], []
    for v in np.linspace(a, b, 2701):
        curve.D2(v, p, first, second)
        dx, dy, dz = first.Coord()
        ddx, ddy, _ = second.Coord()
        assert abs(dz) < 1e-8 and dy*direction > 0.
        bend = direction*(dx*ddy - dy*ddx)
        assert bend > 0., 'Non-convex glass'
        radii.append(math.hypot(dx, dy)**3/bend)
        angles.append(math.degrees(math.atan(dx/abs(dy))))
    width = np.ptp(high[:, 1])
    height = np.max(high[:, 2]-low[:, 2])
    span = angles[0]-angles[-1]
    # A 10 mm corner is a limit, not a required corner shape. Check
    # measured edge intrusion against that bounding rounded rectangle.
    side = abs(high[:, 1]-high[0, 1])
    gap = np.minimum(side, width-side)
    ceiling = 10.-np.sqrt(np.maximum(0.,100.-np.maximum(0.,10.-gap)**2))
    loss = np.max(high[:, 2])-high[:, 2]
    # Test both limiting envelopes, not just the outermost centreline
    # height. Keep the (+2/-0) projection allowance in the report.
    minimum = np.minimum(high[:, 2]-low[:, 2]+2.*ceiling, 52.)
    assert min(minimum) >= 50. and np.max(loss) < 10.
    assert 200. <= width <= 202. and 50. <= height <= 52.
    assert 24. <= angles[0] <= 28. and span > 8. and min(radii) >= 400.
    data = dict(widthMM=round(width, 4), heightMM=round(height, 4),
                cornerInsetMM=round(float(np.max(loss)), 3),
                inboardDeg=round(angles[0], 3), outboardDeg=round(angles[-1], 3),
                spreadDeg=round(span, 3), minRadiusMM=round(min(radii), 3),
                curvatureSamples=len(radii), minClearHeightMM=round(min(minimum), 4),
                nominalTaperMM=round(np.max(loss-ceiling), 5))
    surface = high[:, None, :]+(low-high)[:, None, :]*np.linspace(0., 1., 51)[None, :, None]
    # STEP (X,Y,Z) -> draw and ray coordinates (X,Z,-Y).
    return data, surface.reshape(-1, 3)[:, [0, 2, 1]]*[1., 1., -1.]


def model(rows):
    vertices, faces, tags, base = [], [], [], 0
    for j, (_, (v, f)) in enumerate(rows):
        vertices.append(v[:, :3])
        faces.append(f+base)
        base += len(v)
        tags.extend([j]*len(f))
    tree = EmbreeScene()
    mesh = TriangleMesh(tree, np.vstack(vertices).astype('f'), np.vstack(faces).astype('i'))
    return tree, mesh, np.array(tags)


def contact_test(rows):
    """Require a connected graph by tracing each cut edge both ways."""
    index = []
    for p, (v, f) in rows:
        start = v[f[:, [0, 1, 2]], :3].reshape(-1, 3).astype('f')
        stop = v[f[:, [1, 2, 0]], :3].reshape(-1, 3).astype('f')
        tree, mesh, _ = model([(p, (v, f))])
        index.append((v[:, :3].min(0), v[:, :3].max(0), start, stop-start, tree, mesh))

    def crosses(a, b):
        origin, delta = a[2:4]
        hits = b[4].run(origin, delta, output=1)
        return bool(np.any((hits['primID'] >= 0) & (hits['tfar'] < 1.)))

    result = set()
    for i, a in enumerate(index):
        for j, b in enumerate(index[:i]):
            if np.all(b[1] >= a[0]) and np.all(a[1] >= b[0]):
                if crosses(a, b) or crosses(b, a):
                    result.add((i, j))
    attached = {i for i, r in enumerate(rows) if r[0].name == HOUSING}
    for _ in rows:
        before = len(attached)
        for i, j in result:
            if attached & {i, j}:
                attached.update((i, j))
        if len(attached) == before:
            break
    assert len(attached) == len(rows), [p.name for k, (p, _) in enumerate(rows) if k not in attached]
    contacts = Counter(tuple(sorted((rows[i][0].name, rows[j][0].name))) for i, j in result)
    for name, other, count in ((BEAD, WELL, 15), (WELL, HOUSING, 1), (GASKET, GLASS, 1),
                               (GASKET, HOUSING, 1), ('Mirror trim screw', HOUSING, 2),
                               ('Mirror rail', HOUSING, 1), ('Mirror stalk', HOUSING, 1)):
        assert contacts[tuple(sorted((name, other)))] == count, (name, other, contacts)
    # The optical face and exposed lamp caps must not pass into the case.
    for name in (GLASS, BEAD):
        assert contacts[tuple(sorted((name, HOUSING)))] == 0, name
    return len(result)


def unobstructed(scene, loc, direction):
    vec = np.broadcast_to(direction, loc.shape).astype('f')
    hits = scene.run(loc.astype('f'), vec)
    assert np.max(hits) < 0, (int((hits >= 0).sum()), loc[hits >= 0][0].tolist())
    return len(hits)


def margins(v):
    x, z, y = v[:, :3].T
    y = abs(y)
    q = x-XC+830.-SWEEP*(y-470.)
    # Appendix C2, 14.1-2. Two X margins follow its sloped polygon.
    return np.array([q.min(), 100.-q.max(), y.min()-470., 680.-y.max(),
                     z.min()-FLOOR-640., FLOOR+720.-z.max()])


def rays(rows, c, side, loc, whole):
    occluders = [r for r in rows if r[0].name != GLASS]
    scene, mesh, _ = model(occluders)
    rear = unobstructed(scene, loc, [1., 0., 0.])
    driver = unobstructed(scene, loc, np.array([0., 763., 0.])-loc)
    # Front face, away from the intended seams at the two returns.
    shade = [r for r in rows if r[0].name not in ELEMENTS]
    front, support, _ = model(shade)
    case, = [v for p, (v, _) in rows if p.name == HOUSING]
    sample, = [p for p, _ in rows if p.name == HOUSING]
    ref = part_mesh(sample)[0]
    rim = (ref[:, 3] < -.335) & (abs(abs(case[:, 2])-575.) < 103.9)
    clear = unobstructed(front, case[rim, :3], [-1., 0., 0.])
    # Seven near-perimeter rays per lamp cell, and a second sight line
    # from the outer side. Test against the installed car without tyres.
    _, normal, _, _ = lamp_points(c, side)
    edge = np.array([v[7:14, :3] for p, (v, _) in rows if p.name == BEAD])
    assert edge.shape == (15, 7, 3)
    centre = edge.mean(axis=1, keepdims=True)
    out = (centre+normal*.12).reshape(-1, 3)
    lip = (.97*edge+.03*centre+normal*.12).reshape(-1, 3)
    direct = sum(unobstructed(whole, q, [-1., 0., 0.]) for q in (out, lip))
    lateral = unobstructed(whole, out, [0., 0., float(side)])
    envelope = np.min([margins(v) for p, (v, _) in rows if p.name in ELEMENTS], axis=0)
    assert envelope.min() > 0., envelope
    return dict(edges=contact_test(rows), solids=len(rows), rear=rear, driver=driver,
                clearLeadingFace=clear, lampFront=direct, lampSide=lateral,
                marginsMM=envelope.round(4).tolist())


def parts(car, compact, target):
    """Read back the actual 1/8 mm coordinates. Exclude only wheel groups."""
    coordinates, triangles = compact
    start = 0
    hashes = [sha256(), sha256()]
    groups = []
    worst = (0., "")
    fixed = []
    pieces = complete(car)
    for part in pieces:
        v, f = part_mesh(part)
        optical = part.name.startswith('Mirror ')
        digest = hashes[int(optical)]
        digest.update(f'{part.group}|{part.name}|{part.material}'.encode())
        for a in (v, f):
            digest.update(a.tobytes())
        if part.group < 8:
            fixed.append((part, (v, f)))
        if common_part(part):
            assert not optical
            continue
        end = start+len(v)
        if optical:
            pos = coordinates[start:end, :3].astype(float)/8.
            # Replay sculpt.combine (float32) and the exact display repair.
            # A rounded rim may move one lattice step to prevent a fold.
            src = v.astype('f')
            ref = np.rint(np.column_stack((src[:, :3]*8, src[:, 3:6]*32767,
                                           src[:, 6], np.zeros(len(src))))).astype('<i2')
            expected = display_faces(ref, f.astype('uint32'), src)
            assert np.array_equal(ref[:, :7], coordinates[start:end, :7]), part.name
            worst = max(worst, (float(abs(src[:, :3]-pos).max()), part.name))
            ids = triangles[(triangles[:, 0] >= start) & (triangles[:, 0] < end)].astype(int)-start
            assert ids.min() >= 0 and ids.max() < len(pos)
            assert np.array_equal(ids, expected), part.name
            for xyz, tri, normals in ((v[:, :3], f, v[:, 3:6]),
                                      (pos, ids, coordinates[start:end, 3:6].astype(float))):
                a, b, c = xyz[tri].transpose(1, 0, 2)
                d = np.cross(b-a, c-a)
                assert np.all((d*normals[tri].mean(axis=1)).sum(axis=1) > 0.), part.name
            groups.append((part, (v, f), (pos, ids)))
        start = end
    assert start == len(coordinates)
    # Compare mirrors against the earlier frozen assembly, and verify the
    # later endplate pass separately without changing its fingerprint.
    from track_rear_check import verify_rear
    from track_nose_check import replay_nose
    pieces, nose = replay_nose(car,pieces)
    assert nose['current']==hashes[0].hexdigest()
    stern = installed = nose['prior']
    if car.id=='mercedes':
        from track_camera_plan import replay_case
        pieces, record = replay_case(pieces)
        assert record['current']==installed
        stern = record['prior']
    pieces, front = verify_rear(car, pieces, stern)
    neighbour = front
    if car.id in ('mercedes','ferrari','williams','audi'):
        from track_endplate_check import verify_delta
        neighbour = verify_delta(car, pieces, neighbour)
    assert neighbour == target['nonMirror'], car.id
    assert hashes[1].hexdigest() != target['previousAssembly']
    return groups, fixed, [stern,hashes[1].hexdigest(),neighbour,front,installed,nose['current']], worst


def plate(c, target):
    path = ASSETS/(c.code.replace(' ', '-')+'.png')
    with Image.open(path) as art:
        assert art.mode == 'RGBA'
        rect = (784, 2944, 1536, 3056)
        tile = sha256(art.crop(rect).tobytes()).hexdigest()
        from track_rear_check import replay_ink
        rear, lip, rolled = replay_ink(c, art, path)
        art.paste((0, 0, 0, 0), rect)
        assert target['outsidePanel'] == sha256(art.tobytes()).hexdigest()
        assert target['previousPrint'] != tile
    result = dict(panel=tile, rear=rear, outside=target['outsidePanel'], print=sha256(path.read_bytes()).hexdigest())
    if lip is not None:
        result['lip'] = lip
    if rolled is not None:
        result['rolled'] = rolled
    return result


def without_tyres(block):
    v, f = block
    group = v[:, 6]//32
    keep = group[f[:, 0]] < 8
    return None, (v[:, :3].astype(float)/8., f[keep])


def alignment(code, i, subset, data, target):
    from track_projection import project
    refs = [data[name]['cars'][i] for name in ('Side', 'Angles', 'WheelPose')]
    side, angles, lens = refs
    assert all(d['code'].replace(' ', '-') == code for d in refs)
    group = [p for p in angles['points'] if p['name'] == 'mirrors']
    points = np.array([p['observed'] for p in group])
    fixed = np.array([p['matched'] for p in group])
    s = data['sideObservation'][side['id']]
    errors = [np.linalg.norm(np.subtract(s, side['matched'][8]))]
    parts = [r[2][0] for r in subset if r[0].name == HOUSING]
    assert len(parts) == len(group) == 2
    for pose in ('reference', 'wheelFit'):
        uv = [project(lens['oblique'][pose]['lens'], v) for v in parts]
        centres = np.array([(q.min(0)+q.max(0))*.5 for q in uv])
        if pose == 'reference':
            assert np.max(abs(fixed-centres)) < .0011
        errors.append(np.linalg.norm(centres-points, axis=1).mean())
    first = np.asarray(target['firstFitErrors'])
    after = np.round(errors, 4)
    # Held camera remains published. Report the wheel-only fit separately.
    if any(target['offsetXZ']):
        assert np.all(after < first), (code, after, first)
    else:
        assert np.allclose(after, first, atol=.001), (code, after, first)
    return dict(original=target['originalErrors'], first=first.tolist(),
                current=after.tolist(), offsetXZ=target['offsetXZ'])


def examine(car, i, raw, target, shared, views):
    compact = read_block(raw, i+1)
    sub, fixed, hashes, worst = parts(car, compact, target)
    g = [r for r in sub if r[0].name == GLASS]
    assert len(g) == 2
    a, b = (measured_surface(p[0]) for p in g)
    assert a[0] == b[0]
    assert np.max(abs(a[1]-b[1]*[1., 1., -1.])) < 1e-6
    data = dict(maxMovementMM=round(worst[0], 6), mostMoved=worst[1],
                optics=a[0], previousMM=target['previousGlass'], neighbour=hashes[2],
                installedNeighbour=hashes[0], frontNeighbour=hashes[3],
                completeNeighbour=hashes[4], currentNeighbour=hashes[5],
                assembly=hashes[1], ink=plate(car, target))
    data['alignment'] = alignment(car.code.replace(' ', '-'), i, sub, views, target)
    assert Counter(r[0].name for r in sub if r[0].name in ELEMENTS) == Counter({
        HOUSING: 2, GLASS: 2, BEAD: 30, WELL: 2, GASKET: 2, 'Mirror trim screw': 4})
    assert not any(r[0].name == 'Mirror tip vane' for r in sub)
    for layer, name in enumerate(('source', 'installed'), 1):
        if layer == 1:
            label = {p.name for p, _ in fixed}
            assert 'Headrest cheek' in label
            carmodel = fixed
        else:
            carmodel = [without_tyres(shared), without_tyres(compact)]
        scene, mesh, _ = model(carmodel)
        record = data[name] = []
        for side, group, surface in ((-1, 3, a[1]), (1, 4, b[1])):
            rows = [(r[0], r[layer]) for r in sub if r[0].group == group]
            record.append(rays(rows, car, side, surface, scene))
        assert record[0]['solids'] == record[1]['solids']
        del scene, mesh
    return data


def main(folder):
    assert TRACK, 'Set ATELIER_SERIES=track'
    raw = (ASSETS/'Atelier.mesh').read_bytes()
    prior = json.loads(PRIOR.read_bytes())
    shared = read_block(raw, 0)
    report = dict(mesh=sha256(raw).hexdigest(), prior=sha256(PRIOR.read_bytes()).hexdigest(),
                  installation=dict(cockpitMM=XC, plankMM=FLOOR, estimatedEye=[0., 763., 0.]),
                  cars={})
    views = {}
    report['inputs'] = {}
    for name in ('Side', 'Angles', 'WheelPose'):
        src = (folder/(name+'.json')).read_bytes()
        report['inputs'][name] = sha256(src).hexdigest()
        views[name] = json.loads(src)
        assert views[name]['mesh'] == report['mesh']
    side_items = json.loads(PRIOR.with_name('bahrain.json').read_bytes())['studies']
    views['sideObservation'] = {k['id']: k['points'][8] for k in side_items}
    report['metrics'] = ['Side outline px', 'Fixed oblique centre px', 'Wheel-only oblique centre px']
    for i, car in enumerate(GRID):
        code = car.code.replace(' ', '-')
        row = examine(car, i, raw, prior[code], shared, views)
        report['cars'][code] = row
        print(code, row['installed'][0]['solids'], 'parts per side',
              row['installed'][0]['marginsMM'], flush=True)
    (folder/'Mirrors.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('checks', type=Path)
    main(parser.parse_args().checks)
