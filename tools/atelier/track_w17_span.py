"""Optional narrower outer return for the stationary W17 R6 wing.
Use form(a, c) after track_w17_wing.form(a, c). Millimetres, X rearward.
Only the outboard rows of the two rolled footplates are changed. The span
and crest reflect a photographic estimate at the original front camera.
"""

import numpy as np


# Leading and trailing spans, corresponding X relative to the front axle,
# four Bezier heights across the chord, vertical and lateral skin offsets.
# Turn the section into the drop so the two faces retain physical depth.
_ARC=(
    (787.,835.,-1027.74,-550.8, 87.13, 73.35, 66.46, 63.60,1.,0.),
    (809.,852., -982.62,-554.8, 95.60, 81.61, 74.38, 66.71,1.,0.),
    (827.,864., -975.88,-555.8,113.23, 99.30, 92.17, 73.87,1.,0.),
    (841.,876., -970.62,-557.8,129.22,117.32,112.03, 82.36,1.,0.),
    (855.,884., -965.38,-563.8,134.27,125.64,122.38, 87.22,1.,0.),
    (870.,889., -959.75,-568.8,135.26,127.57,125.30, 90.57,1.,0.),
    (882.,893., -955.25,-575.8,135.18,129.80,129.28, 97.38,1.,.06),
    (892.,894., -951.12,-580.8,137.15,134.40,134.44,103.83,.9,.28),
    (896.8,896.9,-950.80,-593.8,139.50,133.10,127.33, 98.67,.53,.53),
    (897.2,897.2,-949.50,-600.8,90.40, 89.68, 88.96, 88.24,.13,.51),
)
_EDGE=np.array((
    (-1,0),(-.99,3.4),(-.94,5.2),(-.70,5.4),(-.20,4.7),
    (.52,4.2),(.96,3.2),(1,1),(1,-1.4),(.97,-2.6),(.53,-4.8),
    (-.19,-5.1),(-.68,-5.0),(-.94,-4.1),(-.99,-2.7)))


def form(a,c):
    """W17 only. Preserve station 0 to 5 and every neighbouring solid."""
    if c.id!='mercedes':
        return
    t=(_EDGE[:,0]+1.)*.5
    h=_EDGE[:,1]
    q=1.-t
    for p in a.pieces:
        if p.group!=1 or p.name!='Outboard tunnel':
            continue
        old,steps,around=p.data
        if old.shape!=(16,15,3):
            raise ValueError('Apply the W17 R6 front wing before the span option')
        poles=old.copy()
        sign=np.sign(poles[0,0,2])
        for i,(z0,z1,x0,x1,h0,h1,h2,h3,dy,dz) in enumerate(_ARC,6):
            poles[i,:,0]=c.front+x0*q+x1*t
            poles[i,:,1]=q**3*h0+3.*t*q*q*h1+3.*t*t*q*h2+t**3*h3+h*dy
            poles[i,:,2]=sign*(q*z0+t*z1+h*dz)
        p.data=(poles,steps,around)
