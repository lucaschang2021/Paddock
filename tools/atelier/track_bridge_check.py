"""Measure a local front assembly in the existing wheel-fitted camera.

The geometry mask isolates the nose, pylons and front foils. The bands
in bridge_targets.json are hand readings, including uncertainty, from
the oblique views. This is a check of the fit, not a homologation test.
"""

import argparse
import json
import os
from hashlib import sha256
from pathlib import Path

os.environ.setdefault('ATELIER_SERIES', 'track')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
import numpy as np
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from scipy.ndimage import label

from edition import ASSETS, TRACK
from geometry import sample
from grid import GRID
from ray_tree import read_block
from sculpt import specific, part_mesh
from track_projection import lens, project
from track_access import CAPPED, EXPOSED


HERE = Path(__file__).parent
BOOK = HERE / 'bridge_targets.json'
POSES = HERE / 'oblique.json'
CAMERAS = {r['id']: r for r in json.loads(POSES.read_bytes())}
SUPPORT = HERE / 'support_views.json'
FITTINGS = {'Nose access lid seal', 'Flush adjuster bezel', 'Flush adjuster socket'}
NOSE = 'Survival cell and nose'
LEG = 'Nose pylon'
FOIL = 'Main plane'
SHOE = 'Pylon shoe return'
VISIBLE = {NOSE, LEG, FOIL, SHOE, 'First flap', 'Trim flap', 'Nose grille blade',
           'Flap actuator', 'Active wing fairing', 'Central actuator spine'}


def portion(pieces, compact, *, extra=frozenset()):
    """Keep indices from the actual compact block, including retriangulations."""
    coords, indices = compact
    start = 0
    result = []
    for part in pieces:
        v, f = part_mesh(part)
        end = start + len(v)
        if part.group in (0, 1) and part.name in VISIBLE | FITTINGS | extra:
            xyz = v[:, :3]
            positions = coords[start:end, :3].astype(float) / 8.
            assert np.max(np.abs(xyz - positions)) < .063, part.name
            tri = indices[(indices[:, 0] >= start) & (indices[:, 0] < end)].astype(int) - start
            assert tri.min() >= 0 and tri.max() < len(v)
            result.append((part, (xyz, f), (positions, tri)))
        start = end
    assert start == len(coords)
    return result


def scene_for(parts, index, names):
    coords, triangles, tags = [], [], []
    offset = 0
    for row in parts:
        part = row[0]
        if part.name not in names:
            continue
        v, f = row[index]
        coords.append(v)
        triangles.append(f + offset)
        offset += len(v)
        token = 1 if part.name == NOSE else 4
        if part.name in (LEG, SHOE):
            token = 2 if v[:, 2].mean() < 0 else 3
        tags.append(np.full(len(f), token, dtype=np.uint8))
    scene = EmbreeScene()
    mesh = TriangleMesh(scene, np.vstack(coords).astype('f'), np.vstack(triangles).astype('i'))
    return scene, mesh, np.concatenate(tags)


def mask(car, parts, index, w=400, h=225, width=142):
    camera = CAMERAS[car.id]
    a, b = camera['nose']
    origin = [a - width / 2, b - width * h / w * .43]
    target, frame, back, distance, k, centre = lens(camera['lens'])
    scene, mesh, tags = scene_for(parts, index, VISIBLE)
    y, x = np.mgrid[:h, :w]
    uv = np.column_stack((x.ravel(), y.ravel())) + .5
    rays = (uv * width / w + origin - centre) @ frame / k - distance * back
    rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    source = np.broadcast_to(target + distance * back, rays.shape)
    hit = scene.run(source.astype('f'), rays.astype('f'))
    return np.where(hit >= 0, tags[hit], 0).reshape(h, w)


def measure(image):
    # Keep the largest connected patch of each item. A sliver behind a
    # flap must not determine the foot or the width of a support.
    pic = image.copy()
    for token in (1, 2, 3):
        components, count = label(pic == token, np.ones((3, 3)))
        if not count:
            raise ValueError(f'Missing shape {token} in the local view')
        keep = np.bincount(components.ravel())[1:].argmax() + 1
        pic[(pic == token) & (components != keep)] = 0

    def foot(token):
        y, x = np.where(pic == token)
        base, top = np.quantile(y, [.976, .07])

        def scan(height):
            pixels = x[abs(y - ((1 - height) * base + height * top)) <= 1.5]
            return (pixels.max() + pixels.min()) / 2., np.ptp(pixels) + 1

        return np.array([scan(.04)[0], base]), scan(.35), scan(.73)

    a, m, u = foot(2)
    b, n, v = foot(3)
    midpoint = (a + b) / 2.
    span = b[0] - a[0]
    y, x = np.where(pic == 1)
    underside = y[abs(x - midpoint[0]) < span * .12]
    gap = midpoint[1] - np.quantile(underside, .988)
    return np.round([span, gap, (m[1] + n[1]) / 2, span - (v[0] - u[0])], 1)


def distance_to_bands(values, bands):
    low, high = np.asarray(bands).T
    return float(np.maximum(0., np.maximum(low - values, values - high)).sum())


def levels(surface, xyz):
    """Lower and upper boundaries of a solid on vertical rays."""
    scene = surface[0]
    limits = []
    for sign in (-1., 1.):
        origins = xyz.reshape(-1, 3).astype('f')
        origins[:, 1] = 1000. * sign
        rays = np.broadcast_to([0., -sign, 0.], origins.shape).astype('f')
        trace = scene.run(origins, rays, output=1)
        y = np.where(trace['primID'] >= 0, sign * (1000. - trace['tfar']), -sign * 1000.)
        limits.append(y.reshape(xyz.shape[:2]))
    return limits


def embed(parts, index, foil=FOIL):
    """Both end rings must sit within their mounting surfaces.

    Test each longitudinal generator on the native section grid, not just
    two centre points. Also check that it exits and enters only once.
    """
    plane = scene_for(parts, index, {foil})
    shell = scene_for(parts, index, {NOSE})
    rows = []
    for item in parts:
        part = item[0]
        if part.name != LEG:
            continue
        shape = sample(part)[0].shape
        xyz = item[index][0][:np.prod(shape[:2])].reshape(shape)
        y = xyz[:, :, 1]
        floor, upper = levels(plane, xyz)
        lower, crown = levels(shell, xyz)
        a = np.minimum(upper[0] - y[0], y[0] - floor[0])
        b = np.minimum(y[-1] - lower[-1], crown[-1] - y[-1])
        for status in (y <= upper, y >= lower):
            changes = (status[1:] != status[:-1]).sum(axis=0)
            if not np.all(changes == 1):
                raise ValueError('Re-entry or loss of contact at ' + part.name)
        if min(a.min(), b.min()) < .25:
            raise ValueError('Exposed mounting cap at ' + part.name)
        rows.append(dict(side=int(np.sign(xyz[:, :, 2].mean())), samples=shape[1],
                         footMM=round(float(a.min()), 4), collarMM=round(float(b.min()), 4)))
    assert sorted(row['side'] for row in rows) == [-1, 1]
    return rows


def _port_error(cam, positions, measured):
    """Local registration removes translation and scale using the two ovals."""
    def frame(q):
        d = q[1] - q[0]
        return np.array([d, [-d[1], d[0]]]) / (d @ d)
    photo = np.asarray(measured, dtype=float)
    model = project(cam['lens'], positions)
    q = frame(model) @ (model[2:] - model[0]).T
    delta = photo[0] + np.linalg.solve(frame(photo), q).T - photo[2]
    return np.linalg.norm(delta, axis=1).round(3).tolist()


def access(car, parts, index, spec):
    """Confirm that the cover is seated, including on the 1/8 mm grid."""
    from track_setup import PROFILES
    start = car.front - PROFILES[car.id].nose[0]
    shell = scene_for(parts, index, {NOSE})
    def mesh(name):
        item = next(p for p in parts if p[0].name == name)
        shape = sample(item[0])[0].shape
        return item[0], item[index][0][:np.prod(shape[:2])].reshape(shape)
    _, metal = mesh('Flush adjuster bezel')
    head, socket = mesh('Flush adjuster socket')
    def depth(xyz):
        lower, crown = levels(shell, xyz)
        assert np.all(lower < crown)
        return xyz[:, :, 1] - crown
    rim, cap = depth(metal), depth(socket)
    floor = float(rim[0].max())
    land = float(rim.max(axis=0).min())
    inside = float(cap[0].max())
    height = float(cap[-1].min())
    if max(floor, inside) > -.10 or min(land, height) < .10:
        raise ValueError((car.code, 'Unseated access hardware', floor, inside, land, height))
    centre = socket[-1].mean(axis=0)
    result = dict(painted=head.material == 1,
                  centreMM=[round(float(centre[0]-start),3),round(float(centre[2]),3)],
                  seatMM=round(-max(floor,inside),3), faceMM=round(min(land,height),3))
    if car.id != 'redbull':
        assert result['painted']
        return result
    _, seal = mesh('Nose access lid seal')
    depth_seal = depth(seal[:-1])
    assert len(depth_seal) >= 150 and np.all(depth_seal.min(axis=1) < -.35)
    assert np.all(depth_seal.max(axis=1) > .12)
    x, z = spec['priorMM']
    p = np.array([[start+d,0.,0.] for d in spec['datumMM']] +
                 [[start+x,0.,z],list(centre)])
    p[:,1] = levels(shell, p[None])[1][0]
    result['sealSections'] = len(depth_seal)
    result['sealSeatMM'] = round(float(-depth_seal.min(axis=1).max()),3)
    result['sealFaceMM'] = round(float(depth_seal.max(axis=1).min()),3)
    support = next(r for r in json.loads(SUPPORT.read_bytes()) if r['id']==car.id)
    for name, cam in [('oblique',CAMERAS[car.id]),('support',support)]:
        errors = _port_error(cam,p,spec[name]['pixels'])
        if not errors[1] < 2.5 < errors[0]:
            raise ValueError((car.code, name, 'Access photo registration', errors))
        result[name+'Px'] = errors
    return result


def recheck_legs(car, parts):
    """Separate real motion of the supports from occlusion by the new hood."""
    from track_nose_check import previous
    before = []
    originals = []
    current = [p for p, *_ in parts if p.name in {LEG, SHOE}]
    for p in specific(car, previous(car)):
        if p.group in (0,1) and p.name in VISIBLE:
            v,f = part_mesh(p)
            before.append((p,(v[:,:3],f)))
        if p.name in {LEG, SHOE}:
            originals.append(p)
    assert len(originals)==len(current)==4
    moved = 0
    for a,b in zip(originals, current, strict=True):
        assert a.name==b.name
        old = a.data[0]
        new = b.data[0]
        if np.array_equal(old,new):
            continue
        assert car.id=='mercedes'
        if a.name==LEG:
            assert np.array_equal(old[4:],new[4:])
            assert np.array_equal(old[:,:,1:],new[:,:,1:])
            dx=new[:,:,0]-old[:,:,0]
            assert np.min(dx)>=0 and np.max(dx)<=4.000001
        moved += 1
    assert moved==(4 if car.id=='mercedes' else 0)
    return measure(mask(car,before,1)).tolist(), moved


def check_aston_foot(car, parts, reference):
    """Prove which pixels alter the apparent taper at the two fixed mounts.

    The 73% scanline depends on the observed top of each leg. The deeper
    nose hides a few samples, so that row can move with no change to the
    leg. Keep the unmodified measurement and replay it with the old shell.
    """
    from track_root_check import before
    assert car.id=='aston_martin'
    def packed(p):
        v,f=part_mesh(p)
        return p,(v[:,:3],f)
    original=[packed(p) for p in specific(car,before(car))
              if p.group in (0,1) and p.name in VISIBLE]
    current=[p for p in parts if p[0].name in VISIBLE]
    fixed=vertices=0
    for (p,(v,f)),(q,(w,g),(phone,_)) in zip(original,current,strict=True):
        assert q.name==p.name and q.group==p.group
        if p.name==NOSE:
            continue
        assert np.array_equal(v,w) and np.array_equal(f,g),p.name
        assert np.array_equal(np.rint(v.astype(np.float32)*8),phone*8),p.name
        fixed+=1
        vertices+=len(v)
    assert fixed==10 and len(original)==fixed+1
    prior=mask(car,original,1)
    assert measure(prior).tolist()==reference
    report=dict(unchangedParts=fixed,vertices=vertices)
    for key,i in [('source',1),('mobile',2)]:
        # Swap the shell only, retaining every triangle of the actual arms.
        substitute=[old if old[0].name==NOSE else (row[0],row[i])
                    for old,row in zip(original,current,strict=True)]
        replay=mask(car,substitute,1)
        if i==1:
            assert np.array_equal(replay,prior)
        actual=mask(car,current,i)
        changed=actual!=replay
        assert np.all(((actual==1)|(replay==1))[changed])
        assert not np.any((replay==1)&np.isin(actual,[2,3]))
        hidden=(actual==1)&np.isin(replay,[2,3])
        recovered=np.where(hidden,replay,actual)
        counts=[int(np.count_nonzero(hidden&(replay==token))) for token in (2,3)]
        assert min(counts)>0 and sum(counts)<=28
        assert measure(replay).tolist()==measure(recovered).tolist()==reference
        delta=measure(actual)-reference
        assert np.array_equal(delta,[0.,0.,0.,-1.])
        report[key]=dict(priorShell=measure(replay).tolist(),
                         supportsRestored=measure(recovered).tolist(),
                         hiddenPixels=counts,delta=delta.tolist())
    return report


def main(track):
    if not TRACK:
        raise ValueError('Use the Track assembly')
    table = json.loads(BOOK.read_bytes())
    targets = {r['id']: r for r in table['entries']}
    assert set(targets) == {c.id for c in GRID}
    raw = (ASSETS / 'Atelier.mesh').read_bytes()
    cars = []
    for i, car in enumerate(GRID):
        obj = targets[car.id]
        code = car.code.replace(' ', '-')
        assert code == obj['code']
        parts = portion(specific(car), read_block(raw, i + 1))
        native = measure(mask(car, parts, 1))
        mobile = measure(mask(car, parts, 2))
        delta = np.max(np.abs(native - mobile))
        bands = obj['range']
        item = dict(code=code, prior=obj['prior'], current=native.tolist(), mobile=mobile.tolist(),
                    view=CAMERAS[car.id]['url'], reference=obj['reference'])
        if bands:
            item['previousOutsidePx'] = distance_to_bands(np.array(obj['prior']), bands)
            item['currentOutsidePx'] = distance_to_bands(native, bands)
            if item['currentOutsidePx'] >= item['previousOutsidePx'] or delta > 2.:
                raise ValueError((code, item))
        else:
            item['protected'], item['toeParts'] = recheck_legs(car, parts)
            if item['protected']!=obj['prior'] or delta>2.:
                raise ValueError('Invalid earlier contour or packing on '+code)
            if car.id=='aston_martin':
                item['occlusion']=check_aston_foot(car, parts, obj['prior'])
        item['landing'] = 'First flap' if car.id in ('mercedes','aston_martin') else FOIL
        item['seats'] = embed(parts,1,item['landing'])
        item['mobileSeats'] = embed(parts,2,item['landing'])
        if car.id == EXPOSED or car.id in CAPPED:
            item['access'] = access(car, parts, 1, table['service'])
            item['mobileAccess'] = access(car, parts, 2, table['service'])
        cars.append(item)
        print(code, np.array(obj['prior']), '->', native, 'mobile', mobile, flush=True)

    summary = dict(mesh=sha256(raw).hexdigest(), targets=sha256(BOOK.read_bytes()).hexdigest(),
                   support=sha256(SUPPORT.read_bytes()).hexdigest(),
                   poses=sha256(POSES.read_bytes()).hexdigest(), units=table['units'],
                   fields=table['fields'], cars=cars)
    path = track / 'Checks' / 'Bridges.json'
    path.write_text(json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + '\n',
                    encoding='utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('track', type=Path)
    main(parser.parse_args().track)
