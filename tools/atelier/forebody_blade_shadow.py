"""Use adaptive stations for the vane reflection proxy."""
import numpy as np
from geometry import Assembly, periodic
from forebody_board import ENDS, EndCut, source


def blade(car, rank):
    from track_boards import surfaces, panel
    from forebody_wake import stations
    rows = surfaces(car)[rank]
    if car.id == 'redbull' and rank == 2:
        rows = stations(rows)
    unit = Assembly()
    unit.group = 7
    panel(unit, car, rank, 1, rows)
    body, = unit.pieces
    code = car.code.replace(' ', '-')
    return EndCut(code, rank, body).final if rank in ENDS[code] else source(body)


def fit(curve, rings):
    block = rings @ curve
    # Use the inboard half of the sandwich near mid height. A rolled lip
    # or a moulded radius is a poor proxy for the face seen in reflections.
    y = block[:, :, 1]
    lo, hi = y.min(1), y.max(1)
    u = (y-lo[:, None])/(hi-lo)[:, None]
    z = block[:, :, 2]
    inner = np.where((u > .32) & (u < .68), z, np.inf).min(axis=1)
    assert np.isfinite(inner).all()
    return np.column_stack((block[:, 0, 0], lo, hi, inner))


def spans(table, indices):
    x, a, b, c = table.T
    error = np.column_stack([np.interp(x, x[indices], y[indices])-y for y in (a, b, c)])
    return error, np.abs(error).max(axis=1)


def reflected(car, rank):
    cut = blade(car, rank)
    rings = periodic(cut.c.shape[1], 12)[0]
    u = np.linspace(cut.t[0], cut.t[-1], 361)
    tab = fit(cut(u), rings)
    # The narrowest ray footprint is 2.2 mm. Retain both rolled ends
    # plus the region of maximum interpolation error until the whole
    # profile fits inside it. Never replace a slit by an opaque box.
    keep = [0, len(u)-1]
    while len(keep) < 18:
        residual = spans(tab, keep)[1]
        if residual.max() < 1.55 and len(keep) >= 4:
            break
        i = int(residual.argmax())
        assert i not in keep
        keep = sorted(keep+[i])
    assert spans(tab, keep)[1].max() < 1.55, (car.code, rank, keep)
    assert (np.diff(tab[keep, 0]) > .5).all()
    return [(x, lo, hi, 0., z) for x, lo, hi, z in tab[keep]]
