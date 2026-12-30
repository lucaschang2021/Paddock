"""Section the finished render mesh, track buffer and fitted CAD surface.

Axes in this module are x longitudinal, h above the ground and transverse
in millimetres. Distances increase from the foremost station of the skin.
We measure the outside envelope through all edges, never the wall gauge.
"""
import struct

import numpy as np


def envelope(points, faces, x):
    """Intersect triangle edges rather than selecting nearby mesh vertices."""
    assert points.shape[1] == faces.shape[1] == 3
    assert faces.min() >= 0 and faces.max() < len(points)
    assert np.isfinite(points).all()
    # Include a coplanar face via its adjoining edges or vertices. Axial
    # faces have no unique interpolation coefficient within this plane.
    tri = points[faces]
    rows = []
    for at in x:
        active = tri[(tri[:, :, 0].min(1) <= at) & (tri[:, :, 0].max(1) >= at)]
        assert len(active), at
        a = active.reshape(-1, 3)
        b = np.roll(active, -1, axis=1).reshape(-1, 3)
        cut = ((a[:, 0] < at) & (b[:, 0] > at)) | ((b[:, 0] < at) & (a[:, 0] > at))
        co = a[cut]
        delta = b[cut]-co
        ev = co+delta*((at-co[:, 0])/delta[:, 0])[:, None]
        p = np.vstack((ev, a[a[:, 0] == at]))
        assert len(p) > 3 and np.allclose(p[:, 0], at, rtol=0, atol=1.e-7)
        rows.append([p[:, 1].min(), p[:, 1].max(), np.ptp(p[:, 2])])
    return np.array(rows)


def mobile(path, code):
    from grid import GRID
    with path.open('rb') as stream:
        header = struct.unpack('<4I', stream.read(16))
        assert header == (0x50444631, 2, len(GRID)+1, 16)
        slot = [a.code.replace(' ', '-') for a in GRID].index(code)
        stream.seek(16*(2+slot))
        start, n, m, size = struct.unpack('<4I', stream.read(16))
        assert start % 16 == 0 and m % 3 == 0 and size in (2, 4)
        stream.seek(start)
        v = np.frombuffer(stream.read(16*n), '<i2').reshape(-1, 8)
        f = np.frombuffer(stream.read(m*size), '<u'+str(size)).reshape(-1, 3)
        assert len(v) == n and f.size == m and f.max() < n
    # The centre body is a single long run. Camera covers, intake liners
    # and inner caps have shorter bounds and must not bias the envelope.
    bounds = np.r_[0, np.flatnonzero(np.diff(v[:, 6]))+1, n]
    (i, j), = [(a, b) for a, b in zip(bounds, bounds[1:])
               if b-a > 1500 and v[a, 6] == 1 and
               v[a:b, 0].min() < -2500*8 and v[a:b, 0].max() > 1000*8]
    use = ((f >= i) & (f < j)).all(1)
    assert use.sum() > 8000
    return v[i:j, :3]/8., f[use].astype(np.int32)-int(i)


def design(root, code):
    from forebody_wall_fit import inputs, setup, read
    setup(root)
    from tip_pair_study import exterior
    from geometry import periodic
    from forebody_front_package import fingerprint

    checks = root/'Checks'
    source = read(checks/(code+'-Complete.json'))['nose']
    _, _, now, _ = inputs(root, code)
    net = now[0].data[0]
    tag = 'Wall' if code == 'A526' else 'Cap'
    item = read(checks/(code+'-'+tag+'.json'))['step']['items'][0]
    if 'wallNet' in source:
        from forebody_datum import nose, CODE
        assert code == CODE and fingerprint(net) == source['wallNet'] == item['net']
        item = read(checks/'A526-Datum.json')['items'][0]
        assert item['parent'] == source['wallNet']
        skin = nose(now[0])
        if 'chinFit' in source:
            from forebody_chin import profile
            assert item['net'] == source['datumNet'] == fingerprint(skin.data[0])
            item = read(checks/'A526-Chin.json')['items'][0]
            assert item['parent'] == source['datumNet']
            skin = profile(skin)
        net = skin.data[0]
    assert fingerprint(net) == source['net'] == item['net']
    assert item['part'] == 'Survival cell and nose'
    rows = item['sections']
    assert len(rows) == source['sections']
    distances = np.array([s['setback'] for s in rows]+[1450., 1700., 1900., 2100.])
    assert np.all(np.diff(distances) > 0)
    trace = np.unique(np.r_[np.linspace(.08, 20., 36), np.arange(21., 2101., 2.), distances])
    rings = exterior(net, trace)[0]
    contour = periodic(32, 8)[0] @ rings
    outline = np.column_stack((trace, contour[:, :, 1].min(1), contour[:, :, 1].max(1)))
    exact = periodic(32, 48)[0] @ rings[np.searchsorted(trace, distances)]
    values = np.column_stack((exact[:, :, 1].min(1), exact[:, :, 1].max(1),
                              np.ptp(exact[:, :, 2], axis=1)))
    delta = values[:len(rows)]
    assert np.max(abs(delta[:, 1]-delta[:, 0]-[s['new'] for s in rows])) < .002
    assert np.max(abs(delta[:, 2]-[s['width'] for s in rows])) < .002
    return net[:, 0, 0].min(), distances, values, outline

def compare(stations, cad, measured):
    # These residuals are between deliverables. They do not estimate
    # departures from the car in an oblique track photograph.
    d = measured-cad
    error = np.abs(np.column_stack((d, d[:, 1]-d[:, 0])))
    result = {}
    for i, key in enumerate(('lower', 'upper', 'span', 'depth')):
        peak = np.argmax(error[:, i])
        result[key] = dict(maxMM=float(error[peak, i]), p95MM=float(np.percentile(error[:, i], 95)),
                           setbackMM=float(stations[peak]))
    return result
