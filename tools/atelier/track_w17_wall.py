"""Front wall camber on the circuit W17. Dimensions in model mm, Y up.

The print, inboard foil ends, undulating footplate and pivots are
independent. Keep the section count and longitudinal positions of the
two feed-throughs. Change only the sidewall and its five seats on each side.
"""
from collections import Counter

from geometry import section


# Station XF, lower and upper height, half gauge, bottom span, change
# in span up to the top edge, camber at half height. The forward shoulder
# needs a fuller lower return so all three foil ends stay inside the wall.
_WALL = (
    (-1032.5, 119, 142,  7, 669,  -6.5,   0),
    (  -1030,  98, 201, 10, 673,   -33, 1.5),
    (  -1010,  88, 252, 11, 669,   -48,   5),
    (   -935,  87, 291, 11, 662,   -43,   6),
    ( -746.8,  90, 381, 11, 656,   -35, 2.6),
    ( -623.8,  94, 401, 10, 654,   -17,   0),
    ( -567.8, 102, 399,  9, 659,    -8,   0),
    ( -545.8, 108, 378,  9, 662,    -6,   0),
    ( -534.8, 127, 334,  7, 665,    -6,   0),
)
COUNTS = {'Front endplate':2, 'Endplate bolt':4,
          'Endplate fairing stem':2, 'Endplate trailing blade':2, 'Endplate shoe':2}


def form(a, c):
    if c.id != 'mercedes':
        return
    seen = Counter()
    for p in a.pieces:
        if p.group != 1 or p.name not in COUNTS:
            continue
        seen[p.name] += 1
        if p.name == 'Endplate bolt':
            inside, head, r1, r2, n = p.data
            span = 644.5 if inside[0]-c.front < -680. else 648.5
            sign = 1 if head[2] > 0 else -1
            inside, head = inside.copy(), head.copy()
            inside[2], head[2] = sign*(span-14.), sign*span
            p.data = inside, head, r1, r2, n
            continue
        src, steps, around = p.data
        rows = src.copy()
        sign = 1 if src[0, 0, 2] > 0 else -1
        if p.name == 'Front endplate':
            if src.shape != (len(_WALL), 16, 3):
                raise ValueError('Unexpected endplate control net')
            for i,(x,low,high,w,z,rake,bow) in enumerate(_WALL):
                q = section(c.front+x, low, high, w, z, power=.34, n=16)
                t = (q[:, 1]-low)/(high-low)
                q[:, 2] = sign*(q[:, 2]+t*rake+4.*bow*t*(1.-t))
                rows[i] = q
        elif p.name == 'Endplate shoe':
            # Raise the hidden landing without moving the rolled underside.
            for i,(x,low,high,w,z) in enumerate((
                    (-1049.8,96,106,9,661),(-1018.8,85,99,13,662),
                    (-908.8,76,91,17,664),(-725.8,75,95,19,664),
                    (-594.8,78,101,15,664),(-570.8,86,106,9,661))):
                rows[i] = section(c.front+x, low, high, w, sign*z, power=.54, n=12)
        else:
            # Seat only the hidden end of the fairing stem and trailing
            # blade. Keep the outer planform and tip where photographed.
            rows[0,:,2] = sign*650.
        p.data = rows, steps, around
    if seen != COUNTS:
        raise ValueError('Unexpected W17 wing assembly')
