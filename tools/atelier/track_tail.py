"""Corner-mode rear wings for the measured eleven-car grid.

Call form(a, car) once after the legacy tailplane and before wheel mounting.
Coordinates are estimated millimetres (X aft, Y up, Z across). Every profile
is a separate closed spline solid. This is a display reconstruction, not a
compliance declaration, actuator drawing or moving aero simulation.

Sources used to identify the topology: 2026 FIA Section C, C3.11 and
Appendix C2 sections 30, 32 and 33; team submissions for Australia; the
Sakhir montages and the trackside photographs cited by oblique.json.
"""
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from geometry import Assembly, periodic
from track_aperture import rear_height
from track_setup import PROFILES


@dataclass(frozen=True)
class Tail:
    # Lower flap nose, sweep at the shoulder, mainplane rise, span exponent,
    # fraction of flap chord below first seam, fraction of lift in first flap.
    chord: tuple
    # Control pod nose and tail, height above endplate, depth, nose roundness.
    hood: tuple
    # Half spacing of support pylons at the wing, separator and hanger sites,
    # Gurney return. Paired sites are mirrored across Z=0.
    support: int
    stops: tuple
    hangers: tuple
    lip: float
    # Lower post spacing near the outlet, and two rising half-stations.
    dogleg: tuple = ()


# A single actuator sits over two mounts. The spacing is not an actuator count.
# Front/upper contour differences are taken from the two camera studies.
TAIL = {
    'mercedes': Tail((2143, 13, 8.7,2.18,.536,.492), (1912,2086,51,62,.68), 67,(121,426),(119,441),5.6,(65,67,67)),
    'ferrari':  Tail((2148, 24,10.5,2.19,.554,.506), (1922,2145,39,59,.51), 99,(158,439),(214,469),7.1,(86,97,99)),
    'mclaren':  Tail((2158, -5, 9.2,1.84,.521,.476), (1912,2133,72,63,.58), 91,(113,424),(135,444),5.8,(74,83,91)),
    'redbull':  Tail((2155,  9, 9.3,1.91,.546,.499), (1923,2144,33,61,.58), 69,(124,423),(101,464),7.4,(69,69,69)),
    'aston_martin': Tail((2149,18,8.8,2.26,.528,.504),(1912,2079,78,72,.77),65,(109,416),(268,476),7.6),
    'alpine':   Tail((2169,  8, 9.1,2.03,.517,.456), (1912,2171,43,69,.55), 96,(128,441),(160,473),8.4,(71,82,93)),
    'williams': Tail((2148, -7, 8.4,1.89,.535,.489), (1913,2075,29,55,.43), 79,(119,433),(245,469),7.2),
    'rb':       Tail((2142, 23, 8.3,1.94,.543,.475), (1926,2104,55,58,.79), 68,(136,438),(93,461),6.1,(69,69,69)),
    'haas':     Tail((2159,  8, 6.4,1.82,.521,.511), (1912,2087,54,71,.71), 83,(124,436),(138,447),5.8),
    'audi':     Tail((2162, -2, 8.6,2.20,.535,.453), (1912,2088,69,59,.66), 89,(117,436),(114,411),6.4),
    'cadillac': Tail((2148, 13, 8.7,2.31,.548,.478), (1921,2112,57,64,.83), 79,(134,437),(101,337),5.5),
}

SPAN = 557.
HINGE = 532.
SPLIT = .65
TARGET = 10.18

# A rolled leading edge, modest advance of maximum thickness and a fine,
# closed tail. Cubic periodic poles triangulate and loft from the same data.
_F = np.array([0,.004,.016,.045,.096,.18,.31,.48,.653,.811,.925,.985,1.])
_H = np.array([0,.192,.374,.567,.743,.913,1.,.887,.638,.361,.151,.039,0.])
_F = np.r_[_F,_F[-2:0:-1]]
_H = np.r_[_H,-_H[-2:0:-1]]


def _foil(z, x0, y0, x1, y1, gauge, bow):
    x = x0 + (x1-x0)*_F
    y = y0 + (y1-y0)*_F*(1.-bow*(1.-_F)) + gauge*_H
    return np.column_stack((x,y,np.full(len(_F),z)))


@lru_cache(None)
def _edges():
    # The open slot lies between the trailing 20% of one spline section
    # and the rolled leading edge of the next. Sample both sides of each.
    b = periodic(len(_F),6)[0]
    i = len(b)//2
    return b[i-20:i+21], b[np.arange(-22,23)]


def _gap(low, high):
    a,b = _edges()
    p = a @ low[:,:2]
    q = b @ high[:,:2]
    d = p[:,None,:]-q[None,:,:]
    k = np.einsum('ijk,ijk->ij',d,d)
    return float(np.sqrt(k.min()))


def datum(c):
    # Freeze just the stations used in this assembly. No input mesh or
    # external image participates in the profile or material calculation.
    profile=PROFILES[c.id]
    lead,end=profile.wing[:2]
    return (c.id, rear_height(profile), max(1878,lead), end, *c.aero[1:3])


@lru_cache(maxsize=1024)
def section(key,z):
    team,top,lead,end,bow,sweep=key
    t=TAIL[team]
    entry,shift,rise,power,mix,fraction=t.chord
    q=abs(z)/SPAN
    q2=q*q
    # The two shortened endplates require an earlier exit close to
    # the outside edge, without shortening the centre of the flap.
    x0=1919+q2*(.36*sweep+9)
    x0+=max(0.,lead+7-(1919+.36*sweep+9))*q2*q2
    x0=max(1911.,x0)
    x1=2372+q2*(.32*sweep-7)-q2*q2*max(0.,2372+.32*sweep-7-(end-10))
    y0=top-143.2+(36+.36*bow)*q**power
    bend=.43*(.29*bow-15)
    y1=top-8.+bend*q2-(4.2+max(0.,bend))*q**6
    xa=entry+shift*q2
    ym=y0+rise*(1.-.41*q2)
    main=_foil(z,x0,y0,xa+11.8,ym,10.75-.98*q2,.053)
    # Put the two gaps into the *surfaces*, not the nominal camber lines.
    # Solve their local clearance after accounting for finite edge radii,
    # spanwise loading and overlap. The terminals stay on the fitted datum.
    xe=xa+mix*(x1-xa)+4.35
    ya=ym+12.6
    for _ in range(3):
        ye=ya+fraction*(y1-ya-10.)
        first=_foil(z,xa,ya,xe,ye,5.57-.62*q2,.186)
        ya+=(TARGET-_gap(main,first))*1.03
    xb=xe-8.7
    yb=ye+10.2
    for _ in range(3):
        last=_foil(z,xb,yb,x1,y1,4.93-.48*q2,.097)
        yb+=(TARGET-_gap(first,last))*1.10
    return main,first,last


def _blades(a, key):
    # A fixed outer shoulder and a small open cut on either end of each
    # movable foil. They are visually and mechanically separate solids.
    a.skin('Rear wing main plane',10,
           [section(key,z)[0] for z in np.linspace(-SPAN,SPAN,25)],2,2)
    for i,tag in ((1,'Lower rear flap'),(2,'Active rear flap')):
        a.skin(tag,10,[section(key,z)[i] for z in np.linspace(-HINGE,HINGE,25)],2,2)
        for s in (-1,1):
            stations = np.linspace(HINGE+SPLIT,SPAN,4)*s
            a.skin(tag+' shoulder',10,[section(key,z)[i] for z in stations],3,2)


class Skin:
    """Read the surfaces on the actual spline, including transverse bow."""
    def __init__(self,piece):
        poles,steps,around=piece.data
        # The inboard station spacing is small. Interpolation uses a finer
        # chordwise sampling than the display to seat the small inserts.
        from geometry import axial
        w=axial(len(poles),max(steps,3))[0]
        sections=(w@poles.reshape(len(poles),-1)).reshape(len(w),-1,3)
        self.z=sections[:,0,2]
        self.xy=periodic(poles.shape[1],6)[0]@sections[:,:,:2]

    def at(self, z):
        i=max(0,min(len(self.z)-2,int(np.searchsorted(self.z,z))-1))
        a=np.clip((z-self.z[i])/(self.z[i+1]-self.z[i]),0.,1.)
        return self.xy[i]*(1-a)+self.xy[i+1]*a

    def point(self,x,z,upper=True):
        row=self.at(z)
        mid=len(row)//2
        p=row[:mid+1] if upper else np.concatenate((row[:1],row[:mid-1:-1]))
        return float(np.interp(x,p[:,0],p[:,1]))

    def normal(self,x,z):
        n=np.array([self.point(x-1,z)-self.point(x+1,z),2.,
                    self.point(x,z-1)-self.point(x,z+1)])
        return n/np.linalg.norm(n)


def _pillars(a,t,surface):
    # Two blades land in the crash box shoulder. Their shallow dogleg
    # clears the exhaust before converging towards the underside of the
    # mainplane. The visible post spacing is independent of the actuator.
    # Additional head-on evidence from Sakhir (Hughes and Somerfield)
    # constrains the post spacing around the exhaust independently of the
    # wing tip or the wheelbase. The AMR26 rear wishbone mounts directly
    # in the unmodified high dogleg via its existing transverse pin.
    offset=t.support
    foot,waist,neck=t.dogleg or (94.,max(91,offset),.45*offset+51.75)
    shoulder=.85*offset+(.15*neck if t.dogleg else 13.75)
    for s in (-1,1):
        roof=surface.point(1997,s*offset,False)+4.4
        a.loft('Rear pylon',0,[
            (300,1914,2055,8.98,59.1*s),(321,1902,2051,9.2,61*s),
            (342,1888,2037,9.4,min(84.,foot)*s),(375,1883,2028,9.3,min(92.,foot)*s),
            (423,1886,2028,9.4,foot*s),(483,1882,2027,9.5,waist*s),
            (591,1908,2034,8.7,neck*s),
            (707,1933,2030,7.8,shoulder*s),
            (roof-8,1945,2046,7.32,offset*s),(roof,1955,2040,7.2,offset*s)
        ],.56,14,axis=1,steps=4,around=2)


def _pad(a,name,mat,z,x,y0,y1,w0,w1,d):
    # A compact transverse bearing. The two pads meet in the slot, the
    # small penetration at the outer ends is wholly inside each skin.
    a.loft(name,mat,[(y0,x-w0,x+w0,d,z),
        (y0+(y1-y0)*.21,x-w0,x+w0,d,z),
        (y1-(y1-y0)*.22,x-w1,x+w1,d,z),
        (y1,x-w1,x+w1,d,z)],.46,10,axis=1,steps=3,around=1)


def _head(a,surface,x,z,r):
    pos=np.array([x,surface.point(x,z),z])
    n=surface.normal(x,z)
    a.rod('Flap bearing land',0,pos-1.65*n,pos+.43*n,r,r*.943,12)
    a.rod('Flap pivot ring',7,pos+.15*n,pos+.84*n,r*.819,r*.763,14)
    a.rod('Flap pivot socket',8,pos+.49*n,pos+1.08*n,r*.438,r*.397,6)


def _seat(a,surface,x,z,r):
    # Captive fastener on the shoulder of the stop or hanger. A single
    # turned seat with an inset recess and a pale metallic annulus.
    from geometry import basis
    pos=np.array([x,surface.point(x,z),z])
    n=surface.normal(x,z)
    v,w=basis(n)
    phi=np.arange(14.)*(np.pi/7.)
    radial=np.cos(phi)[:,None]*v+np.sin(phi)[:,None]*w
    def ring(d,k):
        return pos+d*n+r*k*radial
    a.skin('Flap anchor seat',0,[
        ring(.44,.31),ring(.49,.39),ring(.83,.42),ring(.94,.49),
        ring(.94,.67),ring(.83,.73),ring(.55,.78),ring(.51,.92),
        ring(.49,1.),ring(.27,1.03),ring(-.27,1.04),ring(-1.49,.96)
    ],steps=2,around=1,lining=((2,8),(5,7)))


def _separators(a,t,main,first,last):
    for s in (-1,1):
        for pos in t.stops:
            z=s*pos
            x=.5*(main.at(z)[:,0].max()+first.at(z)[:,0].min())
            low=main.point(x,z)
            high=first.point(x,z,False)
            mid=.5*(low+high)
            _pad(a,'Rear separator foot',0,z,x,low-1.65,mid+.065,6.68,4.68,3.47)
            _pad(a,'Rear separator stop',7,z,x,mid-.065,high+1.88,4.68,6.52,3.47)
            _seat(a,first,x+5.75,z,6.75)
        for pos in t.hangers:
            z=s*pos
            x=.5*(first.at(z)[:,0].max()+last.at(z)[:,0].min())
            low=first.point(x,z)
            high=last.point(x,z,False)
            _pad(a,'Flap hinge',0,z,x,low-1.78,high+1.92,6.25,6.12,2.92)
            a.rod('Flap hinge pin',6,(x,.5*(low+high),z-3.81),
                  (x,.5*(low+high),z+3.81),2.36,2.36,n=12)
            _seat(a,first,x-11.47,z,6.83)
            _head(a,last,x+7.60,z,7.24)


def _ends(a,t,last):
    # Both journals are on one fixed lateral axis. A short spindle bridges
    # the cut without painting a stripe across the whole wing.
    edge=last.at(HINGE)
    x=edge[:,0].min()+.36*np.ptp(edge[:,0])
    y=.5*(last.point(x,HINGE)+last.point(x,HINGE,False))
    for s in (-1,1):
        _seat(a,last,x,s*524,6.92)
        a.rod('Flap trunnion',0,(x,y,s*521.3),(x,y,s*531.75),9.7,8.4,n=14)
        from track_motion import hinge
        hinge(a,(x,y),HINGE+SPLIT*.5,s)
        a.rod('Wing pivot',7,(x,y,s*525.4),(x,y,s*573.81),5.14,n=14)
        a.rod('Pivot retainer',6,(x,y,s*570.4),(x,y,s*575.3),7.64,7.28,n=12)
    trim=[]
    for z in np.linspace(-HINGE+.8,HINGE-.8,25):
        u=last.at(z)[:,0].max()-2.37
        h=last.point(u,z)
        trim.append((z,h-1.26,h+t.lip,1.24,u))
    a.loft('Flap Gurney',0,trim,.44,10,axis=2,steps=2,around=1)


def _actuator(a,key,t,main,first,last):
    team,top=key[:2]
    start,end,rise,depth,rounding=t.hood
    crown=top+rise
    x=start+42.
    # A single spine, or two thin legs under the shared AMR26 casing.
    for z in ((-11.,11.) if team=='aston_martin' else (0.,)):
        root=main.point(x,z)
        cap=crown-depth*.41
        h=3.71 if z else 8.7
        a.loft('Wing control bridge',0,[
            (root-5.,x-23.,x+31.,h*1.22,z),
            (root+8.,x-21.,x+29.,h*1.14,z),
            (root+.42*(cap-root),x-22.,x+23.,h*.96,z),
            (root+.71*(cap-root),x-29.,x+22.,h*.91,z),
            (cap-18.,x-32.,x+28.,h,z),
            (cap,x-29.,x+37.,h*1.13,z)
        ],.57,14,axis=1,steps=3,around=1)
    body=[]
    for u,high,low,w in (
        (0.,.55,.73,.36),(.037,.29,.86,.67),(.125,.104,.953,.928),
        (.31,.012,1.,1.),(.557,0.,.991,.969),(.819,.04,.914,.926),
        (.947,.064,.859,.811),(.99,.107,.827,.758),(1.,.17,.794,.652)):
        if team=='cadillac':
            high+=.194*(1.-u)**1.5-.134*u
        if team in ('redbull','rb'):
            high+=.115*(1.-u)
        if team in ('williams','ferrari'):
            high+=.171*u*u
        body.append((start+(end-start)*u,crown-depth*low,crown-depth*high,19.42*w))
    a.loft('Active wing servo',15 if team=='aston_martin' else 0,
           body,rounding,16,steps=3,around=2)

    from track_motion import drive,joint
    drive(a,team,joint(team,top,t,first,last,HINGE),first)


_REPLACED = {
    'Rear wing main plane','Active rear flap','Rear pylon','Wing pivot',
    'Pivot retainer','Flap hinge','Active wing servo','Flap bearing land',
    'Flap pivot ring','Flap pivot socket','Flap Gurney','Wing control bridge',
    'Control bridge spindle','Flap linkage','Flap actuator shoe',
}


def form(a,c):
    """Replace only the old rear foils and their hardware, retaining the walls.

    Can be called before or after track_endplates.form. The legacy calls
    wing_pivots and active_links are unnecessary when this module is used.
    """
    if any(p.name=='Lower rear flap' for p in a.pieces):
        return
    key=datum(c)
    t=TAIL[c.id]
    add=Assembly()
    add.group=2
    _blades(add,key)
    main,first,last=(Skin(next(p for p in add.pieces if p.name==name)) for name in
                    ('Rear wing main plane','Lower rear flap','Active rear flap'))
    _pillars(add,t,main)
    _separators(add,t,main,first,last)
    _ends(add,t,last)
    _actuator(add,key,t,main,first,last)
    a.pieces[:]=[p for p in a.pieces if not (p.group==2 and p.name in _REPLACED)]+add.pieces
