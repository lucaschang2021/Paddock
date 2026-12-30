"""Native-pixel checks for the VCARB-03 induction return.

On the painted car the yellow strip starts at ring 10. Ring 15 is the
machined liner boundary and 17 is the leading rim. Use the painted edge
for the photograph and retain the earlier ring-17 width test separately.
No camera is solved here. The only translation is the old painted crown
minus the registered photograph crown, identical for both generations.
"""
import numpy as np
from PIL import Image

from forebody_opening_survey import TRACKS, inspect
from forebody_vc_radius import CODE, LIP
from forebody_wall_fit import digest, read
from geometry import axial, periodic, sample
from sculpt import part_mesh
from track_projection import project


# (register, view, visible outside, guide columns, guide rows, unused
# columns, unused rows, window x/y for the circular fit). Offsets from the
# signed crown. Both sides are picked. Stop above the halo in every view.
VIEWS = (
    ('Induction', 'Primary', -1, range(83, 136, 4), range(7, 74, 6),
     (84, 88, 92, 96, 102, 106, 112, 116, 122, 126, 132),
     (9, 12, 18, 24, 27, 33, 39, 42, 48, 54, 57, 63, 69), (106, 31)),
    ('Roof', 'Alternate', 1, range(75, 124, 4), range(8, 69, 6),
     (68, 72, 76, 84, 88, 92, 96, 102, 106, 112, 116, 122),
     (9, 12, 18, 24, 27, 33, 39, 42, 48, 54, 57, 63, 69), (99, 31)),
    ('Induction', 'Alternate', -1, range(42, 69, 4), range(5, 36, 6),
     (39, 43, 47, 51, 53, 57, 61, 63, 67),
     (7, 12, 15, 18, 21, 27, 33, 36), (57, 18)),
)

METRIC = ('Native px. meanPx is the mean shortest distance from the photographed '
          'dark opening to the projected ring-10 segments. holdoutPx uses only '
          'reserved columns and rows. thicknessPx is absolute width error on '
          'the unobstructed side. rawMeanPx retains the full wheel camera drift. '
          'Surface radii use maximum signed transverse curvature in the upper '
          'quarter of each ring. Apparent photo radii are in pixels.')


def crossing(series, threshold, rising=False, start=0):
    """First crossing, linear between pixel centres on the source scanline."""
    above = series >= threshold
    hits = (above[1:] & ~above[:-1]) if rising else (above[:-1] & ~above[1:])
    i = start + int(np.flatnonzero(hits[start:])[0])
    return i + .5 + (threshold-series[i]) / (series[i+1]-series[i])


def measure(path, crown, view, rect):
    x, y = crown
    _, _, side, gx, gy, hx, hy, _ = view
    assert set(gx).isdisjoint(hx) and set(gy).isdisjoint(hy)
    with Image.open(path) as image:
        a, b, c, d = rect
        assert 0 <= a < c <= image.width and 0 <= b < d <= image.height
        assert (c-a)*2 == (d-b)*3
        crop = image.crop((x-200, y-6, x+200, y+82)).convert('RGB')
    red, _, blue = np.asarray(crop, float).transpose(2, 0, 1)
    points, rows, outer, reserved, columns = [], [], [], [], []
    for hold, xs, ys in ((False, gx, gy), (True, hx, hy)):
        for dx in xs:
            for sign in (-1, 1):
                col = 200+dx if sign > 0 else 199-dx
                v = crossing(red[:31, col], 115.) - 6
                points.append((x+sign*(dx+.5), y+v))
                reserved.append(hold)
                columns.append(True)
        for dy in ys:
            rows.append(y+dy+.5)
            for sign in (-1, 1):
                ray = slice(200, None) if sign > 0 else slice(199, None, -1)
                r, b = red[dy+6, ray], blue[dy+6, ray]
                edge = crossing(r, 115., rising=True, start=20)
                points.append((x+sign*edge, rows[-1]))
                reserved.append(hold)
                columns.append(False)
                if sign == side:
                    # Red alone also selects the warm track behind the body.
                    ext = crossing(r-b, 90., start=int(edge)+1)
                    assert edge < ext < edge+32.
                    outer.append(x+side*ext)
    return tuple(map(np.asarray, (points, rows, outer, reserved, columns)))


def distance(points, ring):
    direction = np.roll(ring, -1, axis=0)-ring
    offsets = points[:, None]-ring
    t = np.sum(offsets*direction, axis=2)/np.sum(direction**2, axis=1)
    residual = offsets-np.clip(t, 0., 1.)[:, :, None]*direction
    return np.linalg.norm(residual, axis=2).min(1)


def side_edge(segments, rows, side):
    a, b = segments.transpose(1, 0, 2)
    result = []
    for y in rows:
        hit = (a[:, 1] > y) != (b[:, 1] > y)
        p, q = a[hit], b[hit]
        x = p[:, 0] + (y-p[:, 1])*(q[:, 0]-p[:, 0])/(q[:, 1]-p[:, 1])
        result.append(side*np.max(side*x))
    return np.array(result)


def radii(points, window):
    """Local apparent radii in the photograph plane, no physical scale inference."""
    left, bottom = window
    values = []
    for sign in (-1, 1):
        selected = (points[:, 0]*sign >= left) & (points[:, 1] <= bottom)
        x, y = points[selected].T
        assert len(x) >= 5
        a, b, c = np.linalg.lstsq(np.c_[2*x, 2*y, np.ones(len(x))], x*x+y*y, rcond=None)[0]
        values.append(np.sqrt(a*a + b*b + c))
    return np.asarray(values)


def continuity(values):
    # At three samples per cubic span these are exact one-sided derivatives.
    p = values[3:-3:3]
    first, second = [], []
    for side in (-1, 1):
        indices = np.arange(3, len(values)-3, 3)
        a, b, c = (values[indices+side*i] for i in (1, 2, 3))
        first.append(side*(-11*p+18*a-9*b+2*c)*.5)
        second.append((2*p-5*a+4*b-c)*9)
    return [float(np.linalg.norm(x-y, axis=-1).max()) for x, y in (first, second)]


def shape(piece):
    net = piece.data[0]
    a, da = axial(12, 15)
    b, db = periodic(24, 30)
    rings = (a @ net.reshape(12, -1)).reshape(-1, 24, 3)
    # Periodic uniform cubic second derivative is a linear blend of
    # consecutive second differences. No finite-difference radius estimate.
    j = np.arange(181)
    u = (j % 30)[:, None]/30.
    k = j//30
    delta = np.roll(rings, 1, axis=1)+np.roll(rings, -1, axis=1)-2*rings
    d2 = (1.-u)*delta[:, k]+u*delta[:, k+1]
    du = db[:181] @ rings
    dv = b[:181] @ (da @ net.reshape(12, -1)).reshape(-1, 24, 3)
    planar = (du[:, :, 2]*d2[:, :, 1]-du[:, :, 1]*d2[:, :, 2])
    planar /= np.linalg.norm(du[:, :, 1:], axis=2)**3
    jac = np.linalg.norm(np.cross(du, dv), axis=2)
    # Include the periodic seam and every interior axial knot. Jacobians
    # below cover the right upper quarter, mirrored in the other half.
    tv = np.moveaxis(b[::10] @ rings, 1, 0)
    seam = np.concatenate((tv[-3:], tv, tv[:4]))
    jumps = np.maximum(continuity(seam), continuity(rings[::5]))
    assert max(jumps) < 1.e-7 and jac.min() > 0.
    return dict(maxC1Jump=float(jumps[0]), maxC2Jump=float(jumps[1]),
                minJacobian=float(jac.min()), minSignedCurvature=float(planar[15:76].min()),
                minCornerRadiusMM={str(i): float(1./planar[3*i].max()) for i in (10, 15, 17)})


def geometry(piece):
    vertices, faces = part_mesh(piece)
    tri_edges = faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    net = piece.data[0]
    poles = (axial(12, 5)[0][10] @ net.reshape(12, -1)).reshape(24, 3)
    return (sample(piece)[0], vertices[:, :3], tri_edges, periodic(24, 30)[0] @ poles,
            shape(piece))


def score(model, frame, lens, shift, view, picks):
    sampled, verts, edges, smooth, check = model
    _, _, crown, _ = frame
    side, window = view[2], view[-1]
    points, rows, outside, held, columns = picks
    raw = project(lens, sampled[10])
    local = raw-shift
    errors = distance(points, local)
    interior = side_edge(np.stack((local, np.roll(local, -1, axis=0)), axis=1), rows, side)
    exterior = side_edge((project(lens, verts)-shift)[edges], rows, side)
    near = ~columns & ((points[:, 0]-crown[0])*side > 0)
    assert np.array_equal(points[near, 1], rows)
    width = side*(exterior-interior)
    expected = side*(outside-points[near, 0])
    assert (width > 0.).all()
    curve = radii(project(lens, smooth)-shift-crown, window)
    leading = inspect(sampled, lens, frame, 17)
    return dict(meanPx=float(errors.mean()), maxPx=float(errors.max()),
                guidePx=float(errors[~held].mean()), holdoutPx=float(errors[held].mean()),
                columnPx=float(errors[columns].mean()), rowPx=float(errors[~columns].mean()),
                rawMeanPx=float(distance(points, raw).mean()), errors=errors.tolist(),
                thicknessPx=float(abs(width-expected).mean()), thickness=width.tolist(),
                outerEdgePx=float(abs(exterior-outside).mean()), radiusPx=curve.tolist(),
                radiusErrorPx=float(abs(curve-radii(points-crown, window)).mean()),
                leadingHalfWidthPx=leading['mean'], leadingHoldoutPx=leading['holdout'],
                leadingDrift=leading['drift'], surface=check)


def assess(old, new, work):
    models = [geometry(parts[LIP]) for parts in (old, new)]
    for i in (10, 15, 17):
        assert np.array_equal(models[0][0][i, 18], models[1][0][i, 18])
    assert models[1][-1]['minSignedCurvature'] > 0.
    for ring in ('10', '15', '17'):
        assert models[1][-1]['minCornerRadiusMM'][ring] > models[0][-1]['minCornerRadiusMM'][ring]
    records = []
    for view, frame in zip(VIEWS, TRACKS[CODE], strict=True):
        register, key, side = view[:3]
        name, width, crown, _ = frame
        source = read(work/'checks'/f'{CODE}-{register}Study.json')['shots'][key]['setup']
        photo = work.parent/'shared/reference'/name
        assert source['file'] == name and digest(photo) == source['sha256']
        lens = np.array(source['lens'], float)
        shift = project(lens, models[0][0][10])[18]-crown
        # Use the Induction crop, including its verification photograph.
        left = crown[0]-width//2+round((project(lens, models[0][0][17])[18, 0]-crown[0])/2)
        top = crown[1]-round(width*.22)
        rect = [left, top, left+width, top+width*2//3]
        picks = measure(photo, crown, view, rect)
        points, ys, outside, held, columns = picks
        before, after = [score(model, frame, lens, shift, view, picks) for model in models]
        for field in ('meanPx', 'maxPx', 'rawMeanPx', 'guidePx', 'holdoutPx',
                      'columnPx', 'rowPx', 'thicknessPx', 'radiusErrorPx',
                      'leadingHalfWidthPx', 'leadingHoldoutPx'):
            assert after[field] < before[field], (name, field, before[field], after[field])
        records.append(dict(file=name, sha256=source['sha256'], rect=rect, lens=lens.tolist(),
                            translation=shift.tolist(), crown=crown, metric=METRIC,
                            picked=points.tolist(), holdout=np.flatnonzero(held).tolist(),
                            columns=np.flatnonzero(columns).tolist(), outsideSide=side,
                            outside=np.c_[outside, ys].tolist(),
                            radiusPx=radii(points-crown, view[-1]).tolist(),
                            before=before, after=after))
    return records
