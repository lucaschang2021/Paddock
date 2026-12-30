"""See which piece, if any, is visible below the nose.

Use the measured wheel-only camera for each photo. Intersect the actual
installed first surface, then the isolated *same* support triangles. A
black area need not be free space or the underside of the survival cell.
The extraction uses quantized 3D keys, not label colors in a render.
"""
from pathlib import Path
from hashlib import sha256
import os
import json

import numpy as np
from PIL import Image
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from track_projection import side_lens, lens, project
from forebody_wall_fit import setup, inputs

TAGS = ('open', 'nose', 'pylon', 'shoe', 'main', 'board', 'aux', 'other')
BRIDGE = {'Nose pylon': 2, 'Pylon shoe return': 3, 'Main plane': 4, 'Front endplate': 5}


def keys(v):
    a = np.rint(v[:, :3].astype('f')*8)
    assert np.abs(a).max() < 32768.
    x,y,z = a.astype('i8').T
    return (x << 32) + (y << 16) + z


def registration(fore, code, raw, installed=True):
    from registration import parts as split
    from forebody_stays import fittings
    from forebody_drive import resample
    from sculpt import part_mesh
    from forebody_front_package import fingerprint
    car, _, group, _ = inputs(fore, code)
    if code == 'SF-26':
        group = fittings(group)
    if code == 'MCL40' and installed:
        from forebody_mcl_bridge import fittings as bridge
        group = bridge(group)
    v, f, masks = split(raw, car)
    marks = np.full(len(f), 7, 'u1')
    marks[masks['plane']] = 6
    marks[masks['nose']] = 1
    ids = np.flatnonzero(masks['plane'])
    fk = keys(v)[f[ids]]
    receipt = []
    legs = []
    for i, part in enumerate(group):
        if part.group != 1 or part.name not in BRIDGE:
            continue
        xyz, triangles = part_mesh(resample(part))
        active = np.unique(keys(xyz))
        assert np.isin(active, fk).all(), (code, part.name)
        match = ids[np.isin(fk, active).all(1)]
        assert len(match) >= .55*len(triangles) and (marks[match] == 6).all()
        marks[match] = BRIDGE[part.name]
        if part.name == 'Nose pylon':
            legs.append(xyz[:, :3])
        receipt.append(dict(part=part.name, index=i, net=fingerprint(part.data[0]),
                            nodes=len(active), triangles=len(match)))
    assert len(legs) == 2 and len([r for r in receipt if r['part'] == 'Pylon shoe return']) == 2
    assert (marks[masks['car']] == 2).any()
    full = masks['car']
    return car, v, f[full], marks[full], np.vstack(legs), receipt


def orthographic(car, wheel, camera):
    frame = dict(wheel)
    for edge in ('front', 'rear'):
        frame[edge] = camera['probes'][edge]['fitted']
    screen, origin, back, pitch = side_lens(car, frame)
    def emit(xy):
        start = (xy-origin)@screen/pitch**2+back*10000.
        return start, np.broadcast_to(-back, start.shape)
    return lambda xyz: xyz@screen.T+origin, emit


def oblique(measurement, pose=None):
    theta = np.array(measurement['lens'] if pose is None else pose, float)
    theta[4:] *= measurement['size'][0]/measurement['width']
    centre, frame, back, d, scale, offset = lens(theta)
    def emit(xy):
        dist = (xy-offset)@frame/scale-back*d
        return np.broadcast_to(centre+back*d, dist.shape), dist/d
    return lambda xyz: project(theta, xyz), emit


def rays(v, f, marks):
    world = EmbreeScene()
    mesh = TriangleMesh(world, (v*.001).astype('f'), f.astype('i'))
    def cast(origin, direction):
        hit = world.run(np.ascontiguousarray(origin*.001, 'f'),
                        np.ascontiguousarray(direction, 'f'), output=1)
        k = hit['primID']
        return np.where(k >= 0, marks[k], 0).astype('u1')
    return cast, mesh


def trace(scenes, optical, left, top, width, height, scale):
    xx = left+(np.arange(round(width*scale))+.5)/scale
    yy = top+(np.arange(round(height*scale))+.5)/scale
    views = [np.zeros((len(yy),len(xx)), 'u1') for _ in scenes]
    for i in range(0, len(yy), 64):
        xy = np.stack(np.meshgrid(xx, yy[i:i+64]), axis=-1).reshape(-1,2)
        bundle = optical[1](xy)
        for (cast, mesh), layer in zip(scenes, views, strict=True):
            patch = layer[i:i+64]
            patch[:] = cast(*bundle).reshape(patch.shape)
    return views


def draw_case(car, xyz, faces, marks, poles, refs, key):
    wheel, camera, angle = refs
    aux = key == 'angle'
    optics = oblique(angle) if aux else orthographic(car, wheel, camera)
    width, height = angle['size'] if aux else wheel['frame']
    uv = optics[0](poles)
    lo = uv.min(0)
    hi = uv.max(0)
    if aux:
        size = min(800, max(280, np.ceil(max((hi-lo)*[2.25, 4.5])*1.04/2)*2))
    else:
        size = 132
    # Keep the entire window within the source image, also when
    # the nose has been clipped by the original photographer.
    mid = .5*(lo+hi)
    x = int(np.clip(np.round(mid[0]-.50*size),0,max(0,width-size)))
    y = int(np.clip(np.round(mid[1]-.26*size),0,max(0,height-size/2)))
    rect = [x, y, int(min(size,width)), int(min(.5*size,height))]
    active = (marks == 2) | (marks == 3)
    scenes = [rays(xyz,faces,marks), rays(xyz,faces[active],marks[active])]
    scale = 2 if aux else 8
    base, only = trace(scenes, optics, *rect, scale)
    return rect, scale, base, only


def mcl_views(root):
    """Independent side and oblique gauges. Do not optimize the camera.

    Subpixel area here measures disagreement with a manually delineated
    patch of visible background. The oblique case uses all eight published
    perturbations in addition to the nominal wheel fit.
    """
    from forebody_mcl_bridge import CODE, PLANE, fittings
    from sculpt import part_mesh
    car, _, stock, _ = inputs(root, CODE)
    revised = fittings(stock)
    def face(parts):
        names = ('Nose pylon', 'Pylon shoe return', 'Main plane', 'Front endplate', 'First flap')
        v, f, ids, off = [], [], [], 0
        for i, part in enumerate(parts):
            if i != 0 and (part.group != 1 or part.name not in names):
                continue
            base, face = part_mesh(part)
            v.append(base[:, :3])
            f.append(face+off)
            off += len(base)
            tag = 1 if i == 0 else BRIDGE.get(part.name, 6)
            ids.extend([tag]*len(face))
        return rays(np.vstack(v), np.vstack(f), np.asarray(ids, 'u1'))
    return car, [face(stock), face(revised)], [stock[PLANE], revised[PLANE]]


def window(scene, optics, bounds):
    x0, y0, w, h = bounds
    yy, xx = np.mgrid[y0:y0+h,x0:x0+w]
    points = np.column_stack((xx.ravel(),yy.ravel()))+.5
    return scene[0](*optics[1](points)).reshape(yy.shape)



def cameras(study, ref, code):
    sources = []
    for name in ('WheelTrace', 'WheelCamera', 'Secondary'):
        sources.append(json.loads((study/(name+'.json')).read_bytes())['cars'][code])
    for row in (sources[0], sources[-1]):
        photo = (ref / row['file']).resolve()
        assert ref.resolve() in photo.parents
        assert sha256(photo.read_bytes()).hexdigest() == row['sha256']
        with Image.open(photo) as shot:
            w, h = row.get('size') or row['frame']
            assert shot.width == w and shot.height >= h+row.get('offset', 0)
    return sources


# Hand-picked native image coordinates. The reference row in test-1.jpg
# starts at y=600. These rectangles contain unbroken background. The
# second is a piece of the red advertising wall visible through the gap.
CUTS = dict(side=(1136, 219, 6, 7), angle=(2902, 1497, 17, 20))
COLUMNS = np.array([1135, 1137, 1140, 1142, 1145, 1148, 1150,
                    1152, 1154, 1157, 1160, 1162, 1164])+.5
SIDE = np.array([[227., 226.9, 226.7, 227., 230., 233.6, 235.7, 236.7,
                  237., 237.9, 238.6, 239., 240.],
                 [245., 245.6, 245.9, 245.9, 246., 246., 245.7, 245.4,
                  245.3, 245., 244.3, 243.4, 241.6]]).T
OBLIQUE = np.arange(2898., 3019., 10.)+.5
ANGLE = np.array([1522, 1532, 1543, 1555, 1566, 1576, 1583,
                  1589, 1594, 1599, 1603, 1608, 1612])


def foil(part, optics, columns):
    """Projected extrema of the isolated foil at the marked columns."""
    from geometry import sample
    from dataclasses import replace
    net = part.data[0]
    points = sample(replace(part, data=(net, 3, 2)))[0]
    uv = optics[0](points.reshape(-1, 3)).reshape(*points.shape[:2], 2)
    a = np.concatenate([uv[:-1], uv], axis=0).reshape(-1, 2)
    b = np.concatenate([uv[1:], np.roll(uv, -1, axis=1)], axis=0).reshape(-1, 2)
    result = []
    for x in columns:
        take = (a[:, 0] > x) != (b[:, 0] > x)
        px, py = a[take].T
        qx, qy = b[take].T
        y = py+(x-px)/(qx-px)*(qy-py)
        result.append([y.min(), y.max()])
    return np.array(result)


def survey_fit(root, study, ref):
    """Score the two observations on the fitted subassembly before export.

    Installation is checked again on the complete phone geometry. Keep
    the four corners of the reference windows fixed across both passes.
    """
    from forebody_mcl_bridge import CODE
    car, scenes, planes = mcl_views(root)
    rows = cameras(study, ref, CODE)
    angle = rows[-1]
    result = {}
    for key, box in CUTS.items():
        secondary = key == 'angle'
        src = rows[2 if secondary else 0]
        views = ([oblique(angle, v) for v in (None, *angle['trials'])]
                 if secondary else [orthographic(car, *rows[:2])])
        columns = OBLIQUE if secondary else COLUMNS
        row = dict(file=src['file'], sha256=src['sha256'], offset=src.get('offset', 0),
                   box=list(box), pixels=box[2]*box[3], columns=columns.tolist(),
                   edge=(ANGLE if secondary else SIDE).tolist())
        for label, cast, part in zip(('before', 'after'), scenes, planes, strict=True):
            maps = [window(cast, view, box) for view in views]
            counts = [int(np.sum(m != 0)) for m in maps]
            seen = {tag:int(np.sum(maps[0] == i)) for i, tag in enumerate(TAGS)}
            y = foil(part, views[0], columns)
            delta = y[:, :1]-ANGLE[:, None] if secondary else y-SIDE
            row[label] = dict(first=seen, blocked=counts, delta=delta.round(4).tolist(),
                              mae=np.mean(abs(delta), axis=0).round(4).tolist())
        old, new = row['before'], row['after']
        assert old['blocked'][0] == row['pixels'] and new['blocked'][0] == 0
        assert all(a < b for a, b in zip(new['blocked'], old['blocked'], strict=True))
        assert np.all(np.array(new['mae']) < old['mae']), row
        result[key] = row
    return result


def path_for(mask, rect, scale):
    """Use a subpixel path in *native photo* coordinates. The crop is open
    at image borders. Do not add a frame or draw artificial crop edges.
    """
    from contourpy import contour_generator
    if not mask.any():
        return []
    x, y = rect[:2]
    lines = contour_generator(z=mask.astype(float)).lines(.5)
    paths = []
    for loop in lines:
        if len(loop) < 4:
            continue
        # Remove only straight runs, leaving the measured pixels intact.
        keep = np.r_[True, (np.diff(loop, n=2, axis=0) != 0.).any(1), True]
        q = (loop[keep]+.5)/scale+[x, y]
        paths.append('M'+' '.join('%.3f,%.3f' % tuple(v) for v in q))
    return paths


def render_paths(bundle, refs, key):
    rect, scale, base, only = draw_case(*bundle, refs, key)
    visible = (base == 2) | (base == 3)
    support = (only == 2) | (only == 3)
    assert not (visible & ~support).any() or (visible & ~support).sum() <= 4
    assert support.any()
    hidden = {name:int(np.sum((base == k) & support)) for k, name in enumerate(TAGS)}
    shape = {tag:path_for(mask, rect, scale) for tag, mask in
             (('nose', base == 1), ('stay', visible), ('foil', base == 4),
              ('board', base == 5), ('isolated', support))}
    return dict(box=rect, resolution=scale, samples=int(support.sum()),
                visible=int((visible & support).sum()), hits=hidden, contours=shape)


def publication(fore, mesh, ref, study):
    setup(fore)
    raw = mesh.read_bytes()
    digest = sha256(raw).hexdigest()
    reports = {}
    for name in ('WheelTrace', 'WheelCamera', 'Secondary'):
        reports[name] = sha256((study/(name+'.json')).read_bytes()).hexdigest()
    document = json.loads((study/'Secondary.json').read_bytes())
    assert digest == document['mesh'] and len(document['cars']) == 11
    report = dict(mesh=digest, inputs=reports, method=sha256(Path(__file__).read_bytes()).hexdigest(),
                  cars={})
    for code in document['cars']:
        rows = cameras(study, ref, code)
        *geometry, parts = registration(fore, code, raw)
        result = report['cars'][code] = dict(parts=parts)
        for key in ('side', 'angle'):
            result[key] = render_paths(geometry, rows, key)
        if code == 'MCL40':
            old = json.loads((fore/'Checks'/'MCL40-Bridge.json').read_bytes())
            car, v, f, marks, _ = geometry
            stock = rays(v, f, marks)
            for key, bounds in CUTS.items():
                metrics = old['photo'][key]
                opt = orthographic(car, *rows[:2]) if key == 'side' else oblique(rows[-1])
                blocked = int(np.count_nonzero(window(stock, opt, bounds)))
                result[key]['measured'] = dict(metrics, installedBlocked=blocked)
                assert blocked < .1*metrics['pixels'], (key, blocked)
        print(code, *(f"{k}: {result[k]['visible']} / {result[k]['samples']}"
                      for k in ('side', 'angle')), flush=True)
    dest = study/'BridgeSight.json'
    tmp = dest.with_suffix('.pending')
    assert not dest.is_symlink() and not tmp.exists() and not tmp.is_symlink()
    with tmp.open('x', encoding='utf8') as fp:
        json.dump(report, fp, separators=(',', ':'), allow_nan=False)
    assert json.loads(tmp.read_bytes()) == report
    tmp.replace(dest)


if __name__ == '__main__':
    import sys
    assert __debug__
    publication(*(Path(q).resolve() for q in sys.argv[1:]))
