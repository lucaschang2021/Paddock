"""Fitted McLaren wall and Aston Martin diveplane pole shifts. Units in mm."""
from dataclasses import replace

import numpy as np


PARTS = {'MCL40': 'Front endplate', 'AMR26': 'Outwash vane'}
# Span stations 650, 671, 729, 806, 853, 885 and 899 mm. Translate the
# entire chord at each station, retaining the pitch, gauge and planform.
AMR_LIFT = (18., 17., 14., 12., 14., 9., -3.)


def _ledge(net):
    """The dip separates the McLaren crown from its short flat aft land."""
    if net.shape != (11, 20, 3):
        raise ValueError('MCL40 wall requires the original 11 by 20 net')
    roof = net[8:, 5, 1]
    if np.allclose(roof, [346., 353., 351.], rtol=0., atol=1.e-6):
        return net
    if not np.allclose(roof, [352., 340., 316.], rtol=0., atol=1.e-6):
        raise ValueError('MCL40 rear wall stations were changed')
    out = net.copy()
    # Move only three upper control rows. Sliding along the last plane
    # (27 mm of rake over 199 mm height) keeps its whole closing cap flat.
    for j, dx, dy in ((8, -52., -6.), (9, -10., 13.), (10, -27.*35./199., 35.)):
        y = net[j, :, 1]
        u = np.clip((y-272.)/(y.max()-272.), 0., 1.)
        weight = u*u*(3.-2.*u)
        out[j, :, 0] += dx*weight
        out[j, :, 1] += dy*weight
    return out


def _vane(net):
    if net.shape != (7, 13, 3):
        raise ValueError('AMR26 vane requires the original 7 by 13 net')
    # First leading-edge pole includes its -3 mm pitch and 5.2 mm radius.
    y0 = 287. + 1.5 + .11*5.2
    if abs(net[0, 0, 1]-y0-AMR_LIFT[0]) < 1.e-6:
        return net
    if abs(net[0, 0, 1]-y0) > 1.e-6:
        raise ValueError('AMR26 vane root was changed')
    out = net.copy()
    out[:, :, 1] += np.asarray(AMR_LIFT)[:, None]
    return out


def apply(car, pieces):
    """Return a fresh list, replacing only the two specified group 1 skins.

    Existing pieces, input list and input arrays are never mutated. Other
    teams pass through. No worktree import or file access occurs here.
    """
    result = list(pieces)
    target = PARTS.get(car.code)
    if target is None:
        return result
    for i, p in enumerate(result):
        if p.group != 1 or p.name != target:
            continue
        if p.kind != 'skin':
            raise ValueError((car.code, target, p.kind))
        q, step, around = p.data
        formed = _ledge(q) if car.code == 'MCL40' else _vane(q)
        if formed is not q:
            result[i] = replace(p, data=(formed, step, around))
    return result
