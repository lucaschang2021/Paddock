"""Read back the outboard wall on all eleven 2026 circuit assemblies.

The ten W17 rows are estimates from the supplied 1200-wide front plate.
Keep both the old lateral extent and the independent multi-height test.
No reference photograph is required or stored here.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json

import numpy as np
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene

from assembly import specific
from compact_faces import display_faces
from contacts import contacts
from edition import ASSETS, TRACK
from front_registration import frontal, FRONT
from grid import GRID
from mobile_geometry import common_part
from ray_tree import read_block
from sculpt import part_mesh
from track_projection import side_lens
from track_w17_wall import COUNTS

TARGET = Path(__file__).with_name('endplate_targets.json')
WALL = 'Front endplate'
FOILS = ('Main plane', 'First flap', 'Trim flap')
MOUNTS = (*FOILS, 'Outboard tunnel', *COUNTS)
BOLTS = 'Endplate bolt'


def original(car):
    from track_body import race_parts
    from track_wheels import mount
    assert car.id in ('mercedes','ferrari','williams','audi')
    return mount(race_parts(car, before_endplate=True, prior_plan=True))


def digest(h, part, v, f):
    h.update(f'{part.group}|{part.name}|{part.material}'.encode())
    h.update(v.tobytes())
    h.update(f.tobytes())


def verify_delta(car, parts, installed):
    """Retain the exact non-mirror digest from the preceding mirror audit.

    Compare corresponding parts, not just the part count. New and old
    non-mirror vertices and indices also have independent frozen digests.
    """
    target = json.loads(TARGET.read_bytes())
    registration = target if car.id == 'mercedes' else target['crest'][car.code]
    assert installed == registration['installed']
    previous = sha256()
    altered = Counter()
    for a, b in zip(original(car), parts, strict=True):
        assert (a.group, a.name, a.material) == (b.group, b.name, b.material)
        v, f = part_mesh(a)
        if not a.name.startswith('Mirror '):
            digest(previous, a, v, f)
        x, y = part_mesh(b)
        if not np.array_equal(v, x) or not np.array_equal(f, y):
            assert a.group == 1 and a.name in COUNTS
            altered[a.name] += 1
    assert altered == registration['changed']
    if car.id == 'mercedes':
        assert altered == COUNTS
    assert previous.hexdigest() == registration['prior']
    return previous.hexdigest()


def layer(car, packed, group=1, mounts=MOUNTS):
    """Pair the full-precision tessellation with actual packed display parts."""
    vertices, faces = packed
    result = [{}, {}]
    start = 0
    for p in specific(car):
        if common_part(p):
            continue
        v, f = part_mesh(p)
        end = start+len(v)
        if p.group == group and p.name in mounts:
            src = v.astype('f')
            short = np.rint(np.column_stack((src[:, :3]*8, src[:, 3:6]*32767, src[:, 6],
                                              np.zeros(len(src))))).astype('<i2')
            expected = display_faces(short, f.astype('uint32'), src)
            assert np.array_equal(short[:, :7], vertices[start:end, :7]), p.name
            ids = faces[(faces[:, 0] >= start) & (faces[:, 0] < end)].astype(int)-start
            assert np.array_equal(ids, expected) and 0 <= ids.min() <= ids.max() < len(v)
            for table, xyz, tri, normals in (
                    (result[0], v[:, :3], f, v[:, 3:6]),
                    (result[1], vertices[start:end, :3].astype('f')/8., ids,
                     vertices[start:end, 3:6].astype('f'))):
                a, b, c = xyz[tri].transpose(1, 0, 2)
                dot = np.einsum('ij,ij->i', np.cross(b-a, c-a), normals[tri].mean(1))
                assert np.all(dot > 0.), (car.id, p.name, dot.min())
                table.setdefault(p.name, []).append((xyz, tri))
        start = end
    assert start == len(vertices)
    return result


def one(table, name, side):
    return [s for s in table[name] if (side*s[0][:, 2]).max() > 570.]


def overlap(a, b):
    v, f = a
    x, g = b
    y = np.concatenate((v, x)).astype('f')
    t = np.concatenate((f, g+len(v))).astype('i')
    tags = np.arange(len(t), dtype='i') >= len(f)
    return bool(contacts(y, t, tags.astype('i'), .01)[0, 1])


def scan(mesh, origins, direction):
    v, f = mesh
    scene = EmbreeScene()
    holder = TriangleMesh(scene, v.astype('f'), f.astype('i'))
    d = np.broadcast_to(np.array(direction, 'f'), origins.shape).copy()
    hit = scene.run(origins.astype('f'), d, output=1)
    assert holder is not None
    return np.where(hit['primID'] >= 0, hit['tfar'], np.nan)


def rim(mesh, heights):
    xyz, faces = mesh
    xy = frontal(xyz*[1, 1, np.sign(xyz[:, 2].mean())], FRONT)
    edges = xy[faces][:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2, 2)
    curve = []
    for y in heights:
        seg = edges[(edges[:, 0, 1] < y) != (edges[:, 1, 1] < y)]
        dx, dy = (seg[:, 1]-seg[:, 0]).T
        x = seg[:, 0, 0]+(y-seg[:, 0, 1])*dx/dy
        curve.append(float(x.max()+600.))
    return np.array(curve)


def flange(car, wall, shoe, side):
    # Inspect only the shared landing. The rounded toe and two turned
    # trailing caps outside the landing leave the shoe by design.
    x, z = np.meshgrid(np.arange(-1000., -579.), side*np.arange(640., 681., .5))
    rays = np.column_stack((x.ravel()+car.front, np.zeros(x.size), z.ravel()))
    bottom = scan(wall, rays, [0, 1, 0])
    rays[:, 1] = 255.
    top = 255.-scan(shoe, rays, [0, -1, 0])
    overlap = (top-bottom).reshape(x.shape)
    by_x = np.max(np.where(np.isfinite(overlap), overlap, -np.inf), axis=0)
    assert np.isfinite(by_x).all()
    return dict(stations=len(by_x), open=int((by_x < 0).sum()),
                minMM=round(float(by_x.min()), 4), maxMM=round(float(by_x.max()), 4))


def shell_landings(table, side):
    """Measure depth within both skins at every foil root's tip ring."""
    wall, = one(table, WALL, side)
    skin = {}
    for name in FOILS:
        part = max(one(table, name, side), key=lambda pair: (side*pair[0][:, 2]).max())
        xyz = part[0]
        section = xyz[side*xyz[:, 2] >= 654.99].copy()
        assert len(section) and np.max(abs(side*section[:, 2]-655.)) < .01
        section[:, 2] = side*735.
        high = 735.-scan(wall, section, [0, 0, -side])
        section[:, 2] = side*550.
        low = 550.+scan(wall, section, [0, 0, side])
        depth = np.minimum(high-655., 655.-low)
        assert np.all(depth > 2.), (name, depth.min())
        skin[name] = dict(samples=len(section), minCoverMM=round(float(depth.min()), 4))
    cap = []
    for bolt in one(table, BOLTS, side):
        xyz = bolt[0]
        ray = xyz.mean(axis=0, keepdims=True)
        ray[:, 2] = side*720.
        surface = 720.-scan(wall, ray, [0, 0, -side])[0]
        seat = side*xyz[:, 2]
        lift = float(seat.max()-surface)
        assert 0. < lift < 3. and surface-seat.min() > 10. and overlap(wall, bolt), lift
        cap.append(round(lift, 4))
    assert len(cap) == 2
    return dict(side=side, foils=skin, proudMM=cap)


def crest_projection(mesh, targets, code, lens):
    """Use the fixed automotive camera and a second pose fitted to wheels.

    A compound sweep cannot be measured as a single bounding rectangle.
    A few edge picks are partly hidden, so retain the individual distances
    as well as the observed height and the signed lateral bias.
    """
    from track_projection import project
    v, f = mesh
    item = targets['crest'][code]
    x, y, w, h = item['row']
    xy = (project(lens, v)-[x-w, y-h])/[2.*w, 2.*h]*[438.,326.]
    low, high = xy[:, 1].min(), xy[:, 1].max()
    e = xy[f][:, [[0,1],[1,2],[2,0]]].reshape(-1,2,2)
    curve = []
    for t in targets['levels']:
        y0 = (1.-t)*low+t*high
        seg = e[(e[:, 0, 1] < y0) != (e[:, 1, 1] < y0)]
        dx, dy = (seg[:, 1]-seg[:, 0]).T
        values = seg[:, 0, 0]+(y0-seg[:, 0, 1])*dx/dy
        curve.append(values.min() if code == 'SF-26' else values.max())
    delta = (np.array(curve)-item['x'])[np.array(item['mask']) > 0]
    shift = np.median(delta)
    return dict(curve=np.round(curve, 4).tolist(),
                span=round(float(high-low), 4),
                spanError=round(float(abs(high-low-np.ptp(item['yr']))), 4),
                shift=round(float(shift), 4),
                error=round(float(np.abs(delta).mean()), 4),
                shape=round(float(np.abs(delta-shift).mean()), 4))


def compare_crest(car, cam, cases, targets):
    code = car.code.replace(' ', '-')
    views = cases[code]['oblique']
    sign = -np.sign(views['reference']['lens'][0])
    readings = {}
    for label, pieces in (('earlier', original(car)), ('current', specific(car))):
        parts = {}
        for p in pieces:
            if p.name == WALL:
                v, f = part_mesh(p)
                parts.setdefault(WALL, []).append((v[:, :3], f))
        panel, = one(parts, WALL, sign)
        near, = one(parts, WALL, -1)
        readings[label] = dict(
            side=silhouette(near, car, cam, targets['side'][code]),
            **{key:crest_projection(panel, targets, code, views[key]['lens'])
               for key in ('reference','wheelFit')})
    a, b = readings['earlier'], readings['current']
    assert b['side']['meanPx'] < a['side']['meanPx']
    for key in ('reference', 'wheelFit'):
        assert b[key]['shape'] < a[key]['shape'] and b[key]['error'] < a[key]['error']
        if code != 'SF-26':
            assert b[key]['spanError'] < a[key]['spanError']
    return readings


def wall_test(car, table, side, targets):
    wall, = one(table, WALL, side)
    shoe, = one(table, 'Endplate shoe', side)
    seats = Counter()
    for name in MOUNTS:
        if name != WALL:
            for part in one(table, name, side):
                if overlap(wall, part):
                    seats[name] += 1
    assert seats == Counter({name: 2 if name == BOLTS else 1 for name in MOUNTS if name != WALL}), seats
    fittings = shell_landings(table, side)
    skin = fittings['foils']
    cap = fittings['proudMM']
    assert min(cap) > 1.
    contact = flange(car, wall, shoe, side)
    assert contact['open'] == 0 and contact['minMM'] > 1.
    edge = rim(wall, targets['rows'])
    mae = float(abs(edge-targets['highlights']).mean())
    assert mae < 2.5
    return dict(side=side, joints=dict(seats), foils=skin, proudMM=cap, landing=contact,
                edgePx=edge.round(3).tolist(), meanPx=round(mae, 4))


def outline(mesh, car, camera):
    # Sample the two envelopes of the projected triangular wall, not
    # the convex hull. A concave undercut must not create a phantom edge.
    xyz, f = mesh
    uv, pos, _, _ = side_lens(car, camera)
    xy = xyz@uv.T+pos-[900, int(camera['front'][1])-65]
    edge = xy[f][:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2, 2)
    x = np.linspace(xy[:, 0].min()+1e-6, xy[:, 0].max()-1e-6, 601)
    upper, lower = [], []
    for s in x:
        line = edge[(edge[:, 0, 0] < s) != (edge[:, 1, 0] < s)]
        dx, dy = (line[:, 1]-line[:, 0]).T
        y = line[:, 0, 1]+(s-line[:, 0, 0])*dy/dx
        upper.append(y.min())
        lower.append(y.max())
    return np.vstack((np.c_[x, upper], np.c_[x, lower][::-1]))


def silhouette(mesh, car, cam, marks):
    perimeter = outline(mesh, car, cam)
    vec = np.roll(perimeter, -1, axis=0)-perimeter
    t = ((np.array(marks)[:, None, :]-perimeter)*vec).sum(2)
    u = np.clip(t/np.maximum((vec*vec).sum(1), 1e-20), 0., 1.)
    near = perimeter + u[:, :, None]*vec
    dist = np.linalg.norm(np.array(marks)[:, None, :]-near, axis=2)
    match = near[np.arange(len(marks)), np.argmin(dist, axis=1)]
    return dict(closest=match.round(3).tolist(), meanPx=round(float(dist.min(1).mean()), 4),
                maxPx=round(float(dist.min(1).max()), 4))


def previous(car, case, target):
    machined = {}
    for p in original(car):
        if p.group == 1 and p.name in (WALL, 'Endplate shoe'):
            v, f = part_mesh(p)
            machined.setdefault(p.name, []).append((v[:, :3], f))
    before = []
    for side in (-1, 1):
        p, = one(machined, WALL, side)
        s, = one(machined, 'Endplate shoe', side)
        curve = rim(p, target['rows'])
        assert np.max(abs(curve-target['before'])) < .051
        before.append(dict(side=side, landing=flange(car, p, s, side),
                           meanPx=round(float(abs(curve-target['highlights']).mean()), 4)))
    wall, = one(machined, WALL, -1)
    return dict(side=silhouette(wall, car, case, target['side']['W17']), frontal=before)


def inspect(car, packed, camera, target):
    code = car.code.replace(' ', '-')
    report = {}
    for k, table in zip(('source','installed'), layer(car, packed)):
        a, = one(table, WALL, -1)
        b, = one(table, WALL, 1)
        assert len(table[WALL]) == 2
        xyz = b[0]
        limits = np.stack((xyz.min(0), xyz.max(0)))-[car.front, 0., 0.]
        assert 565. < limits[0, 2] and limits[1, 2] < 680.
        record = dict(boundsXFHeightSpanMM=limits.round(4).tolist(),
                      silhouette=silhouette(a, car, camera, target['side'][code]))
        joints = []
        for side, wall in ((-1, a), (1, b)):
            joined = [n for n in FOILS if any(overlap(wall, x) for x in one(table, n, side))]
            joints.append(joined)
        record['foilContacts'] = joints
        assert joints == [list(FOILS), list(FOILS)]
        record['attachment'] = [shell_landings(table, s) for s in (-1,1)]
        if code == 'W17':
            record['detail'] = [wall_test(car, table, s, target) for s in (-1, 1)]
        report[k] = record
    assert report['source']['foilContacts'] == report['installed']['foilContacts']
    return report


def main(folder):
    if not TRACK:
        raise ValueError('Use the circuit assembly')
    raw = (ASSETS/'Atelier.mesh').read_bytes()
    target = json.loads(TARGET.read_bytes())
    registration = TARGET.with_name('bahrain.json').read_bytes()
    cameras = {r['id']: r for r in json.loads(registration)['studies']}
    info = dict(mesh=sha256(raw).hexdigest(), target=sha256(TARGET.read_bytes()).hexdigest(),
                cameras=sha256(registration).hexdigest(), cars={},
                before=previous(GRID[0], cameras['mercedes'], target))
    poses = (folder/'WheelPose.json').read_bytes()
    info['pose'] = sha256(poses).hexdigest()
    cases = {r['code']:r for r in json.loads(poses)['cars']}
    assert json.loads(poses)['mesh'] == info['mesh']
    for i, car in enumerate(GRID):
        code = car.code.replace(' ', '-')
        cam = cameras[car.id]
        row = inspect(car, read_block(raw, i+1), cam, target)
        if code in target['crest']:
            row['crest'] = compare_crest(car, cam, cases, target)
        info['cars'][code] = row
        print(code, row['source']['silhouette']['meanPx'], row['installed']['silhouette']['meanPx'],
              [len(g) for g in row['installed']['foilContacts']], flush=True)
    (folder/'Endplates.json').write_text(json.dumps(info, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('checks', type=Path)
    main(parser.parse_args().checks)
