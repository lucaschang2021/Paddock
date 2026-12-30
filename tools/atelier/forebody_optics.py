"""Position 2 camera and matching fairing, 2026 exterior study.

A separate removable pair on the nose cheeks, not the position 5 top unit.
X runs aft in millimetres, Z is transverse in the modelling kernel. The
positions are estimated from fixed survey poses, not manufacturer drawings.
"""
from dataclasses import dataclass
import numpy as np
from geometry import Assembly

@dataclass(frozen=True)
class Station:
    xf: float
    level: float
    span: float
    chord: float
    height: float
    inboard: float
    seat: float
    length: float
    collar: int
    housing: int
    taper: float
    optical: float

# Axial station, optical level, outboard tip, chord, section height,
# inboard fairing wall, mounting flange end, chord of mounting pad,
# mount and shell materials, aft thickness ratio, lens setback from tip.
RECORDS={
    'mercedes':     Station(-210,486,274,91,39,157,136,50,6,0,.38,26),
    'ferrari':      Station(-233,494,275,89,39,153,133,65,6,0,.40,29),
    'mclaren':      Station(-204,496,279,98,43,165,144,72,6,6,.26,30),
    'redbull':      Station(-217,448,270,90,38,154,135,67,6,0,.43,31),
    'aston_martin': Station(-214,460,264,92,39,153,134,48,6,0,.42,24),
    'alpine':       Station(-224,469,262,98,42,158,135,76,7,0,.40,29),
    'williams':     Station(-277,424,276,96,42,159,137,77,7,6,.42,30),
    'rb':           Station(-274,413,264,94,40,155,135,66,6,0,.35,28),
    'haas':         Station(-216,484,275,93,42,153,134,68,7,0,.36,27),
    'audi':         Station(-200,457,280,86,38,156,136,70,6,0,.34,24),
    'cadillac':     Station(-268,431,284,94,39,157,136,74,6,6,.40,29)
}

CAMERA_NAMES=('Camera 2 mounting shoe','Camera 2 streamline housing',
              'Camera 2 optical bezel','Camera 2 optical glass',
              'Camera 2 blanking plug')


def profile(taper):
    # Chord proceeds from the rounded optical face toward a clipped tail.
    # Periodic cubic, level axis. Small radius along the aft return.
    pts=np.array([(-.525,0.),(-.495,.716),(-.358,1.02),(-.085,1.027),
                   (.245,.739),(.494,taper),(.508,.0),
                   (.494,-taper),(.245,-.739),(-.085,-1.027),(-.358,-1.02),(-.495,-.716)])
    knots=(np.roll(pts,1,axis=0)+4*pts+np.roll(pts,-1,axis=0))/6.
    pts[:,0]=(pts[:,0]-np.min(knots[:,0]))/np.ptp(knots[:,0])-.5
    pts[:,1]/=np.max(knots[:,1])
    return pts


def form(c,*,fine=False):
    a=Assembly()
    spec=RECORDS[c.id]
    x=c.front+spec.xf
    h=spec.level
    for sign in (-1.,1.):
        def wall(curve,stations,name,material):
            rings=[]
            for z,sx,sy in stations:
                rings.append(np.column_stack((x+curve[:,0]*sx,h+curve[:,1]*sy/2,
                                               np.full(len(curve),sign*z))))
            a.skin(name,material,rings,steps=4 if fine else 1,around=4 if fine else 1)
        p=spec.seat
        s=spec.inboard
        length=spec.length
        t=spec.height*.77
        wall(profile(.49),[(p,length,t),(p+3.,length,t),(s-1.9,length*.95,t*.925),
             (s-.4,length*.92,t*.89),(s+.7,length*.91,t*.88)],CAMERA_NAMES[0],spec.collar)
        l=spec.span
        j=spec.chord
        k=spec.height
        wall(profile(spec.taper),[(s,j-3.6,k-2.7),(s+.45,j-.65,k-.62),
             (s+2.1,j,k),(s+13.,j,k),(l-12.,j,k),(l-2.15,j,k),
             (l-.40,j-.44,k-.44),(l,j-3.1,k-2.56)],CAMERA_NAMES[1],spec.housing)
        face=x-j*.5
        z=sign*(l-spec.optical)
        # The other outboard unit uses a sealed cap. Both keep the same
        # exterior fairing. The lens and retaining ring have distinct BRDFs.
        def plug(name,m,d,e,r,r2,samples):
            a.rod(name,m,[face+d,h,z],[face+e,h,z],r,r2,n=(40 if fine else samples))
        if sign>0:
            plug(CAMERA_NAMES[2],6,2.35,-1.28,9.35,8.33,12)
            plug(CAMERA_NAMES[3],23,-1.02,-1.7,6.48,6.0,12)
        else:
            plug(CAMERA_NAMES[4],8,2.35,-1.18,9.12,8.18,12)
    return a.pieces
