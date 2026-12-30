"""AMR26 horn and endplate checks in native photograph pixels.

The full-car cameras stay fixed. A single translation per photo registers
the unmodified T-camera housing, independently of the parts being tested.
Subtract that translation from projected pixels to compare with the picks.
Even/odd splits test interpolation between manual edge readings. The top
and frontal views check the oblique and side profiles in other directions.
"""
from pathlib import Path

import numpy as np

from forebody_amr_flags import CODE, HORNS, IDS, LIP, TABS
from forebody_wall_fit import digest, read
from geometry import sample
from track_projection import project


_CAMERA = 211
# The first 3:2 crop includes the entire 1484,314 to 2084,770 area.
_VIEWS = (
    ('bahrain-01-aston_martin.webp',
     '59aed38e5ca37e8f2220a235ad764b05ffb20b825dee74cbb0bb55f7f19875fd',
     (1442,314,2126,770), (1682,395,1885,434), 'Track/Checks/AMR26-Vents.json opposite'),
    ('gp-aston_martin-7.webp',
     '6183e261c661afe38f2f3056f00ef3c9d8a64842a5c27422cb40c54688f7c902',
     (1260,932,1848,1324), (1456,987,1556,1018), 'AMR26-RoofStudy.json Alternate'),
    ('bahrain-16-aston_martin.webp',
     'c124235409f0d7f97a5845eb7164320562a9abca67574f08fed4be35145c0816',
     (904,510,1354,810), (1081,600,1163,696), 'support_views.json aston_martin at 2700 px'),
    ('gp-aston_martin-4.webp',
     '91595ae1468e0a6e8da01bb577f029e1f5b0f81844c53ab4984a0b322a9e56a0',
     (1360,112,2080,592), (1551.5,192,1866.5,253), 'AMR26-RoofStudy.json Primary'),
)
# Freeze the opposite lens from the archived Track survey. The Forebody
# workspace can then be checked without loading the separate Track scene.
_OPPOSITE = [-25.211221265, 12.372302138, -4.299363794, 156.369401893,
             .680963447, 1753.260401079, 928.935223624]


# Full-size source pixels. Follow the visible contour, skipping the white
# sponsor lettering and the overlapping cowl when they hide a lower edge.
_NEAR = (
    (1874.8,475), (1880,470.7), (1885,468), (1890,465), (1900,460),
    (1905,457), (1910,455), (1915,452), (1920,450), (1925,447),
    (1932,444), (1943,439.5), (1944.5,446), (1944.5,455), (1945.5,470),
    (1945.5,478), (1945.5,487), (1945,494), (1945,497), (1944,501),
    (1936,508), (1928,513), (1920,518), (1912,524), (1904,528),
    (1896,531), (1888,534), (1879,536), (1873,511), (1873,507),
    (1872,503), (1872,499), (1872,495), (1872,487), (1872,483),
)
_FAR = (
    (1674,482), (1679,474), (1684,470), (1693,464), (1702,458),
    (1710,452), (1719,446), (1728,440), (1736,434.5), (1737,440),
    (1738,446), (1739,452), (1739.5,458), (1740,464), (1741,476),
    (1741,483), (1741,488), (1676,512), (1675,506), (1673,500),
    (1673,494),
)
_SIDE = (
    (1414.5,1084), (1414.5,1078), (1414.5,1074), (1414.5,1070),
    (1414.5,1064), (1414.5,1058), (1414.5,1050), (1417,1047.4),
    (1429,1047.8), (1437,1047.8), (1445,1047.8), (1453,1048),
    (1544,1056), (1544,1062), (1544,1068), (1542.9,1072), (1542,1078),
    (1542,1084), (1541,1092), (1541,1096),
)
_HIGH = (
    (1034,740), (1042,739), (1054,738), (1065,737), (1080,736),
    (1099,734), (1118,732), (1132,732), (1139,732), (1146,733),
    (1154,736), (1153,761), (1144,764), (1130,766), (1117,767),
    (1100,769), (1083,770), (1068,770), (1052,770), (1044,770),
    (1039,767), (1037,759), (1035,752), (1034,745),
)
_LEFT = (
    (1535,324), (1524,334), (1519,342), (1517,350), (1516,360),
    (1516,370), (1516,382), (1517,398), (1518,406), (1518,414),
    (1519,422), (1521,430), (1524,438),
)
_RIGHT = (
    (1894,313), (1905,305), (1915,302), (1927,299), (1927,322),
    (1929,334), (1931,353), (1932,385), (1932,403), (1929,410),
    (1921,422), (1910,431),
)
_BENDS = (
    ((1531,446), (1540,452), (1553,462), (1562,464), (1570,465)),
    ((1901,440), (1890,449), (1876,455), (1862,457), (1854,457)),
)
_REGIONS = (
    (('near', 267, _NEAR), ('far', 265, _FAR)),
    (('profile', 265, _SIDE),),
    (('top', 265, _HIGH),),
    (('left', 265, _LEFT), ('right', 267, _RIGHT),
     ('leftBend', 264, _BENDS[0]), ('rightBend', 266, _BENDS[1])),
)


def envelope(grid, by_row):
    # Project the strip edges and its diagonals. The extremes at each vertex
    # column (or row in the frontal view) retain the curve of the foot.
    if by_row:
        grid = grid[:, :, ::-1]
    low, high = grid[:-1], grid[1:]
    a = np.concatenate([s.reshape(-1, 2) for s in (grid, low, low)])
    b = np.concatenate([s.reshape(-1, 2) for s in
                        (np.roll(grid, -1, 1), high, np.roll(high, -1, 1))])
    x = np.unique(grid[:, :, 0])
    left, right = np.minimum(a[:, 0], b[:, 0]), np.maximum(a[:, 0], b[:, 0])
    k, j = np.nonzero((left < right) & (x[:, None] >= left) & (x[:, None] <= right))
    u = (x[k] - a[j, 0]) / (b[j, 0] - a[j, 0])
    y = a[j, 1] + u * (b[j, 1] - a[j, 1])
    lower, upper = np.full(len(x), np.inf), np.full(len(x), -np.inf)
    np.minimum.at(lower, k, y)
    np.maximum.at(upper, k, y)
    assert np.isfinite(lower).all() and np.isfinite(upper).all()
    line = np.vstack((np.c_[x, lower], np.c_[x, upper][::-1]))
    line = line[np.any(line != np.roll(line, -1, axis=0), axis=1)]
    return line[:, ::-1] if by_row else line


def nearest(poly, points):
    delta = np.roll(poly, -1, axis=0) - poly
    t = ((points[:, None] - poly) * delta).sum(2) / (delta * delta).sum(1)
    q = poly + delta * np.clip(t, 0., 1.)[:, :, None]
    dist = np.linalg.norm(q - points[:, None], axis=2)
    k = np.arange(len(points)), dist.argmin(1)
    return dist[k], q[k]


def compare(parts, row, regions, frontal=False):
    raw, local, detail = [], [], {}
    for name, i, picks in regions:
        grid = sample(parts[i])[0]
        uv = project(row['lens'], grid.reshape(-1, 3)).reshape(*grid.shape[:-1], 2)
        poly = envelope(uv, frontal and i in TABS)
        points = np.array(picks, float)
        dr, _ = nearest(poly, points)
        dl, feet = nearest(poly - row['translation'], points)
        local.append(dl)
        raw.append(dr)
        detail[name] = dict(part=i, points=feet.round(4).tolist(), errors=dl.round(4).tolist(),
                            meanPx=float(dl.mean()), maxPx=float(dl.max()),
                            holdoutPx=float(dl[1::2].mean()), rawMeanPx=float(dr.mean()))
    d = np.concatenate(local)
    return dict(regions=detail, count=len(d), meanPx=float(d.mean()), maxPx=float(d.max()),
                fitPx=float(np.concatenate([g[::2] for g in local]).mean()),
                holdoutPx=float(np.concatenate([g[1::2] for g in local]).mean()),
                rawMeanPx=float(np.concatenate(raw).mean()),
                rawHoldoutPx=float(np.concatenate([g[1::2] for g in raw]).mean()))


def cameras(parts, work):
    assert parts[_CAMERA].name == 'Onboard camera'
    head = sample(parts[_CAMERA])[0].reshape(-1, 3)
    shots = read(work / 'checks' / (CODE + '-RoofStudy.json'))['shots']
    side, front = [shots[k]['setup'] for k in ('Alternate', 'Primary')]
    for shot, index in ((side, 1), (front, 3)):
        assert (shot['file'], shot['sha256']) == _VIEWS[index][:2]
    support, = [v for v in read(Path(__file__).with_name('support_views.json'))
                if v['file'] == _VIEWS[2][0]]
    high = np.array(support['lens'], float)
    high[4:] *= 2700. / support['frame'][0]
    lenses = (_OPPOSITE, side['lens'], high.tolist(), front['lens'])
    for lens, (file, sha, rect, head_box, source) in zip(lenses, _VIEWS, strict=True):
        assert digest(work.parent / 'shared' / 'reference' / file) == sha
        l, t, r, b = rect
        assert (r - l) * 2 == (b - t) * 3
        uv = project(lens, head)
        lo, hi = uv.min(0), uv.max(0)
        shift = .5 * (lo + hi - head_box[:2] - head_box[2:])
        yield dict(file=file, sha256=sha, rect=list(rect), absoluteRect=list(rect), offset=0,
                   lens=lens, lensSource=source, translation=shift.tolist(),
                   registration='Project at full-car lens, subtract T-camera midpoint shift in px',
                   cameraPart=_CAMERA, cameraPicked=list(head_box), cameraProjected=np.r_[lo, hi].tolist())


def assess(old, new, work):
    for k in (LIP, _CAMERA):
        assert np.array_equal(old[k].data[0], new[k].data[0])
    for k in IDS:
        assert old[k].data[0].shape == new[k].data[0].shape
        assert old[k].data[1:] == new[k].data[1:]
    for i, j in (HORNS, TABS):
        a, b = (sample(new[k])[0] for k in (i, j))
        assert np.allclose(a, b * [1., 1., -1.], rtol=0., atol=1.e-7)
    rows = []
    for i, (row, groups) in enumerate(zip(cameras(old, Path(work)), _REGIONS, strict=True)):
        row.update(scored=True, holdout='odd indices within each region',
                   view=('oblique', 'side', 'high', 'front')[i],
                   picked={k: [list(p) for p in picks] for k, _, picks in groups},
                   before=compare(old, row, groups, i == 3),
                   after=compare(new, row, groups, i == 3))
        before, after = row['before'], row['after']
        metrics = ('meanPx', 'holdoutPx', 'fitPx', 'maxPx', 'rawMeanPx', 'rawHoldoutPx')
        for key in metrics:
            assert after[key] < before[key], (row['file'], key, before[key], after[key])
            row[key] = after[key]
        for name, region in after['regions'].items():
            for key in ('meanPx', 'holdoutPx', 'maxPx'):
                previous = before['regions'][name][key]
                assert region[key] < previous, (row['file'], name, key, previous, region[key])
        if i == 3:
            row['restriction'] = ('Lower bends remain high in this view. The horn seats on the '
                                  'roll-hoop intake retain their stock cross-sections and positions. '
                                  'Without local registration the right plate and both lower '
                                  'bends have larger errors, reported separately in rawMeanPx.')
        rows.append(row)
    return rows
