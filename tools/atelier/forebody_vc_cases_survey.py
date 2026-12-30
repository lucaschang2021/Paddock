"""VCARB-03 optional horizontal cases. All edge readings use native pixels.

The Bahrain oblique view resolves both ends. Its dark far underside is
reported on its own. The side strip resolves only the combined silhouette
of cover and case. It cannot establish the span or the equipment variant.
The two race photographs show no comparable lateral projection.
"""
import numpy as np
from PIL import Image

from forebody_vc_cases import CODE, IDS
from forebody_wall_fit import digest, read
from geometry import Assembly, sample
from grid import GRID
from track_fittings import roll_hoop_cover
from track_projection import project, side_lens
from track_root_check import bounds


# Scanline indices in the native files. The last red-channel crossing at
# the lower near edge avoids the narrow specular return at x=1658.
NEAR = (1624, 1625, 1630, 1631, 1636, 1637, 1642, 1643,
        1648, 1649, 1654, 1658, 1660, 1661, 1666, 1667)
FAR = (1381, 1383, 1387, 1389, 1393, 1395, 1399, 1403, 1405, 1407, 1411, 1412)
SIDE = tuple(range(509, 540))
SIDE_SHA = '177938c739288adfb9824caffacf376b45332df2e0db9e02b68be0fef0f2528d'
SIDE_RECT = (470, 2, 602, 90)
SIDE_DATUM = (572., 28.5)
# Horizontal slices across the exposed, curved edge of the near end.
END_ROWS = tuple(range(560, 590, 2))


def crossing(line, level, start, stop, rising=False, last=False):
    """Linearly interpolate between source pixel centres in a bounded strip."""
    v = line[start:stop]
    high = v >= level
    active = (~high[:-1] & high[1:]) if rising else (high[:-1] & ~high[1:])
    hits = np.flatnonzero(active)
    assert hits.size, (level, start, stop)
    i = int(hits[-1] if last else hits[0])
    return start+i+.5+(level-v[i])/(v[i+1]-v[i])


def edges(red, columns, top, bottom):
    return np.array([(crossing(red[:, x], *top), crossing(red[:, x], *bottom))
                     for x in columns]).T


def grid(part, camera):
    shell = sample(part)[0]
    return camera(shell.reshape(-1, 3)).reshape(*shell.shape[:2], 2)


def extent(grids):
    p = np.vstack([g.reshape(-1, 2) for g in grids])
    return np.stack([p.min(0), p.max(0)])


def check(raw, shift, columns, measured, offsets):
    x = np.asarray(columns, float)+.5
    local = [shell-shift for shell in raw]
    predicted = bounds(local, x)
    assert np.isfinite(predicted).all()
    original = bounds(raw, x)
    assert np.isfinite(original).all()
    errors = abs(predicted-measured)
    return dict(columns=x.tolist(), measured=measured.tolist(), projected=predicted.tolist(),
                rawProjected=original.tolist(), rawMeanPx=float(abs(original-measured).mean()),
                rawBounds=extent(raw).tolist(), bounds=extent(local).tolist(),
                trainMAE=float(errors[:, ::2].mean()), holdMAE=float(errors[:, 1::2].mean()),
                meanPx=float(errors.mean()), maximum=float(errors.max()),
                heightMAE=float(abs(np.ptp(predicted, axis=0)-np.ptp(measured, axis=0)).mean()),
                outwardOffsets=np.asarray(offsets).tolist())


def side_camera(work, lip):
    checks = work/'checks'
    trace, camera = checks/'WheelTrace.json', checks/'WheelCamera.json'
    info = read(trace)['cars'][CODE]
    cal = read(camera)
    assert cal['trace'] == digest(trace)
    assert info['file'] == 'test-2.jpg' and info['frame'] == [1200, 250] and info['offset'] == 250
    assert info['sha256'] == SIDE_SHA == digest(work.parent/'shared/reference'/info['file'])
    for wheel in ('front', 'rear'):
        info[wheel] = cal['cars'][CODE]['probes'][wheel]['fitted']
    car, = [c for c in GRID if c.code.replace(' ', '-') == CODE]
    uv, origin, back, scale = side_lens(car, info)
    crown = sample(lip)[0][17, 18] @ uv.T+origin
    shift = crown-SIDE_DATUM
    x, y, r, b = SIDE_RECT
    off = info['offset']
    return dict(file=info['file'], sha256=SIDE_SHA, rect=list(SIDE_RECT), present=True,
                absoluteRect=[x, y+off, r, b+off], offset=off, uv=uv.tolist(),
                origin=origin.tolist(), back=back.tolist(), scale=float(scale),
                front=info['front'], rear=info['rear'], wheelCamera=digest(camera),
                wheelTrace=cal['trace'], translation=shift.tolist(), lateralDatum=list(SIDE_DATUM),
                registration='Fitted wheel lens, leading lip at the upper edge of the aperture.',
                restriction='Only the side-cover silhouette is resolved. Span is from the oblique view.')


def perspective(source, work, lip, present):
    name = source['file']
    assert source['sha256'] == digest(work.parent/'shared/reference'/name)
    lens = source['lens']
    anchor = project(lens, sample(lip)[0][10])[18]
    shift = np.asarray(source['translation'], float)
    assert np.allclose(anchor-shift, source['crown'], atol=1.e-6, rtol=0.)
    return dict(file=name, sha256=source['sha256'], rect=source['rect'],
                absoluteRect=source['rect'], offset=0, lens=lens,
                present=present, translation=shift.tolist(), lateralDatum=(anchor-shift).tolist())


def survey(root, work, parts, lip):
    """Use the reviewed Radius lenses. The cases are never camera anchors."""
    prior = read(root/'Checks'/f'{CODE}-Radius.json')
    assert prior['code'] == CODE
    photos = {record['file']: record for record in prior['photos']}
    angle = perspective(photos['bahrain-08-rb.webp'], work, lip, True)
    race = perspective(photos['gp-rb-6.webp'], work, lip, False)
    side = side_camera(work, lip)
    path = work.parent/'shared/reference'
    with Image.open(path/angle['file']) as image:
        red = np.asarray(image.getchannel('R'), dtype=float)
    near_y = edges(red, NEAR, (175, 552, 573), (165, 577, 599, True, True))
    far_y = edges(red, FAR, (76, 554, 576, True), (30, 583, 591))
    tip_x = np.array([crossing(red[y], 145., 1663, 1686, True, True) for y in END_ROWS])
    # Record the uniform dark end and the narrow adjacent highlight. A
    # through-hole cannot be established from this single rim view.
    angle['endReading'] = dict(faceMedianR=float(np.median(red[567:581, 1662:1668])),
                               rimPeakR=float(red[560:565, 1659:1663].max()),
                               interpretation='Closed shadowed end with a rolled edge.')
    del red

    def oblique(points):
        return project(angle['lens'], points)

    shift = np.asarray(angle['translation'])
    far, near = [grid(parts[i], oblique) for i in IDS]
    cover = Assembly()
    roll_hoop_cover(cover)
    right = [grid(p, oblique) for p in cover.pieces[4:]]
    near_edge = extent([near])[1, 0]-shift[0]
    far_edge = extent([far])[0, 0]-shift[0]
    angle.update(check([near, *right], shift, NEAR, near_y, [near_edge-1679., far_edge-1378.5]))
    angle['far'] = check([far], shift, FAR, far_y, [far_edge-1378.5])
    angle['far']['restriction'] = 'The lower edge blends into the rear wing. Mid-transition estimate.'
    angle['coverOnlyX'] = [float(extent([grid(p, oblique) for p in cover.pieces[:4]])[0, 0]-shift[0]),
                           float(extent(right)[1, 0]-shift[0])]
    # Horizontal slices control the steep rear edge independently of the
    # upper/lower Y readings. Include the slight undercut below the tail.
    rows = np.array(END_ROWS, float)+.5
    tx = bounds([(near-shift)[:, :, ::-1]], rows)[1]
    assert np.isfinite(tx).all()
    angle['endReading'].update(rows=rows.tolist(), measured=tip_x.tolist(), projected=tx.tolist(),
                               meanPx=float(abs(tx-tip_x).mean()), maxPx=float(abs(tx-tip_x).max()))
    assert angle['endReading']['maxPx'] < 2. and angle['far']['maximum'] < 3.5
    race['restriction'] = 'Control view. No corresponding lateral extensions resolved.'
    race['ifFittedBounds'] = [extent([grid(parts[i], lambda p: project(race['lens'], p))
                                     -race['translation']]).tolist() for i in IDS]

    def elevation(points):
        return points @ np.asarray(side['uv']).T+side['origin']

    with Image.open(path/side['file']) as plate:
        cut = plate.crop((0, side['offset'], 1200, side['offset']+250))
        red = np.asarray(cut.getchannel('R'), dtype=float)
    sy = edges(red, SIDE, (104, 36, 46), (104, 46, 55, True))
    left = [grid(p, elevation) for p in cover.pieces[:4]]
    case = grid(parts[IDS[0]], elevation)
    local = np.asarray(side['translation'])
    complete = [case, *left]
    side.update(check(complete, local, SIDE, sy, [extent(complete)[1, 0]-local[0]-541.5]))
    side['coverOnlyBounds'] = (extent(left)-local).tolist()
    side['caseOnlyBounds'] = (extent([case])-local).tolist()
    side['observedTailX'] = 507.5
    side['coverTailOffsetPx'] = side['bounds'][0][0]-side['observedTailX']
    side['coverOnlyMeanPx'] = float(abs(bounds([g-local for g in left], np.array(SIDE)+.5)-sy).mean())
    side['absoluteColumnsY'] = (sy+side['offset']).tolist()

    for record in (angle, race, side):
        l, t, r, b = record['rect']
        assert (r-l)*2 == (b-t)*3
    for record in (angle, side):
        record['metric'] = ('Native pixels. Even and odd column indices are reported separately. '
                            'Includes the original side covers. The far underside is scored separately.')
        assert max(record['holdMAE'], record['trainMAE']) < 1.75
        assert record['maximum'] < 3.5 and record['heightMAE'] < 1.8
        assert max(map(abs, record['outwardOffsets'])) < 2.
    return [angle, race, side]
