"""AMR26 intake winglets, with the stock lip seats and sampling retained."""

from dataclasses import replace

import numpy as np

from geometry import axial, section


CODE = 'AMR26'
LIP = 208
HORNS = (264, 266)
TABS = (265, 267)
PAIRS = tuple(zip(HORNS, TABS))
IDS = (264, 265, 266, 267)
# Safe outer print field in car coordinates (x0, y0, x1, y1), both sides.
MARK = (150., 938., 305., 1020.)

# Height, leading and trailing X, absolute Z, half-thickness, section power.
# The small embedded foot rolls outwards into the long near-vertical plate.
# Keep the top chord full, including the last open span and its flat cap.
_STATIONS = (
    (932.1, 125., 147., 138., 3.0, .67),
    (933.5, 112., 174., 146., 6.2, .68),
    (935.0,  95., 341., 155., 6.8, .52),
    (938.0,  92., 345., 161.5, 5.6, .46),
    (968.0,  92., 345., 164., 4.8, .42),
    (1020.,  92., 344., 165., 4.2, .44),
    (1022.5, 94., 340., 165., 4.0, .46),
)


def _horn(part, side):
    net = part.data[0].copy()
    # Restrict the original first cubic span to its first third. Interpolating
    # at four parameters determines exactly the same cubic on the shorter
    # interval, preserving the lip surface through |Z| = 100.318 mm.
    stock = axial(6, 27)[0][[0, 3, 6, 9], :4]
    shorter = axial(6, 3)[0][:4, :4]
    xyz = stock @ net[:4].reshape(4, -1)
    net[:4] = np.linalg.solve(shorter, xyz).reshape(4, 16, 3)
    net[0] = part.data[0][0]
    # Keep the section profiles. Lower the outside bend to meet the new foot.
    # The last ordinate also keeps the tip cap off a 1/8 mm collinearity.
    for i, span, height in ((4, 134.5, 933.3), (5, 145., 929.45)):
        net[i, :, 2] = side * span
        net[i, :, 1] += height - net[i, :, 1].mean()
    return replace(part, data=(net, *part.data[1:]))


def _fence(part, side):
    net = np.empty_like(part.data[0])
    for i, (y, start, end, span, width, power) in enumerate(_STATIONS):
        ring = section(y, start, end, width, span, power, n=16)
        net[i] = ring[:, [1, 0, 2]]
        net[i, :, 2] *= side
    return replace(part, data=(net, *part.data[1:]))


# Fit in millimetres on the unmodified camera and intake. Only the last
# two horn stations are changed. The five intermediate plate stations
# transition from the curved inner foot to the original print field.
_BEND = (26.875, 3, 0.305, 0.045, 2.625, 4.501, 1.468, 2.772, 4.289, 0.8)


def _bend(support,plate,side):
    drop,span,ramp,tail,lean,lead,trail,rise,bow,lift=_BEND
    pole=support.data[0].copy()
    wall=plate.data[0].copy()
    pole[4,:,1]-=drop*ramp
    pole[5,:,1]-=drop
    pole[4,:,2]+=span*side*.66
    pole[5,:,2]+=span*side
    wall[:2,:,1]-=drop
    for j,gain in ((2,1.),(3,.38)):
        t=np.clip((wall[j,:,0]-132.)/188.,0.,1.)
        wall[j,:,1]-=drop*gain*(1.-(1.-tail)*t)
    weights=np.array([1.,1.,.87,.68,.35,.10,0.])[:,None]
    wall[:,:,2]+=span*side*weights
    wall[4:,:,2]-=side*lean*np.array([.10,.85,1.])[:,None]
    t=np.clip((wall[:,:,0]-92.)/253.,0.,1.)
    wall[:,:,0]+=(trail*t+lead*(1.-t))*np.array([0.,.07,.71,1.,1.,1.,1.])[:,None]
    wall[4:,:,1]+=rise*np.array([.28,1.,1.])[:,None]
    wall[2:4,:,1]+=lift*np.clip((t[2:4]-.50)*2.,0.,1.)*np.array([1.,.48])[:,None]
    wall[:,:,2]+=side*bow*np.array([0.,0.,.12,.58,1.,.34,0.])[:,None]
    # Sink the complete root into the parent airfoil before cutting. Match
    # the local incidence at the support tip to avoid a tangent end face.
    for j,offset,ratio in ((0,5.7,.52/3.),(1,2.6,4.7/6.2)):
        centre=wall[j,:,2].mean()
        wall[j,:,2]=centre+side*offset+(wall[j,:,2]-centre)*ratio
    wall[0,:,1]+=.122*(wall[0,:,0]-136.)
    return (replace(support,data=(pole,*support.data[1:])),
            replace(plate,data=(wall,*plate.data[1:])))


def apply(car, parts, *, bent=True):
    """Replace only the four local stock pieces, before common-part pooling."""
    assert car.code == CODE
    out = parts.copy()
    for (i, j), side in zip(PAIRS, (-1., 1.)):
        for k, name, rows in ((i, 'Airbox horn', 6), (j, 'Intake curled fence', 7)):
            part = parts[k]
            assert (part.name, part.kind, part.group, part.material) == (name, 'skin', 5, 0)
            assert part.data[0].shape == (rows, 16, 3)
            assert part.data[0][:, :, 2].mean() * side > 0.
        out[i] = _horn(parts[i], side)
        out[j] = _fence(parts[j], side)
        if bent:
            out[i],out[j]=_bend(out[i],out[j],side)
    return out
