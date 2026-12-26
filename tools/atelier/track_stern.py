"""Rear crash structure, warning lamps, tailpipe and structural braces.

Local coordinates in mm. X increases rearwards, Y up and Z across the
car. The rear-wheel plane is XR. XDIF belongs to the final drive and is
not the same datum. The tail volume, central lamp height and exhaust
envelope follow FIA 2026 Section C, C3.9, C3.11.3, C13.7 and C14.3.
Reconstruction of external geometry, not an impact-tested component.

See the Formula 1 technical comparison of 19 February for the two Ferrari
configurations, and Matt Somerfield's Sakhir rear views of six cars.
Dimensions not published by the teams are inferred from photographs.
"""
from dataclasses import dataclass
import math

import numpy as np

from geometry import Assembly, Piece, section
from track_floor import SCHEDULE
from track_plank import DATUM, XR


@dataclass(frozen=True)
class Rear:
    # Offset from XR, centre height and outside radius at the pipe mouth.
    differential: float
    outlet_y: float
    outer_r: float
    # Horizontal brace, half-section height, stay pickup and surround type.
    brace_x: float
    brace_h: float
    stay_z: float
    mask: str = 'carbon'


# The Ferrari and Haas transmissions put the final drive aft of the axle.
# The others use bounded fits to the profile reference, not manufacturer
# gearbox dimensions. Shape and stance of the lower body mask the datums.
REARS = {
    'mercedes':     Rear(-60,483,47.5,2253,18.6,261),
    'ferrari':      Rear( 60,491,47.5,2247,18.9,235),
    'mclaren':      Rear(-60,489,48.0,2224,18.6,246,'papaya'),
    'redbull':      Rear(-60,504,55.5,2221,17.6,248,'yellow'),
    'aston_martin': Rear(-60,493,49.5,2194,16.2,259),
    'alpine':       Rear(-60,513,47.5,2259,17.4,252,'camera'),
    'williams':     Rear(-60,494,48.0,2185,16.8,238,'lens'),
    'rb':           Rear(-60,505,54.0,2248,17.7,264,'lime'),
    'haas':         Rear( 60,491,47.5,2220,16.8,243),
    'audi':         Rear(-60,497,50.0,2225,18.1,234),
    'cadillac':     Rear(-32,491,47.5,2239,18.6,258),
}
MOUTH=XR+395.
ELEVATION=math.radians(1.7)
WALL=1.72


def _rolled(a,name,mat,rows,steps=2,around=1,lining=()):
    """One closed, doubly periodic spline surface. No solid end caps."""
    a.pieces.append(Piece(name,a.group,mat,'periodic',
                          (np.asarray(rows,float),steps,around),lining))


def _pipe_ring(spec,d,r,n):
    # Compensate the small contraction of a circular cubic control ring.
    radius=r*3./(2.+math.cos(math.tau/n))
    u=np.arange(n)*math.tau/n
    s,t=math.sin(ELEVATION),math.cos(ELEVATION)
    dy=radius*np.sin(u)
    return np.column_stack((MOUTH-d*t-s*dy,
                            spec.outlet_y-d*s+t*dy,radius*np.cos(u)))


def _exhaust(a,r):
    # The 370 mm bore is a through opening. A dark liner turns into the
    # metallic rolled outlet and returns to its upstream edge as one solid.
    R=r.outer_r
    inner=R-WALL
    path=[(402.,inner),(399.,inner),(390.,inner),(336.,inner),
          (214.,inner),(96.,inner),(22.,inner),(3.,inner),
          (.68,inner),(.12,inner+.26),(0.,inner+.55),(0.,R-.53),
          (.09,R-.23),(.46,R),(3.8,R),(19.,R),(69.,R),(168.,R),
          (286.,R),(385.,R),(400.,R),(403.,R),(404.,R-.3),
          (404.,inner+.24),(403.6,inner)]
    _rolled(a,'Exhaust outlet',28,[_pipe_ring(r,d,rad,32) for d,rad in path],
            2,2,lining=((8,8),(13,7)))
    # Low welded seams are visible on both the silver and oxidised pipes.
    for d in (12.5,59.):
        weld=[(d-1.10,R-.42),(d-1.07,R+.09),(d-.65,R+.45),
              (d+.13,R+.57),(d+.78,R+.44),(d+1.09,R+.03),
              (d+1.12,R-.38),(d+.28,R-.57)]
        _rolled(a,'Exhaust seam',28,[_pipe_ring(r,x,rad,32) for x,rad in weld],2,1)

    # A single central support straddles the gap between the crash
    # structure and the tailpipe. The upper shoe contacts the outer wall
    # but does not span the bore.
    x=MOUTH-29.
    low=DATUM+372.5
    high=r.outlet_y-(MOUTH-x)*math.tan(ELEVATION)-R/math.cos(ELEVATION)
    a.loft('Exhaust mount foot',6,[
        (low-3.4,x-10.4,x+10.4,7.6),(low+1.6,x-9.7,x+9.7,6.5),
        (low+3.8,x-5.8,x+5.8,4.94),(low+5.7,x-4.3,x+4.3,4.28)
    ],.51,12,axis=1,steps=2,around=1)
    a.rod('Exhaust stay',7,(x,low+2.,0.),(x,high-1.3,0.),2.28,2.16,10)
    a.rod('Exhaust adjuster',6,(x,high-10.2,0.),(x,high-3.7,0.),4.04,4.04,6)
    a.loft('Exhaust saddle',6,[
        (high-6.5,x-4.1,x+4.1,4.1),(high-2.4,x-6.9,x+6.9,5.6),
        (high-.52,x-12.1,x+11.7,6.33),(high+.82,x-12.1,x+11.7,6.3)
    ],.42,12,axis=1,steps=2,around=1)


def _box_section(x,low,high,w):
    # Rounded shoulders, tapered lower corners and a flat carrier land.
    h=high-low
    yz=[(high,0.),(high,.58*w),(high-.18,.73*w),(high-1.9,.81*w),
        (high-.041*h,.906*w),(high-.108*h,.968*w),(high-.213*h,w),
        (high-.43*h,w),(low+.36*h,w),(low+.254*h,.977*w),
        (low+.190*h,.911*w),(low+.094*h,.782*w),
        (low+.037*h,.688*w),(low+1.3,.592*w),(low,.448*w),(low,0.)]
    return [(x,y,z) for y,z in yz]+[(x,y,-z) for y,z in yz[-2:0:-1]]


def _structure(a,c,r,diff):
    y=DATUM+372.5
    path=[(-38.,154.,y-13.,109.),(-21.,151.,y-7.,113.),
          (28.,149.,y-2.,116.),(92.,152.,y,118.),
          (164.,164.,y+.025,115.),(228.,185.,y,109.),
          (281.,203.,y,102.),(325.,215.,y,97.),
          (385.,221.,y,89.),(455.,224.,y,83.),
          (540.,226.,y,76.),(611.,227.,y,68.),
          (679.,227.,y,61.),(731.,228.,y,56.9),
          (746.,229.,y,56.1),(749.,229.,y-.25,55.8),
          (750.,230.4,y-1.65,54.7)]
    a.skin('Crash box',19 if c.id=='williams' else 0,
           [_box_section(diff+x,b,t,w) for x,b,t,w in path],3,2)
    # Two actual structural braces, not a second aero beam under the foil.
    # The section has a symmetric major chord and lies within 100x375x40.
    x=r.brace_x
    yc=DATUM+330.
    for side in (-1.,1.):
        a.loft('Rear wing brace',0,[
            (side*49.,yc-r.brace_h,yc+r.brace_h,42.,x),
            (side*83.,yc-r.brace_h,yc+r.brace_h,43.,x),
            (side*144.,yc-r.brace_h,yc+r.brace_h,44.,x),
            (side*280.,yc-r.brace_h,yc+r.brace_h,43.,x),
            (side*340.,yc-r.brace_h,yc+r.brace_h,42.,x),
            (side*361.,yc-r.brace_h,yc+r.brace_h,41.,x)
        ],.71,18,axis=2,steps=2,around=1)

    # The diagonal floor stays are separate from the central pipe support.
    # They terminate on the aft mould line instead of projecting into air.
    height=SCHEDULE[c.id][-2]
    for side in (-1.,1.):
        base=np.array([2038.,height+2.8,side*r.stay_z])
        head=np.array([2080.,394.,side*(92. if r.differential>0. else 78.)])
        axis=(base-head)/np.linalg.norm(base-head)
        a.rod('Diffuser stay',7,head,base,1.82,1.67,n=8)
        a.rod('Diffuser stay ferrule',6,head-3.5*axis,head+25.*axis,3.95,3.08,n=10)
        a.rod('Diffuser stay ferrule',6,base+2.*axis,base-14.*axis,3.56,2.88,n=10)
        # The diagonal stay needs a positive clevis on the raised
        # diffuser roof, not a bare cable disappearing into the skin.
        x,h,z=base
        a.loft('Diffuser anchor pad',0,[
            (h-9.,x-24.,x+4.3,9.4,z),(h+4.,x-25.,x+5.,9.3,z),
            (h+6.,x-24.,x+4.7,8.7,z),(h+7.2,x-20.,x+3.8,7.5,z)],
            .53,14,axis=1,steps=3,around=1)
        a.rod('Diffuser anchor seat',6,base+axis*1.23,base-axis*9.7,6.82,5.45,12)
        a.rod('Diffuser stay adjuster',6,base-axis*14.1,base-axis*23.8,3.46,3.4,6)
        a.rod('Diffuser locking screw',7,(x-15.,h+4.,z),(x-15.,h+8.,z),4.32,4.05,12)
        a.rod('Diffuser screw socket',8,(x-15.,h+7.2,z),(x-15.,h+8.28,z),2.52,2.42,6)
        a.rod('Diffuser upper collet',7,head-axis*2.1,head+axis*6.8,5.77,5.12,10)


def _lamp(a,r,diff):
    """Elliptic RIS lamp and mounting plate in the static red display state.

    The alternating lens layout is counted in the Bahrain photographs.
    The rear camera was fitted on some cars. Covered centres have the
    corresponding retaining screws or speedmark instead.
    """
    f=diff+750.
    y=DATUM+300.
    a.loft('Rain light housing',0,[
        (f-6.1,y-63.7,y+68.6,51.3),(f-2.,y-65.7,y+69.8,51.94),
        (f+.61,y-65.8,y+70.2,51.74),(f+1.7,y-64.1,y+69.4,50.1)
    ],.36,20,steps=3,around=2)
    accent=r.mask in ('lime','yellow','papaya')
    a.loft('Rain light backplate',19 if accent else 6,[
        (f-.17,y-61.8,y+62.1,46.),(f+.59,y-63.3,y+63.3,47.9),
        (f+2.71,y-63.3,y+63.3,47.9),(f+3.34,y-61.5,y+61.5,46.1)
    ],.39,20,steps=2,around=2)
    if r.mask=='lime':
        a.loft('Rain light liner',0,[(f+1.8,y-59.,y+59.,44.),(f+3.77,y-58.,y+58.,43.5)],
               .4,20,steps=2,around=2)
    # The ring and its aperture are modelled as a continuous sleeve.
    track=[(2.26,49.8,37.1),(2.55,51.8,39.4),(3.97,51.88,39.44),
           (4.81,51.73,39.25),(5.08,50.76,38.7),(5.09,46.,35.6),
           (5.08,35.,24.6),(5.01,32.6,21.6),(4.6,31.93,21.2),
           (2.81,31.96,21.19),(2.32,32.71,22.4),(2.3,39.4,29.)]
    _rolled(a,'Warning ring',7,[section(f+u,y-h,y+h,w,power=1.,n=32)
            for u,h,w in track],2,2,lining=((2,6),))

    # Place caps on equal arc intervals. The inactive set is silver grey.
    phi=np.linspace(0.,math.tau,1041)
    ellipse=np.array([-42.15*np.cos(phi),30.41*np.sin(phi)])
    along=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(ellipse,axis=1),axis=0))]
    for i in range(26):
        t=np.interp(i*along[-1]/26.,along,phi)
        yy=y-42.15*math.cos(t)
        zz=30.41*math.sin(t)
        active=i%2==0
        # Real concentric reflector chambers. The 8.2 mm rim leaves
        # daylight between adjacent lenses even on the tightest curve.
        # The darker rolled face returns into the carrier, and only the
        # alternating, domed emitters carry the red display material.
        bezel=((4.31,3.88),(4.86,4.10),(5.40,4.13),(6.43,4.11),
               (6.87,3.95),(7.01,3.76),(7.02,3.48),(6.93,3.32),
               (6.66,3.15),(5.51,2.94),(4.79,2.98),(4.36,3.08))
        _rolled(a,'RIS optical well',8,
               [section(f+u,yy-h,yy+h,h,zz,power=1.,n=12) for u,h in bezel],
               1,1,lining=((4,7),(8,6)))
        path=((8.0,.82),(7.94,1.43),(7.79,2.04),(7.36,2.73),
              (6.94,3.03),(5.92,3.08),(5.04,3.04),(4.52,2.81))
        a.skin('Rain light' if active else 'Rain light optic',7,
               [section(f+u,yy-h,yy+h,h,zz,power=1.,n=12) for u,h in path],
               2,1,lining=((5,12 if active else 6),))
    # Compressed gasket between the painted surround and the weather
    # cover. Keep the camera opening and team-specific mask accessible.
    gasket=((2.25,62.1,46.9),(3.14,63.1,47.8),(3.59,62.8,47.6),
            (3.91,62.1,46.81),(3.82,60.92,45.39),(3.37,60.63,45.17),
            (2.82,60.57,45.08),(2.24,61.05,45.75))
    _rolled(a,'RIS perimeter seal',8,[section(f+d,y-h,y+h,b,power=.39,n=24)
            for d,h,b in gasket],2,1)
    centre=19 if r.mask=='papaya' else 0
    a.loft('RIS camera cover',centre,[
        (f+2.42,y-32.44,y+32.44,21.57),
        (f+3.69,y-32.97,y+32.97,21.8),
        (f+5.23,y-32.47,y+32.47,21.4)],1.,24,steps=2,around=2)
    if r.mask=='camera':
        a.box('Rear camera frame',6,f+5.27,y-4.,0.,2.46,18.2,18.2)
        a.rod('Rear camera glass',8,(f+5.49,y-4.,0.),(f+7.54,y-4.,0.),7.44,6.49,14)
    elif r.mask=='lens':
        a.rod('Rear camera glass',8,(f+4.69,y+12.,0.),(f+6.46,y+12.,0.),6.23,5.52,14)
    if r.mask!='papaya':
        for dy,dz in ((24.,0.),(-15.,-12.8),(-15.,12.8)):
            a.rod('RIS cover fastener',6,(f+4.24,y+dy,dz),(f+5.86,y+dy,dz),2.68,2.41,8)
    for dy,z in ((56.9,32.3),(-57.2,-32.6)):
        a.rod('RIS frame fastener',6,(f+2.15,y+dy,z),(f+4.13,y+dy,z),3.08,2.92,10)


def _deflector(a,c,week,haas_china):
    """Sakhir 11 February (two raised ends) and 18 February (one vane).

    The separate Haas option is based on the shorter Shanghai concept.
    The car-specific floor mouldings remain untouched in both variants.
    """
    ferrari=c.id=='ferrari'
    if not ferrari and not (haas_china and c.id=='haas'):
        return
    if ferrari and week==1:
        for s in (-1.,1.):
            # Discrete carbon returns on the two shoulders, with the
            # full outlet width left open between the vertical blades.
            a.loft('Exhaust corner winglet',0,[
                (392.,2108.,2162.,17.,s*71.),
                (405.,2112.,2161.,18.6,s*72.),
                (413.,2122.,2153.,20.4,s*73.),
                (425.,2130.,2143.,21.8,s*73.),
                (440.,2136.,2140.,22.3,s*72.),
                (447.,2137.,2139.7,22.1,s*71.)
            ],.3,16,axis=1,steps=3,around=1)
        return
    # Deflect the plume *behind* the pipe. The upper lip, carbon sides
    # and triangular return are separate solids with seated joints.
    x,h,w=(2146.,486.,102.5) if ferrari else (2167.,451.,94.)
    d=h-405.
    a.loft('Exhaust vane root',0,[
        (389.,x+3.,x+57.,w-10.),(404.,x+1.,x+46.,w-3.),
        (405.+d*.22,x+.5,x+32.,w),(405.+d*.41,x+.4,x+16.,w),
        (405.+d*.54,x+.53,x+7.1,w)
    ],.31,18,axis=1,steps=3,around=2)
    a.loft('Exhaust vane shield',28,[
        (405.+d*.37,x,x+19.,w-.4),(405.+d*.48,x,x+12.,w+.07),
        (405.+d*.63,x+.02,x+6.84,w+.12),(h-4.1,x+.13,x+3.16,w),
        (h,x+.25,x+2.37,w-.12)
    ],.23,20,axis=1,steps=3,around=2)
    a.loft('Exhaust vane spine',0,[
        (402.,x+3.,x+122.,49.7),(409.,x+2.,x+108.,49.),
        (405.+d*.30,x+2.,x+77.,39.7),(405.+d*.69,x+1.67,x+36.,20.1),
        (h-6.,x+1.7,x+10.6,6.13),(h-1.,x+1.4,x+4.9,3.95)
    ],.52,16,axis=1,steps=3,around=1)


_LEGACY={'Crash box','Rain light housing','Rain light','Exhaust outlet',
         'Exhaust stay','Exhaust heat shield','Exhaust winglet','Exhaust winglet strut'}


def form(a,c,*,sf26_week=1,haas_china=False):
    """Build after track_tail.form, retaining endplates and their lamps.

    Skip running_gear.tail in assembly.shared for TRACK. This routine never
    reads the shared block. Unrelated Race, showroom and floor parts remain.
    """
    if sf26_week not in (1,2):
        raise ValueError('Bahrain week must be 1 or 2')
    if any(p.name=='Warning ring' for p in a.pieces):
        return
    r=REARS[c.id]
    diff=XR+r.differential
    add=Assembly()
    add.group=0
    _structure(add,c,r,diff)
    _exhaust(add,r)
    _lamp(add,r,diff)
    _deflector(add,c,sf26_week,haas_china)
    a.pieces[:]=[p for p in a.pieces if p.name not in _LEGACY]+add.pieces
