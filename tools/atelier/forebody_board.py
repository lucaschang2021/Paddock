"""Surgical end corrections to the installed tyre wake vanes.

Model coordinates are (X aft, height, lateral) in mm. Appendix C2, §7,
issue 21 is the envelope datum. This does not certify tangency or legality.
The physical finish, layout of the blades and all existing seats are fixed.
"""
from dataclasses import replace
from functools import lru_cache

import numpy as np
from scipy.interpolate import BSpline
from scipy.optimize import brentq

from geometry import unit

VANES = ('Tyre wake board', 'Wake return')

# Blade number in the original station table. Each change records the
# end (0 or -1), the last fixed X station, axial offset, outboard offset.
# Identify both handed components by rank, never by a scene name suffix.
ENDS = {
    'W17': {},
    'SF-26': {0: ((-1, -480., 0., 2.6),), 2: ((-1, -490., -6.5, 1.),),
              3: ((0, -913., 1.8, 0.),)},
    'MCL40': {0: ((0, -857., 6.9, 0.), (-1, -431., 0., 2.3)),
              2: ((0, -848., 5.9, 0.),)},
    'RB22': {0: ((-1, -586., 0., 8.7),), 2: ((-1, -506., -42., 0.),)},
    'AMR26': {0: ((-1, -530., 0., 2.2),)},
    'A526': {0: ((-1, -465., 0., 6.4),)},
    'FW48': {0: ((-1, -481., 0., 3.1),)},
    'VCARB-03': {0: ((-1, -503., 0., 2.6),)},
    'VF-26': {0: ((-1, -443., 0., 2.6),)},
    'R26': {0: ((-1, -463., -4.9, 7.2),)},
    'MAC-26': {0: ((0, -955., 5.9, 0.), (-1, -434., 0., 3.3))},
}

# Complete the transverse rise before the cap on the two deepest returns.
FLAT = {('RB22', 0): -329., ('A526', 0): -364.}

LIMITS = ('fore', 'aft', 'lower', 'flat', 'roof', 'outer', 'taper', 'inner')
PLANE = 36.


def clearance(front, xyz):
    x = xyz[..., 0] - front
    z = xyz[..., 1] - PLANE
    y = np.abs(xyz[..., 2])
    return np.stack([x-650., 1350.-x, z-70., 450.-z, 200.+(1350.-x)*4./7.-z,
                     890.-y, 890.-(x-825.)*140./525.-y,
                     y-800.+np.maximum(x-750., 0.)*.15], -1)


def source(piece):
    assert piece.name in VANES and piece.group == 7 and piece.kind == 'skin'
    assert not piece.seams and not piece.lining and not piece.section_samples
    points = piece.data[0]
    assert np.ptp(points[:, :, 0], axis=1).max() < 1.e-8
    n = len(points)
    order = min(3, n-1)
    knots = np.r_[np.zeros(order), np.arange(n-order+1), np.ones(order)*(n-order)]
    return BSpline(knots, points, order, extrapolate=False)


def rows(parts):
    return [i for i, p in enumerate(parts) if p.group == 7 and p.name in VANES]


def select(code, parts, all_rows=False):
    ids = rows(parts)
    assert len(ids) > 0 and len(ids) % 2 == 0
    each = len(ids)//2
    assert all(0 <= rank < each for rank in ENDS[code])
    for k, i in enumerate(ids):
        rank = k % each
        if all_rows or rank in ENDS[code]:
            yield i, rank, -1 if k < each else 1


@lru_cache(None)
def basis():
    # Constant velocity in the middle. Both derivatives vanish at the
    # join and at the planar cap. No change to the other end of a short blade.
    return BSpline(np.r_[np.zeros(3), np.linspace(0., 1., 9), np.ones(3)],
                   np.r_[0., 0., np.linspace(0., 1., 7), 1., 1.], 3)


class EndCut:
    """The same smooth coordinate map for STEP, raw, clay and quantised parts."""
    def __init__(self, code, rank, piece):
        self.label = (code, rank)
        self.raw = source(piece)
        assert self.raw.k == 3
        raw = self.raw
        self.x = BSpline(raw.t, raw.c[:, 0, 0], raw.k)
        assert np.all(self.x.derivative().c[:len(raw.c)-1] > 0)
        self.lo, self.hi = raw.t[0], raw.t[-1]
        self.side = float(np.sign(raw.c[0, 0, 2]))
        assert (raw.c[:, :, 2]*self.side > 600).all()
        spans = []
        refined = raw
        self.ends = ENDS[code][rank]
        for tip, at, dx, dz in self.ends:
            u = brentq(lambda t: self.x(t)-at, self.lo, self.hi, xtol=1.e-14)
            stop = self.lo if tip == 0 else self.hi
            if (code, rank) in FLAT:
                stop = brentq(lambda t: self.x(t)-FLAT[code, rank], self.lo, self.hi, xtol=1.e-14)
            spans.append((u, stop-u, np.array([dx, 0., dz*self.side])))
            for knot in np.linspace(u, stop, 9):
                if np.min(abs(refined.t-knot)) > 1.e-10:
                    refined = refined.insert_knot(knot)
        self.spans = spans
        # Elevate the scalar map to exactly the union of the two knot vectors.
        # Greville interpolation is exact since the displacement is piecewise cubic.
        t = refined.t
        q = np.mean(np.lib.stride_tricks.sliding_window_view(t[1:-1], 3), axis=-1)
        a = BSpline.design_matrix(q, t, 3).toarray()
        displacement = np.linalg.solve(a, self.delta(q, 0))
        self.final = BSpline(t, refined.c+displacement[:, None, :], 3)
        check = np.linspace(self.lo, self.hi, 247)
        assert abs(self.final(check)-raw(check)-self.delta(check, 0)[:, None, :]).max() < 5.e-9
        assert np.all(self.final.derivative().c[:len(displacement)-1, :, 0] > 0)
        self.jacobian = 1.+self.delta(check, 1)[:, 0]/self.x(check, 1)
        assert self.jacobian.min() > .10

    def delta(self, u, derivative):
        shift = np.zeros((len(u), 3))
        for start, span, move in self.spans:
            v = np.clip((u-start)/span, 0., 1.)
            shift += (basis()(v, derivative)/span**derivative)[:, None]*move
        return shift

    def map(self, points, normals=None):
        x = points[:, 0]
        varying = np.zeros(len(x), bool)
        for tip, at, _, _ in self.ends:
            varying |= (x < at) if tip == 0 else (x > at)
        low = np.full(varying.sum(), self.lo, float)
        high = np.full_like(low, self.hi)
        a = x[varying]
        for _ in range(42):
            mid = (low+high)*.5
            ahead = self.x(mid) < a
            low[ahead] = mid[ahead]
            high[~ahead] = mid[~ahead]
        u = (low+high)*.5
        assert abs(self.x(u)-a).max(initial=0.) < .16
        xyz = points.copy()
        xyz[varying] += self.delta(u, 0)
        if normals is None:
            return xyz
        # Transform the covector by the inverse transpose of the shear.
        n = normals[varying].astype(float)
        dd = self.delta(u, 1)/self.x(u, 1)[:, None]
        n[:, 0] = (n[:, 0]-n[:, 2]*dd[:, 2])/(1.+dd[:, 0])
        out = normals.copy()
        out[varying] = unit(n)
        return xyz, out

    def shift(self, array):
        shifted = array.copy()
        shifted[:, :3], shifted[:, 3:6] = self.map(array[:, :3], array[:, 3:6])
        return shifted


def raw_tools(car, pieces):
    code = car.code.replace(' ', '-')
    out = {}
    for i, rank, s in select(code, pieces):
        tool = EndCut(code, rank, pieces[i])
        assert tool.side == s
        out[i] = tool
    return out

def hulls(axial):
    """Tensor-product Bezier patches, including the periodic lap.

    The clamped cubic spans have the original pitch. Re-express the uniform
    transverse cubic as Bezier spans without changing its parametrisation.
    """
    temp = axial
    t, counts = np.unique(axial.t, return_counts=True)
    for u, m in zip(t[1:-1], counts[1:-1], strict=True):
        if m < temp.k:
            temp = temp.insert_knot(u, int(temp.k-m))
    idx = np.arange(len(t)-1)[:, None]*temp.k+np.arange(temp.k+1)
    b = temp.c[idx]
    a = np.roll(b, 1, axis=2)
    c = np.roll(b, -1, axis=2)
    d = np.roll(b, -2, axis=2)
    bez = np.stack([a+4.*b+c, 4.*b+2.*c, 2.*b+4.*c, b+4.*c+d], axis=2)/6.
    return bez.transpose(0, 3, 1, 2, 4).reshape(-1, temp.k+1, 4, 3)


def certified_minimum(front, curve, divisions=2):
    """Minimum signed half-space margin of the refined convex hulls.

    At the inboard kink either half-space must contain a whole patch,
    so that a segment across the reflex corner cannot pass a vertex test.
    End caps are planar at fixed X and bounded by the same inequalities.
    """
    patches = hulls(curve)
    assert np.all(patches[..., 2]*np.sign(patches[0, 0, 0, 2]) > 600.)
    def safe(p):
        gaps = clearance(front, p)
        fx = p[..., 0]-front
        side = np.abs(p[..., 2])
        flat = side-800.
        slope = flat+(fx-750.)*.15
        low = np.min(gaps, axis=(1, 2))
        low[:, -1] = np.maximum(flat.min((1, 2)), slope.min((1, 2)))
        return low
    def halves(p, axis):
        u = np.swapaxes(p, 1, axis)
        a, b = [u[:, 0]], [u[:, -1]]
        while u.shape[1] > 1:
            u = (u[:, 1:]+u[:, :-1])*.5
            a.append(u[:, 0])
            b.append(u[:, -1])
        c = np.stack([*a, *reversed(b)], axis=1).reshape(-1, len(a), *u.shape[2:])
        return np.swapaxes(c, 1, axis)
    bound = safe(patches)
    for _ in range(divisions):
        # Split only patches within the guard band.
        uncertain = np.any(bound < .32, axis=1)
        if not uncertain.any():
            break
        children = halves(halves(patches[uncertain], 1), 2)
        bound = np.vstack([bound[~uncertain], safe(children)])
        patches = np.concatenate([patches[~uncertain], children])
    return bound.min(0)
