"""Read the W17 front endplate against the supplied, uncropped photograph.

ATELIER_SERIES=track python -B tools/atelier/w17_visible_edge.py TRACK PHOTO [--audit PRIVATE_DIRECTORY]
Without --audit the check is read-only. Photo crops are private to the audit.
"""
from argparse import ArgumentParser
from functools import lru_cache
from hashlib import sha256
import json
from mmap import mmap, ACCESS_READ
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene

from edition import TRACK
from front_registration import FRONT, frontal
from grid import GRID
from sculpt import part_mesh, specific
from track_glb_check import decode
from w17_pose import FRONT_X, head_on


WALL = 'Front endplate'
SIDES = ('left', 'right')
# Source column indices, picked on the thin highlight against each tyre.
# At the right double reflection follow the outer streak. These are raw picks
# in the two original windows, before any GLB measurement. Dark ends excluded.
PICKS = (
    (405, 198, 1009), (415, 196, 1012), (425, 194, 1014),
    (435, 192, 1017), (445, 190, 1019), (455, 188, 1022),
    (465, 185, 1025), (475, 181, 1028), (485, 179, 1032),
    (495, 173, 1035), (505, 171, 1038), (515, 165, 1041),
    (525, 161, 1045), (535, 156, 1049), (545, 152, 1054),
)
# Same bounds and sampling on both sides. Distances are from image x=600.
X0, X1, DX = 360, 490, 1/16
Y0, Y1, DY = 374, 606, 1/4


def photo_marks(image):
    """Check the five-scanline highlight at each hand-labelled column."""
    gray = np.asarray(image.convert('L'))
    result = []
    for y, left, right in PICKS:
        readings = []
        for x in (left, right):
            lum = gray[y-2:y+3, x-1:x+2].mean(axis=0)
            if lum[1] < 70 or lum.max()-lum[1] > 1:
                raise ValueError(f'Unconfirmed highlight at {x}, {y}: {lum}')
            readings.append(round(float(lum[1]), 1))
        result.append(dict(y=y+.5, photoX=[left+.5, right+.5], luma=readings))
    # The lower return remains bright on image-right only. Keep every local
    # maximum meeting the same luma floor in a fixed 5-row sweep. Never mirror
    # these one-sided observations into pairs or pool them with the main set.
    lower = []
    for y in range(550, 586, 5):
        lum = gray[y-2:y+3, 1051:1080].mean(axis=0)
        k = int(lum.argmax())
        if lum[k] >= 70 and 0 < k < len(lum)-1:
            lower.append(dict(y=y+.5, photoX=1051.5+k, luma=round(float(lum[k]), 1)))
    return result, lower


def triangles(v, f):
    # UV seams duplicate positions. Use all three float32 positions to label
    # each face, independent of its vertex indices and corner ordering.
    keys = [row.tobytes() for row in v]
    for a, b, c in f:
        yield tuple(sorted((keys[a], keys[b], keys[c])))


def wing_keys():
    lookup = {}
    for part in specific(GRID[0]):
        if part.group == 1:
            v, f = part_mesh(part)
            # Match Panel in glb.py, casting before converting mm to metres.
            for key in triangles(v[:, :3].astype('<f4') / 1000, f):
                if key in lookup:
                    raise ValueError('Ambiguous front wing face')
                lookup[key] = part.name
    if WALL not in lookup.values():
        raise ValueError('Missing named W17 walls')
    return lookup


def read_geometry(blob, keys):
    """Use the GLB for all intersections. Source triangles supply labels only."""
    doc, views = decode(blob)
    if (doc['asset']['extras'] != dict(atelierSeries='track', code='W17')
            or doc['nodes'] != [dict(mesh=i, name=m['name']) for i, m in enumerate(doc['meshes'])]
            or doc['scenes'][doc['scene']]['nodes'] != list(range(len(doc['nodes'])))):
        raise ValueError('Expected a complete, untransformed W17 assembly')

    def read(i):
        a = doc['accessors'][i]
        if a.get('byteOffset', 0) or 'sparse' in a:
            raise ValueError('Unexpected packed accessor')
        dtype = {5126: '<f4', 5123: '<u2', 5125: '<u4'}[a['componentType']]
        return np.frombuffer(views[a['bufferView']], dtype).reshape(-1, 3)

    vertices, faces, owners = [], [], []
    offset = 0
    for mesh in doc['meshes']:
        for p in mesh['primitives']:
            v = read(p['attributes']['POSITION'])
            f = read(p['indices'])
            names = np.full(len(f), mesh['name'], dtype=object)
            if mesh['name'] == 'Front wing':
                for i, key in enumerate(triangles(v, f)):
                    names[i] = keys.pop(key)
            # Conservative screen-space rejection. All GLB vertices are in
            # front of this camera. Never cull a possible foreground occluder.
            if v[:, 0].min() <= -FRONT[0]:
                raise ValueError('Geometry behind the registration camera')
            xy = frontal(v.astype(float)*1000, FRONT)[f]
            x, y = xy[:, :, 0], xy[:, :, 1]
            mask = ((y.min(1) <= Y1) & (y.max(1) >= Y0)
                    & (x.min(1) <= X1) & (x.max(1) >= -X1)
                    & ((x.max(1) >= X0) | (x.min(1) <= -X0)))
            if np.any((names == WALL) & ~mask):
                raise ValueError('Wall exceeds the inspection window')
            if not mask.any():
                continue
            indices, inverse = np.unique(f[mask], return_inverse=True)
            vertices.append(v[indices])
            faces.append(inverse.reshape(-1, 3).astype('i')+offset)
            owners.append(names[mask])
            offset += len(indices)
    if keys:
        raise ValueError('GLB front wing topology differs from the named source')
    return np.vstack(vertices), np.vstack(faces), np.concatenate(owners)


def rays(scene, sx, sy):
    """Inverse of frontal() with lateral offsets relative to the frame centre."""
    d, h, centre, span = FRONT
    length = head_on(FRONT)[2]
    forward = np.array([d+FRONT_X, centre-h, 0.])/length
    right = np.array([0., 0., 1.])
    down = np.cross(forward, right)
    x, y = np.broadcast_arrays(sx, sy)
    points = np.column_stack((x.ravel(), y.ravel()-375.))
    direction = forward + points @ np.stack((right, down)) * (span/(1200*length))
    start = np.broadcast_to(np.array([-d, h, 0.], 'f'), direction.shape).copy()
    return scene.run(start, direction.astype('f')).reshape(x.shape)


def scan(v, f, owners):
    wall = owners == WALL
    full, wall_scene = EmbreeScene(), EmbreeScene()
    meshes = TriangleMesh(full, v, f), TriangleMesh(wall_scene, v, f[wall])
    # Farthest outboard pixel first. Compare exactly the same rays in the
    # installed assembly and isolated wall, including gaps between surfaces.
    x = np.arange(X1-DX/2, X0, -DX)
    y = np.arange(Y0, Y1, DY)
    profiles = np.full((2, len(y), 2), np.nan)
    outer_hit = np.full((len(y), 2), -1, 'i')
    signs = np.array([-1, 1])
    for i in range(0, len(y), 12):
        sl = slice(i, i+12)
        xx, yy = signs[:, None]*x, y[sl, None, None]
        hit = rays(full, xx, yy)
        visible = (hit >= 0) & wall[hit]
        alone = rays(wall_scene, xx, yy) >= 0
        outer_hit[sl] = np.take_along_axis(hit, alone.argmax(-1)[..., None], -1)[..., 0]
        for target, mask in zip(profiles, (visible, alone)):
            target[sl] = np.where(mask.any(-1), x[mask.argmax(-1)], np.nan)
    uv = frontal(v[np.unique(f[wall])].astype(float)*1000, FRONT)
    peaks, occlusions = [], []
    for j, sign in enumerate(signs):
        visible, isolated = profiles[:, :, j]
        hidden = np.flatnonzero(np.isfinite(isolated) & (~np.isfinite(visible) | (isolated > visible)))
        for i in hidden:
            face = outer_hit[i, j]
            if face < 0 or wall[face]:
                raise ValueError('Inconsistent visibility at the outermost sample')
            amount = None if np.isnan(visible[i]) else float(isolated[i]-visible[i])
            occlusions.append(dict(side=SIDES[j], y=float(y[i]), foreground=owners[face],
                                   fullyHidden=amount is None, hiddenPx=amount))
        u, row = uv[(sign*uv[:, 0]).argmax()]
        # The exact tangent can be numerically ambiguous. Probe just inside.
        probe = u-sign*.01
        face = rays(full, probe, row).item()
        if rays(wall_scene, probe, row).item() < 0:
            raise ValueError('Failed to bracket the projected tangent')
        peaks.append(dict(side=SIDES[j], fullExtentPx=round(float(abs(u)), 4),
                          y=round(float(row), 4), probeX=round(float(600+probe), 4),
                          wallFirst=bool(face >= 0 and wall[face]),
                          sampledVisibleExtentPx=float(np.nanmax(profiles[0, :, j]))))
    assert all(m is not None for m in meshes)
    return y, profiles, peaks, occlusions


def measure(marks, lower, y, profiles):
    visible, isolated = profiles
    for row in marks:
        i = int(np.searchsorted(y, row['y']))
        if row['y'] != y[i] or not np.isfinite(profiles[:, i]).all():
            raise ValueError('Missing a model edge at a selected highlight')
        projected = 600 + np.array([-1, 1])*visible[i]
        row.update(visibleX=projected.tolist(), hiddenPx=(isolated[i]-visible[i]).tolist(),
                   deltaX=(projected-row['photoX']).tolist(),
                   halfSpanDeltaPx=float((np.ptp(projected)-np.ptp(row['photoX']))/2))
    for row in lower:
        i = int(np.searchsorted(y, row['y']))
        x = float(600+visible[i, 1])
        row.update(visibleX=x, deltaX=x-row['photoX'], hiddenPx=float(isolated[i, 1]-visible[i, 1]))
    errors = np.array([r['deltaX'] for r in marks])
    half = np.array([r['halfSpanDeltaPx'] for r in marks])
    return dict(rows=len(marks), count=int(errors.size),
                meanAbsPx=round(float(abs(errors).mean()), 3),
                maxAbsPx=round(float(abs(errors).max()), 3),
                sideMeanAbsPx=abs(errors).mean(0).round(3).tolist(),
                sideBiasX=errors.mean(0).round(3).tolist(),
                pairCentreBiasPx=round(float(errors.mean()), 3),
                halfSpanMeanAbsPx=round(float(abs(half).mean()), 3),
                maxHiddenOnMarksPx=float(np.max([r['hiddenPx'] for r in marks])),
                maxHiddenOnScanPx=float(np.nanmax(isolated-visible)),
                fullyHiddenScanlines=int(np.sum(np.isfinite(isolated) & np.isnan(visible))))


def check(track, source):
    if not TRACK or GRID[0].id != 'mercedes':
        raise ValueError('Set ATELIER_SERIES=track for W17')
    rig = json.loads((track/'Checks/W17-Registration.json').read_bytes())['front']
    ref = sha256(source.read_bytes()).hexdigest()
    if ref != rig['referenceSHA256'] or tuple(rig['selected']['pose']) != FRONT:
        raise ValueError('The registered photograph or camera changed')
    with Image.open(source) as photo:
        if photo.size != (1200, 750):
            raise ValueError('Expected the original frame')
        image = photo.convert('RGB')
    marks, lower = photo_marks(image)
    keys = wing_keys()
    with (track/'GLB/W17.glb').open('rb') as fp, mmap(fp.fileno(), 0, access=ACCESS_READ) as blob:
        digest = sha256(blob).hexdigest()
        v, f, owners = read_geometry(blob, keys)
    y, profiles, peaks, occlusions = scan(v, f, owners)
    original = next(m for m in rig['selected']['measurements']
                    if m['part'] == 'plate' and m['edge'] == 'right')
    if any(abs(p['fullExtentPx']-original['projected']) > .002 for p in peaks):
        raise ValueError('Registration no longer describes this GLB')
    result = dict(code='W17', referenceSHA256=ref, glbSHA256=digest,
                  pose=list(FRONT), frame=list(image.size), originalEnvelope=original,
                  wallFaces=int((owners == WALL).sum()), testedFaces=len(f), peaks=peaks,
                  scan=dict(halfWidthRange=[X0, X1], heightRange=[Y0, Y1], dx=DX, dy=DY),
                  coordinates='Pixel centres at i+0.5. Arrays in image-left, image-right order. '
                              'deltaX = first-hit wall x minus photograph x. No refit.',
                  scope='Hand-marked highlight centres, checked on five rows. Reflections are '
                        'a proxy for the edge. This view informed the model. '
                        'Half-span removes common horizontal offset by construction. '
                        'The old half-width mark has no row and is retained separately.',
                  summary=measure(marks, lower, y, profiles), measurements=marks,
                  unpairedRight=dict(method='Lower return, x=1051..1079, y=550..585 step 5. '
                                            'Strongest interior column, five-row mean luma >=70. '
                                            'Excluded from paired metrics.', measurements=lower),
                  occlusions=occlusions)
    return result, image, y, profiles[0]


def plate(data, frame, rows, edges):
    """Two unflipped photograph windows with a common vertical scale."""
    paper = Image.new('RGB', (1440, 1160), '#121619')
    pen = ImageDraw.Draw(paper)
    white, muted, mint, gold = '#f4f6f8', '#afbdc5', '#56e8cc', '#ffb46e'
    grid = '#354048'
    left, right, graph, top = 44, 480, 916, 166
    scale = 3
    marks, summary = data['measurements'], data['summary']
    lower = data['unpairedRight']['measurements']

    @lru_cache(None)
    def font(size, bold):
        return ImageFont.truetype('msyhbd.ttc' if bold else 'msyh.ttc', size)

    def label(x, y, text, size=19, color=white, bold=False, anchor='lm'):
        pen.text((x, y), text, font=font(size, bold), fill=color, anchor=anchor)

    def dot(x, y, color, r=5):
        pen.ellipse((x-r, y-r, x+r, y+r), outline=color, width=2)

    def ordinate(y):
        return round(top+scale*(y-Y0))

    label(left, 42, 'W17    /    前翼端板可见轮廓', 33, bold=True)
    label(1396, 43, 'ATELIER     /     TRACK      •      1200 × 750      /      固定正视机位', 18, muted, anchor='rm')
    dot(left+5, 93, gold)
    label(left+26, 93, '照片高光中心', 19, gold)
    pen.line((249, 93, 278, 93), fill=mint, width=3)
    label(290, 93, 'GLB 全车首层命中的端板外缘', 19, mint)
    label(1396, 93, '原图等比放大 3 倍，左右均保留原始位置', 18, muted, anchor='rm')
    for j, (base, x0, side) in enumerate(((left, 100, '画面左侧'), (right, 964, '画面右侧'))):
        label(base, 140, side, 20, bold=True)
        crop = frame.crop((x0, Y0, x0+136, Y1))
        paper.paste(crop.resize((408, (Y1-Y0)*scale), Image.Resampling.NEAREST), (base, top))
        path = []
        for y, distance in zip(rows, edges[:, j]):
            if np.isfinite(distance):
                x = 600+(-1 if j == 0 else 1)*distance
                path.append((round(base+scale*(x-x0)), ordinate(y)))
            elif path:
                pen.line(path, fill=mint, width=3)
                path = []
        if path:
            pen.line(path, fill=mint, width=3)
        for mark in marks:
            dot(round(base+scale*(mark['photoX'][j]-x0)), ordinate(mark['y']), gold, 6)
        if j == 1:
            for mark in lower:
                x, y = round(base+scale*(mark['photoX']-x0)), ordinate(mark['y'])
                pen.rectangle((x-5, y-5, x+5, y+5), outline=gold, width=2)
        peak = data['peaks'][j]
        x, y = round(base+scale*(peak['probeX']-x0)), ordinate(peak['y'])
        pen.line((x-8, y, x+8, y), fill=white, width=3)
        label(base+(146 if j == 0 else 262), y, 'y  {:.1f}'.format(peak['y']), 16,
              white, anchor='lm' if j == 0 else 'rm')

    label(graph, 140, '配对点横向偏差    /    模型 x − 照片 x    (px)', 20, bold=True)
    pen.rectangle((graph, top, 1396, ordinate(Y1)-1), fill='#1b2227')
    colors = ('#9dbaff', '#f1cb91')
    for j, title in enumerate(('画面左侧', '画面右侧')):
        x = graph+35+j*155
        pen.line((x, 193, x+22, 193), fill=colors[j], width=3)
        label(x+32, 193, title, 17, colors[j])

    def abscissa(dx):
        return round(1365+dx*46)

    label(graph+34, 232, 'y', 16, muted)
    for err in range(-8, 1, 2):
        x = abscissa(err)
        label(x, 232, str(err), 16, muted, anchor='mm')
        pen.line((x, 252, x, 692), fill=grid if err else muted, width=1)
    for mark in marks:
        y = ordinate(mark['y'])
        label(graph+65, y, str(mark['y']), 15, muted, anchor='rm')
        pen.line((1000, y, 1364, y), fill=grid)
    for j, color in enumerate(colors):
        points = [(abscissa(m['deltaX'][j]), ordinate(m['y'])) for m in marks]
        pen.line(points, fill=color, width=2)
        for x, y in points:
            pen.ellipse((x-4, y-4, x+4, y+4), fill=color)
    label(graph+27, 735, '左右两侧的平均横向偏差', 18, muted)
    for j, value in enumerate(summary['sideBiasX']):
        label(graph+27+j*225, 782, f'{value:+.2f} px', 27, colors[j], True)
    label(graph+27, 831, '负值表示模型边缘偏向画面左侧。', 17, muted)
    for x, title, key in ((left, '15 对高光点的平均绝对偏差', 'meanAbsPx'),
                          (right, '配对点最大绝对偏差', 'maxAbsPx'),
                          (graph, '左右半宽平均绝对偏差', 'halfSpanMeanAbsPx')):
        label(x, 900, title, 18, muted)
        label(x, 942, '{:.2f} px'.format(summary[key]), 31, white, True)
    pen.line((left, 987, 1396, 987), fill=grid)
    peak = data['peaks'][0]
    label(left, 1025, '两侧最宽处距中心 {:.2f} px。白色短线内侧 0.01 px 的射线均先命中端板。原 435 px 标记未指定高度。'.format(
        peak['fullExtentPx']), 20)
    label(left, 1071, '右下方框为单侧补测点，未计入配对误差。最下方 y = {:.1f} 处的横向偏差为 {:+.2f} px。'.format(
        lower[-1]['y'], lower[-1]['deltaX']), 19, gold)
    label(left, 1117, '实拍高光近似代表端板外缘。左下暗区难以辨认。半宽取两侧间距的一半，会抵消共同的水平偏移。', 18, muted)
    return paper


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('track', type=Path)
    parser.add_argument('source', type=Path)
    parser.add_argument('--audit', type=Path, metavar='PRIVATE_DIRECTORY', help='Save the private W17-Visible pair')
    opts = parser.parse_args()
    data, frame, rows, edges = check(opts.track, opts.source)
    print(data['summary'], data['peaks'], data['unpairedRight']['measurements'])
    if opts.audit:
        if not all(p['wallFirst'] for p in data['peaks']):
            raise ValueError('Revisit the tangent annotation for this model')
        sheet = plate(data, frame, rows, edges)
        root = opts.audit.resolve(strict=True)
        if not root.is_dir() or root.is_relative_to(opts.track.resolve()):
            raise ValueError('Choose a private directory outside the public Track tree')
        path = root/'W17-Visible.webp'
        if path.is_symlink() or path.with_suffix('.json').is_symlink():
            raise ValueError('Refusing linked diagnostic destination')
        sheet.save(path, lossless=True, method=4)
        data['webpSHA256'] = sha256(path.read_bytes()).hexdigest()
        path.with_suffix('.json').write_text(json.dumps(data, indent=2, allow_nan=False)+'\n',
                                               encoding='utf-8')
        print(path)
