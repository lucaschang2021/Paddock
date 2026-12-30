"""Close-range picks from the 2026 Bahrain photographs.

XY at 420 x 210 in a 204 x 102 native crop. Distances are converted
back to pixels of the supplied 1200-wide sheet. Each ray bisects the
visible vane (ignore reflections and the larger contact shadow).
No translation, fit of the camera or colour adjustments here.
"""
from pathlib import Path
import numpy as np
from forebody_flick import VANE, POD, SHOE

BOOK = {
    'FW48': ((959, 129), (208, 266), ((214, 82), (224, 85), (234, 89),
             (244, 91), (254, 92), (261, 94)), (131, 76.5)),
    'AMR26': ((929, 130), (129, 246), ((139, 93), (157, 90.5), (181, 86.5),
              (199, 84), (218, 82), (238, 80)), (101, 113)),
    'VF-26': ((948, 145), (154, 291), ((161, 75), (182, 78), (205, 81),
              (233, 82), (259, 82), (277, 80)), (228, 68)),
    'A526': ((934, 126), (158, 246), ((165, 99), (181, 99), (193, 99.5),
             (213, 98), (227, 96), (240, 93)), None),
    'MCL40': ((971, 157), (128, 225), ((137, 105), (148, 102), (167, 98),
              (184, 96), (203, 91), (217, 88)), None),
    'R26': ((908, 128), (195, 263), ((203, 84), (213, 85), (222, 86),
            (234, 86), (244, 86), (254, 87)), None)
}
# The second plate uses only wheel picks to solve the lens. No assumption
# of an unchanged FW48 shelf on race weekends with other markings.
CHECK = {
    'FW48': ('bahrain-03-williams.webp', (2242., 1087.), (2313., 2379.)),
    'VF-26': ('bahrain-15-haas.webp', (2413., 1277.), (2340., 2476.)),
}
UNIT = 204./420.


def gather(parts, compact):
    from sculpt import part_mesh
    from compact_faces import display_faces
    records = {}
    for p in parts:
        if p.group != 1 or p.name not in (VANE, POD, SHOE):
            continue
        v, f = part_mesh(p)
        if np.mean(v[:, 2]) > 0.:
            continue
        if compact:
            v = v.astype('f')
            q = np.rint(np.c_[v[:, :3]*8., v[:, 3:6]*32767., v[:, 6]]).astype('<i2')
            f = display_faces(q, f, v)
            v = q[:, :3]/8.
        assert p.name not in records
        records[p.name] = v[:, :3], f
    return records


def cut(xy, f, queries):
    # Intersections of all triangle edges, using the extremal crossings.
    a, b = xy[f.ravel()], xy[np.roll(f, 1, axis=1).ravel()]
    lower, upper, error = [], [], []
    for x, y in queries:
        at = np.clip(float(x), xy[:, 0].min()+.05, xy[:, 0].max()-.05)
        hit = (a[:, 0] < at) != (b[:, 0] < at)
        u, v = a[hit], b[hit]
        h = u[:, 1]+(at-u[:, 0])*(v[:, 1]-u[:, 1])/(v[:, 0]-u[:, 0])
        lo, hi = h.min(), h.max()
        lower.append(lo)
        upper.append(hi)
        error.append(np.hypot(at-x, .5*(lo+hi)-y))
    return np.c_[lower, upper], np.asarray(error)


def read_side(code, parts, compact=False):
    from forebody_finish_board import VIEWS
    offset, span, probes, cap = BOOK[code]
    proj, bias = np.asarray(VIEWS[code][0]), np.asarray(VIEWS[code][1])
    def project(q):
        return (q@proj.T+bias-offset)/UNIT
    d = gather(parts, compact)
    xy = project(d[VANE][0])
    edge, rows = cut(xy, d[VANE][1], probes)
    limits = np.array([xy[:, 0].min(), xy[:, 0].max()])
    run = np.abs(limits-span)
    out = dict(extent=limits.round(3).tolist(), sections=edge.round(3).tolist(),
               vanePx=float(UNIT*np.mean(np.r_[rows, run])), sectionPx=float(UNIT*rows.mean()),
               spanPx=float(UNIT*run.mean()))
    if SHOE in d or POD in d:
        spot = project(d[SHOE if SHOE in d else POD][0])
        centre = .5*(spot.min(0)+spot.max(0))
        out.update(centre=centre.round(3).tolist(), podPx=float(UNIT*np.linalg.norm(centre-cap)))
    return out


def read_check(code, initial, result):
    from nose_grid_b import camera, ref
    from track_projection import project
    from forebody_wall_fit import digest
    name, centre, span = CHECK[code]
    pose, residual = camera(code, name)
    r = dict(lens=pose.tolist(), plate=name, sha=digest(ref/name), wheelError=residual.tolist())
    for key, parts in (('before', initial), ('after', result)):
        row = r[key] = {}
        for name, (v, _) in gather(parts, False).items():
            xy = project(pose, v)
            if name == VANE:
                ends = np.asarray([xy[:, 0].min(), xy[:, 0].max()])
                row.update(endpoints=ends.round(2).tolist(), spanPx=float(np.mean(np.abs(ends-span))))
            else:
                mid = .5*(xy.min(0)+xy.max(0))
                row.update(centre=mid.round(2).tolist(), podPx=float(np.linalg.norm(mid-centre)))
    return r
