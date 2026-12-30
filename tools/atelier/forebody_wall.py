"""Small forward wall changes in stock coordinates. X aft, Y up, Z across, mm.

All plans are relative to the installed Cap / Front series, never cumulative.
The first set of coefficients moves the crown, the next controls the aft
rake. The heel stays seated in the existing tunnel and the side marks stay
on the original UV islands. Geometry here is shared by STEP and the phone.
"""
from dataclasses import replace
import json
from pathlib import Path
import numpy as np

PROFILE = Path(__file__).with_name('forebody_wall_profiles.json')
WALL = 'Front endplate'


def recipe(code):
    return json.loads(PROFILE.read_bytes())['cars'][code]


def raised(piece, plan, code):
    old = piece.data[0]
    n = len(old)
    assert piece.name == WALL and piece.group == 1
    assert n == (9 if code == 'W17' else 11)
    assert len(plan) == n + 1 + int(code == 'W17')
    x = old.copy()
    y = x[:, :, 1]
    t = (y-y.min(axis=1, keepdims=True))/np.ptp(y, axis=1, keepdims=True)
    u = np.clip((t-.5)/.46, 0., 1.)
    crown = u*u*(3.-2.*u)
    rise = np.asarray(plan[:n])[:, None]*crown
    y += rise
    x[-3:, :, 0] += np.array([.59, .92, 1.])[:, None]*plan[n]*crown[-3:]
    # A cut at the last station is planar. Keep the bottom and rotate it
    # to the new top point before closing the loft.
    tail = old[-1]
    u = (y[-1]-y[-1].min())/np.ptp(y[-1])
    aft = tail[tail[:, 1].argmin(), 0]
    top = tail[tail[:, 1].argmax(), 0]+plan[n]
    x[-1, :, 0] = aft*(1.-u)+top*u
    if code == 'VCARB-03':
        # Clear the reference cylinder without translating the entire shoe.
        x[-3:, :, 0] -= np.array([13.8, 17.8, 19.6])[:, None]
    elif code == 'VF-26':
        x[:4, :, 0] += np.array([6.25, 6., 4., 2.])[:, None]
    elif code == 'RB22':
        x[:3, :, 0] += np.array([.65, .55, .35])[:, None]
    elif code == 'W17':
        # Follow the existing double curvature so the two metal heads do
        # not lift as the rear shoulder rolls down under the silver rail.
        sign = np.sign(old[0, 0, 2])
        rake = np.array([-6.5,-33.,-48.,-43.,-35.,-17.,-8.,-6.,-6.5])
        bow = np.array([0.,1.5,5.,6.,2.6,0.,0.,0.,0.])
        dh = rise/np.ptp(old[:, :, 1], axis=1, keepdims=True)
        x[:, :, 2] += sign*dh*(rake[:, None]+4.*bow[:, None]*(1.-2.*t-dh))
        land = np.array([0.,0.,0.,.04,.94,1.,.4,.1,0.])
        x[:, :, 2] += sign*plan[n+1]*land[:, None]*crown
    return replace(piece, data=(x, *piece.data[1:]))


def lip(piece, moves):
    """First three interior stations of the A526. Preserve the cap itself."""
    base = piece.data[0]
    assert piece.name == 'Survival cell and nose' and base.shape == (20, 32, 3)
    result = base.copy()
    for i, (dx, top, belly, flare, upper, lower) in enumerate(np.reshape(moves, (3, 6)), 1):
        yy = base[i, :, 1]-base[i, 0, 1]
        zz = base[i, :, 2]/base[i, :, 2].max()
        hi = np.maximum(0., yy/yy.max())
        lo = np.maximum(0., yy/yy.min())
        result[i, :, 0] += dx
        result[i, :, 1] += hi*(top+upper*zz**2)+lo*(belly+lower*zz**2)
        result[i, :, 2] += flare*zz
    return replace(piece, data=(result, *piece.data[1:]))


def apply(code, parts, plan=None):
    row = recipe(code) if plan is None else plan
    out = list(parts)
    indices = [i for i, p in enumerate(parts) if p.name == WALL and p.group == 1]
    assert len(indices) == 2
    for i in indices:
        out[i] = raised(parts[i], row['wall'], code)
    assert ('nose' in row) == (code == 'A526')
    if 'nose' in row:
        out[0] = lip(parts[0], row['nose'])
    return out


def limits(car, vertices):
    """Upper and plan-view guards. Height uses the project's 36 mm datum."""
    side = np.abs(vertices[:, 2])
    xf = vertices[:, 0]-car.front
    h = vertices[:, 1]-36.
    return np.stack([375.-h, 375.+np.minimum(xf+750., 0.)*125./300.-h,
                     xf+1250.-(side-100.)*.375, np.hypot(xf, h-360.)-462.5,
                     side-575., 680.-side], axis=-1)
