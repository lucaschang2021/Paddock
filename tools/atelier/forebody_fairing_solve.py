"""Recalculate the windward shoulder patches from the registered CAD surfaces.

Offline design tool. No writes. The generated offsets are stored in
forebody_fairing_side.json to keep numerical fitting out of the viewer,
the mobile baker and the STEP assembly path. Run with the Forebody folder.
"""
from pathlib import Path
import argparse
from functools import lru_cache

import numpy as np
from scipy.interpolate import BSpline

from forebody_brow import POST, LIP, apply_to
from forebody_fairing import GUIDE, extend, rail, refine_ring, returns, surface
from forebody_photograph import mounted, setup
from track_mould import spline


@lru_cache(None)
def axial(n):
    return BSpline(spline(n), np.eye(n), 3)


def weights(v, u, rows, sides):
    """Point and tangent design matrices of the periodic bicubic skin."""
    t = (u % 1)[:, None]
    w = np.hstack([(1.-t)**3, 4-6*t**2+3*t**3, 1.+3*t+3*t**2-3*t**3, t**3])/6.
    d = np.hstack([-(1.-t)**2, 3*t**2-4*t, 1+2*t-3*t**2, t**2])/2.
    a = np.zeros((len(v), sides))
    b = np.zeros_like(a)
    at = (np.arange(len(v))[:, None], (np.floor(u).astype(int)[:, None]+np.arange(-1, 3)) % sides)
    a[at], b[at] = w, d

    def product(x, y):
        return (x[:, :, None]*y[:, None, :]).reshape(len(x), -1)

    curve = axial(rows)
    return product(curve(v), a), product(curve(v, 1), a), product(curve(v), b)


def design_path(post, hood):
    """The linearised fit is parameterised by arc length, even at the turn.

    The inspection path is separate. It resolves the *result* on identical
    X planes, whereas this longer path sets derivative targets on the blank.
    """
    x, y, v = rail(post, 12)
    q, h, u = rail(hood, 4)
    j = int(np.flatnonzero(h > np.interp(q, x, y))[0])
    state = np.array([np.interp(q[j], x, v), 12., u[j], 4.])
    prior = surface(post, *state[:2])[0]
    direction = np.array([0., 0., 1.])
    rows = []
    for index in range(470):
        for _ in range(15):
            a, b, c = surface(post, *state[:2])
            d, e, f = surface(hood, *state[2:])
            r = np.r_[a-d, (a-prior)@direction-(.3 if index else 0.)]
            if np.max(abs(r)) < 1.e-7:
                break
            system = np.vstack((np.column_stack((b, c, -e, -f)), [b@direction, c@direction, 0., 0.]))
            state -= np.linalg.solve(system, r)
            assert 0. < state[0] < len(post)-3 and 0. < state[2] < len(hood)-3
        else:
            raise ValueError('Unresolved shoulder point')
        left, right = np.cross(c, b), np.cross(e, f)
        left /= np.linalg.norm(left)
        right /= np.linalg.norm(right)
        tangent = np.cross(left, right)
        tangent /= np.linalg.norm(tangent)
        direction = -tangent if tangent@direction < 0 else tangent
        prior = a
        rows.append(np.r_[.3*index, state[2], state[3]*2, left, right])
    return np.asarray(rows)


def solve(post, blank):
    net = refine_ring(blank)
    n, ring, _ = net.shape
    sample = design_path(post, blank)
    s, v, u = sample[:, :3].T
    # Retain a positive crossing angle to avoid zero-thickness contact.
    # Fade to the old derivatives at the crown and rear mounting surfaces.
    t = np.clip((v-4.46+1.)/1.72, 0., 1.)
    effect = np.clip((s-9.)/11., 0., 1.)*(1-t*t*(3.-2.*t))
    amount = (1.-.224)*effect[:, None]
    normal = sample[:, 3:6]*amount+sample[:, 6:9]*(1.-amount)
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    a, dv, du = weights(v, u, n, ring)

    def freedom(i, j, axis):
        result = np.zeros_like(net)
        result[i, j, axis] = 1.
        result[i, (ring//2-j) % ring, axis] = -1. if axis == 2 else 1.
        return result

    # Mirror only Y and Z. The fore-aft position, bottom meridian, top
    # surface, first ring and the last six rings are fixed by construction.
    ids = [(i, j, h) for i in range(1, 8) for j in range(-7, 5) for h in (1, 2)]
    points = net.reshape(-1, 3)
    modes = np.stack([freedom(*a) for a in ids], axis=-1)
    components = modes.reshape(len(points), -1)
    fit = []

    def row(coefficients, values, weight):
        w = np.broadcast_to(weight, (len(coefficients),))
        fit.append((coefficients*w[:, None], values*w))

    def fairness(x, weight):
        coeff = x.reshape(-1, len(ids))
        row(coeff, np.zeros(len(coeff)), weight)

    def project(basis, field):
        matrix = (basis@components).reshape(len(basis), 3, -1)
        return np.einsum('tc,tca->ta', field, matrix)

    for basis, strength in ((dv, 1.2), (du, 1.)):
        tangent = basis@points
        scale = np.linalg.norm(tangent, axis=1)
        row(project(basis, normal)/scale[:, None], -np.sum(normal*tangent, axis=1)/scale, strength)
    row(project(a, normal), np.zeros(len(a)), np.where(s < 10., 1.8, .46))
    grid = np.mgrid[0:7.6:.24, -8.:5.01:.48].reshape(2, -1)
    g, m, k = weights(*grid, n, ring)
    outside = np.cross(m@points, k@points)
    outside /= np.linalg.norm(outside, axis=1)[:, None]
    stiffness = 1.85
    row(project(g, outside), np.zeros(len(g)), .019*stiffness)
    fairness(modes, .013*stiffness)
    fairness(modes[5:], .028*stiffness)
    fairness(modes[6:], .048*stiffness)
    fairness(np.diff(modes, axis=0, n=2), .013*stiffness)
    fairness(np.roll(modes, -1, axis=1)-2*modes+np.roll(modes, 1, axis=1), .024*stiffness)
    fairness(modes[:, :, 1], .016*stiffness)
    left = np.vstack([m for m, _ in fit])
    right = np.concatenate([v for _, v in fit])
    offsets = np.linalg.solve(left.T@left, left.T@right).reshape(7, 12, 2)
    return np.rint(offsets*1.e5).astype(int).tolist()


def check(code):
    car, stock = mounted(code)
    pieces = apply_to(code, stock)
    post, hood = [next(p.data[0] for p in pieces if p.name == name) for name in (POST, LIP)]
    expected = solve(post, extend(post, hood, GUIDE[code]))
    assert expected == returns()[code], (car.code, 'Control offsets differ')
    print(code, '168 controls checked', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('codes', nargs='*')
    args = parser.parse_args()
    assert __debug__ and args.root.name == 'Forebody'
    setup(args.root.resolve())
    for entry in args.codes or GUIDE:
        check(entry)
