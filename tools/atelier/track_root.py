"""Nose root, short flat ahead of the cockpit and pressure heads. All lengths in mm."""
import numpy as np
from track_nose_volume import round_section

# Delta from the registered tip and plan pass. One value per control row
# starting at the lip. Positive moves the top (first) or keel (second) up.
OFFSETS = {
    'mercedes': ((0, 0, 0, 0, -3, 9.8, 10.4, 13.2, 28.3),
                (0, 0, 0, 0, 0, -1, -5.1, -8.4, -5.4)),
    'ferrari': ((0, 0, 0, 0.7, 2.5, 5, 41, 38, 6.5),
                (0, 0, 0, 0, -3, -16.8, -16, 1, 0)),
    'mclaren': ((0, 0, 0, -1.4, -22.3, -10.3, 12.5, 19.6),
                (0, 0, 0, 0, -18, -24.8, -5, -6.4)),
    'redbull': ((0, 0, 2.5, -0.85, 0.05, 9, 31.1, 24.5),
                (0, 0, 0, 0, 0, -19, -19, 1)),
    'aston_martin': ((2, -4, 0, -4.5, 12.2, 12.8, 18, 42, 21),
                (11, 12, -3, 1, -5, -34, -29, -18, 0)),
    'alpine': ((-8, -15, -4, 1.6, 5.6, 25, 36.2, 38, 15),
                (0, 0, 0, 0, 0, 1, -16, 1, 0)),
    'williams': ((0, 0, 0, 0, 4.6, -2.5, 12, 37, 34.2),
                (0, 0, 0, 0, 0, 0, -13, -20.3, 1)),
    'rb': ((0, 0, 0, 0, 1.6, 7.7, 19.4, 41, 38),
                (0, 0, 0, 0, -2, -6, -23.6, -19.6, 1)),
    'haas': ((0, 0, 0, 1, 5.7, 11.6, 15.8, 24.6, 29.2),
                (0, 0, 0, 0, 0, -5, -16.7, -13.8, 0.9)),
    'audi': ((-1.8, -5.6, 2, 5, 7.2, 2.6, 5.5, 23.6, 26.4),
                (0, 0, 0, 0, 0, -2, -22.6, -7.6, -2)),
    'cadillac': ((0, 0, 0, 0, -1.1, 7.3, 6.5, 23.5, 10.7),
                (0, 0, 0, 0, 0, -4, -29.6, -16.1, -18.8)),
}


def shoulder(c,grid):
    """Change the vertical span at existing stations. Leave X and the plan rails in place."""
    deltas=OFFSETS[c.id]
    assert len(deltas[0])==len(deltas[1])<=len(grid)-10
    out=grid.copy()
    for i,(row,lift,drop) in enumerate(zip(out,*deltas)):
        if not lift and not drop:continue
        y=row[:,1]
        curve=(np.roll(y,-1)+4.*y+np.roll(y,1))/6.
        y+=drop+(lift-drop)*(y-curve.min())/np.ptp(curve)
        # Replace part of the stretched corner with a circular return
        # in the two cases where the short radius would be too tight.
        if (c.id=='alpine' and 4<=i<=7) or (c.id=='ferrari' and i==4):
            src=grid[i]
            w=curve
            before=(np.roll(src,-1,axis=0)+4.*src+np.roll(src,1,axis=0))/6.
            trial=round_section(src,before[:,2].max(),w.min()+drop,w.max()+lift,77.,-.06)
            rail=(np.roll(trial,-1,axis=0)+4.*trial+np.roll(trial,1,axis=0))/6.
            trial[:,1]=w.min()+drop+(trial[:,1]-rail[:,1].min())*(np.ptp(w)+lift-drop)/np.ptp(rail[:,1])
            trial[:,2]*=before[:,2].max()/rail[:,2].max()
            row+=(trial-row)*(.40 if c.id=='ferrari' else .54)
    # Leave the original pushrod blades in their sockets. Roll the
    # shoulders down at the sides of the last two affected frames, with
    # zero height change at the centre and at the keel.
    rebate={'mercedes':(9.,11.),'ferrari':(21.,23.),'mclaren':(5.,7.),
            'redbull':(13.,16.),'aston_martin':(33.,36.),'rb':(17.,19.),
            'haas':(9.,10.),'audi':(12.,13.)}
    if c.id in rebate:
        k=np.argmin(abs(out[:,0,0]-c.front))
        for row,d in zip(out[k:k+2],rebate[c.id],strict=True):
            u=row[:,2]/row[:,2].max()
            f=(row[:,1]-row[:,1].min())/np.ptp(row[:,1])
            v=np.clip((f-.23)/.61,0.,1.)
            row[:,1]-=d*u*u*v*v*(3.-2.*v)
    return out


# Separate the central ridge from the return at the two flanks. In mm
# from the seated rear section. The end cap stays in place. Two cars
# already agree with the intermediate side probes without a further lift.
RIDGE = {
    'redbull': (0, 0, 3, 37, 41, 12),
    'aston_martin': (0, 1, 8, 22, 19, 3),
    'alpine': (0, 0, -1, -2, 31, 9),
    'williams': (0, 0, 5, 8, 11, 15, 11, 4),
    'audi': (0, 1, 8, 19, 21, 12, 4),
    'cadillac': (0, 0, 0, 0, 14, 4, -6, -10),
    'mercedes': (0, 0, 0, 3, 18, 14, 2),
    'ferrari': (0, 0, 0, 9, 6),
    'rb': (0, 0, 0, 2, 6, 4),
}


# The A526 turns around a short cap. The same stations and the same
# wing seats are used throughout. Deltas in mm, from front to rear.
ALPINE_TOP = (-1., -1.5, -1.25, -.4)
ALPINE_WIDTH = (-23., -12., -3., .35, 0., -1.3)
ALPINE_KEEL = (3.5, -1.05, -2., -5.15, 3.25)


def _spline_lift(rows, deltas, *, lower=False):
    """Move one end of each periodic cubic section, holding the other end."""
    for row,d in zip(rows,deltas):
        y=row[:,1]
        knots=(np.roll(y,-1)+4.*y+np.roll(y,1))/6.
        weight=(y-knots.min())/np.ptp(knots)
        y+=d*(1.-weight if lower else weight)


def _ridge(rows, deltas):
    for row,delta in zip(rows,deltas):
        if not delta:
            continue
        half=row[:,2]/row[:,2].max()
        height=(row[:,1]-row[:,1].min())/np.ptp(row[:,1])
        row[:,1]+=delta*height*(1.-1.35*half*half)


def crown_return(c, net, *, lip=True):
    if c.id not in RIDGE:
        return net
    out=net.copy()
    rounded=lip and c.id=='alpine'
    if rounded:
        _spline_lift(out,ALPINE_TOP)
    _ridge(out,RIDGE[c.id])
    if rounded:
        # Pull in the first three half-widths. The following two stations
        # blend the cheek back into the existing deck above the pylons.
        for row,d in zip(out,ALPINE_WIDTH):
            row[:,2]*=1.+d/row[:,2].max()
        _ridge(out[4:6],(.75,.2))
        _spline_lift(out,ALPINE_KEEL,lower=True)
    return out


# One offset per axial control ring measured aft from the tip. The two
# meridians are controlled independently. The final two terms allow a
# half-width correction and a drop on the outboard part of the lower return.
_LIP_SECTIONS = {
    'mercedes':     ((0, -1, -1, 0, 4, 9), (0, -3.5, -5, -5, -5, -8), (), ()),
    'ferrari':      ((1, 1, 1, 3, 3.5), (0.5, -2, -4, -10, -4.5), (0, 2, 1.2, -4, 0.3, -1.5), ()),
    'mclaren':      ((0, 0, 0, 0.55, -1.2), (0, -2, -3, -3, -6), (), ()),
    'redbull':      ((1, 3, 5, 6, 9), (0.3, 1, 1, 0, 0), (), (0, 0, 1.5, 3, 3)),
    'aston_martin': ((0, 0, 0, 7, 4, -1), (0, 0, 0, 0, 0), (), ()),
    'alpine':       ((2.5, 13, 22.5, 24.5, 1.5, 3.5), (-1.5, 0.85, -0.47, -2.72, 5, 10), (-3, -2, -0.5, 0, -0.35, 0.15), ()),
    'williams':     ((2, 3, 4, 3.4, 2), (-1, -2, -2, -3, 1), (), (0, 0.1, 0.6, 1.2, 1)),
    'rb':           ((4, 3, 7.5, 9, 1, 6), (4, 2, 2.5, 4, 0, -11), (-3, -1, 0), (0, 0, 0, 0, 0, 0.5)),
    'haas':         ((2.4, 3, 3, 4, 3), (-2, -5, -6, 0.2, -1), (-1, -1, -1, -0.15, -0.2, 0), (0, 0, 1, 3, 3.5, 1.5)),
    'audi':         ((0, 0, 0.8, 2.5, 3), (0, 0, 0.5, -3, -4), (0, 0, 0, 0, 0), (0, 0, 0.3, 1, 0.3)),
    'cadillac':     ((3, 4, 2, 0.25, 1.3), (0, -2.5, -4, -6, -7, 0.5), (0, 0, 0, -0.2, -0.48, -0.45, -0.15), ()),
}


def deepen(c, net):
    """Carry the nose volume down to the wing without scaling the entire tub."""
    crown, invert, width, flank = _LIP_SECTIONS[c.id]
    out=net.copy()
    _spline_lift(out,crown)
    _spline_lift(out,invert,lower=True)
    for row,d in zip(out,width):
        if d:
            row[:,2]*=1.+d/row[:,2].max()
    for row,d in zip(out,flank):
        if d:
            z=row[:,2]/row[:,2].max()
            y=row[:,1]
            t=(y-y.min())/np.ptp(y)
            y-=d*z*z*(1.-t)
    return out


# Millimetres. Base relative to XF, sweep, crest, fore-aft radii,
# then one or two probe arms as (drop, reach, vertical offset).
MASTS = {
    'mercedes': (-10.9, -22.3, 746.2, 4.6, 5.3, ((37.8, 82.4, -10.2), (0, 85.4, -10.2))),
    'ferrari': (-122.5, 1.4, 812.6, 7.1, 4.8, ((54.2, 93.7, -12.7), (0, 99.6, -15.1))),
    'mclaren': (-111.3, -17.7, 749.3, 8.8, 6.1, ((32.6, 38.8, -7.4), (0, 72.4, -10.2))),
    'redbull': (-104.8, -25.2, 718, 10.6, 6.8, ((0, 61.8, -9.8),)),
    'aston_martin': (83.4, -26.7, 731.7, 12.4, 8.4, ((0, 65.3, -8.7),)),
    'alpine': (-126.7, -36.9, 762.7, 10.6, 4.8, ((0, 67.7, -15.2),)),
    'williams': (-163.5, -13.0, 690.5, 10.4, 6.1, ((0, 104.7, -18.7),)),
    'rb': (-87.7, -32.4, 800.4, 4.1, 3.9, ((0, 98.7, -10.8),)),
    'haas': (-139.3, -20.4, 805.7, 8.4, 5.9, ((61.8, 105, -15.8), (0, 110.8, -16.9))),
    'audi': (-85.2, -114.6, 806, 13.6, 7.9, ((0, 111.5, -11.5),)),
    'cadillac': (80.2, -26.3, 773.9, 7.2, 5.1, ((0, 70.7, -8.1),)),
}


def instrument(a,c,upper):
    offset,sweep,crest,base,stem,arms=MASTS[c.id]
    x=c.front+offset
    y=np.interp(x,upper[:,0],upper[:,1])
    lift=crest-y
    assert lift>44.
    ferrule={'rb':21.6,'alpine':14.2,'audi':16.8,'aston_martin':16.}.get(c.id,max(10.,base*1.35))
    height={'rb':.37,'alpine':.76,'audi':.48,'aston_martin':.31}.get(c.id,.115)
    def at(h):return x+sweep*h/lift
    def frame(h,r,w,shift=0):
        return (y+h,at(h)-r+shift,at(h)+r+shift,w)
    t=height*lift
    boot=[frame(u,r*ferrule,max(3.,r*6.)) for u,r in
          ((-10.,.93),(-2.5,1.04),(2.,1.),(.61*t,.78),(.94*t,.62),(t,.5))]
    a.loft('Instrument mast collar',6,boot,.66,14,axis=1,steps=3)
    a.pieces[-1].packed_fan=True
    # Long elliptical section at the foot, short curved elbow at the
    # crown. The aperture at the end of each arm is built separately.
    blade=[]
    for d,r,w,k in ((4.8,base,3.75,0.),(.21*lift,base*.96,3.48,0.),
                    (.66*lift,stem*1.11,3.01,0.),(lift-14.,stem,2.82,0.),
                    (lift-6.,stem*1.14,2.69,-.28*stem),
                    (lift+.24,stem*1.18,2.54,-.77*stem),
                    (lift+2.25,stem*.96,1.82,-1.19*stem)):
        blade.append(frame(d,r,w,k))
    a.loft('Pitot stem',7,blade,.75,16,axis=1,steps=4)
    a.pieces[-1].packed_fan=True
    for drop,reach,dy in arms:
        head=np.array([at(lift-drop),crest-drop,0.])
        d=np.array([-reach,dy,0.])
        tip=head+d
        direction=d/np.linalg.norm(d)
        heel=head+(.65 if drop else .33)*stem*direction
        a.rod('Pitot sensor',7,tip-direction*6.,heel,2.32,3.12 if drop else 2.55,14)
        a.rod('Pitot aerial tip',0,tip,tip-direction*10.,2.67,2.4,10)
