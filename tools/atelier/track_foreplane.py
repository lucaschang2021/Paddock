"""Stationary front-wing assemblies for ten 2026 circuit studies.

Call form(a, c) after track_endplates.form. W17 has a separate module.
Millimetres in the car frame, X aft, Y up, Z across the car. The regions
and construction details are estimates from early-season photographs.
The seams, pins and links describe a single display pose.
"""
import math
from typing import NamedTuple

import numpy as np

from geometry import Assembly, sample, section
from track_aero import FRONT, leading
from track_bridge import JOINTS


class Surfaces(NamedTuple):
    rim: tuple
    exit: tuple
    first_end: float
    second_end: float
    lower_share: float
    middle_share: float
    centre: float
    outer: float


# Heights of rolled leading edge and trailing lip at the same stations.
# Chord fractions stay within the respective zones of the existing print.
# The last two dimensions mark fixed centre and fixed outboard receivers.
_Z=(0,100,200,300,390,465,530,595,655)
_SECTIONS={
    'ferrari':Surfaces(
        (77,79,87,105,121,129,136,139,137), (181,190,220,238,248,252,247,236,225),
        .438,.713,.245,.296,0,586),
    'mclaren':Surfaces(
        (94,99,107,122,140,163,175,172,160), (194,201,220,236,256,274,279,276,269),
        .451,.734,.278,.323,0,598),
    'redbull':Surfaces(
        (103,106,117,127,134,135,132,129,126), (184,195,219,230,228,221,215,211,204),
        .458,.711,.202,.296,0,606),
    'aston_martin':Surfaces(
        (85,91,100,124,142,119,130,133,129), (182,184,196,219,235,204,225,227,219),
        .402,.707,.218,.235,0,591),
    'alpine':Surfaces(
        (85,86,92,108,146,174,191,199,202), (167,174,186,201,225,239,247,255,264),
        .391,.711,.191,.361,0,599),
    'williams':Surfaces(
        (93,96,108,119,139,154,162,161,154), (182,192,208,229,262,284,271,252,242),
        .419,.707,.225,.309,105,462),
    'rb':Surfaces(
        (92,95,103,115,122,129,134,140,143), (191,205,228,237,240,240,234,220,216),
        .430,.731,.189,.316,142,595),
    'haas':Surfaces(
        (99,102,112,123,140,151,158,159,155), (182,194,222,234,241,242,234,222,217),
        .452,.725,.241,.324,0,553),
    'audi':Surfaces(
        (116,116,116,118,126,136,145,146,146), (184,191,201,206,210,216,218,213,208),
        .442,.711,.239,.342,144,600),
    'cadillac':Surfaces(
        (95,97,116,140,165,178,182,180,176), (184,190,210,222,240,258,271,269,260),
        .420,.721,.253,.314,146,578),
}

# Each tip is a small fixed section. AMR26 also keeps the entire second
# element fixed, so that it can carry both pylons below the nose.
def _splits(c,i):
    shape=_SECTIONS[c.id]
    if i==0 or (c.id=='aston_martin' and i==1):
        return ()
    return (shape.centre,shape.outer) if shape.centre else (shape.outer,)


def _dimensions(c,i,z):
    f=_SECTIONS[c.id]
    y0=float(np.interp(abs(z),_Z,f.rim))
    y1=float(np.interp(abs(z),_Z,f.exit))
    lead=leading(c,z,0.)[0]+10.*max(0.,(abs(z)-591.)/64.)**2
    length=leading(c,z,1.)[0]-lead
    start=(0.,f.first_end-.026,f.second_end-.027)[i]
    stop=(f.first_end,f.second_end,1.)[i]
    # The two narrow slots overlap in plan. The inter-element rises leave
    # room for the lower skin of the following nose radius.
    delta1=12.9-.65*(abs(z)/655.)**2
    delta2=12.6-.42*(abs(z)/655.)**2
    usable=y1-y0-delta1-delta2
    first=usable*f.lower_share
    second=usable*f.middle_share
    base=(y0,y0+first+delta1,y0+first+delta1+second+delta2)[i]
    rise=(first,second,usable-first-second)[i]
    if i==2 and c.id=='williams' and abs(z)>f.outer:
        # Set down the long outer shelf, keeping both forward pivots level.
        rise-=16.*(655.-abs(z))/(655.-f.outer)
    return lead+length*start,length*(stop-start),base,rise


# Periodic section poles, clockwise in the side drawing. The mainplane
# uses a longer nose radius. Upper surfaces flatten out under the markings.
_EDGE=((0.,.0),(.001,1.96),(.006,3.87),(.022,5.47),(.066,6.66),
       (.141,7.18),(.274,6.85),(.466,5.82),(.674,4.31),(.849,2.79),
       (.953,1.56),(.994,.82),(1.,.24),(.999,-.49),(.969,-1.43),
       (.886,-2.23),(.709,-3.62),(.484,-5.01),(.272,-5.92),(.131,-5.81),
       (.055,-4.82),(.018,-3.43),(.003,-1.98))
_CAP=((.0,.0),(.062,1.37),(.351,2.64),(.91,3.81),(1.69,4.89),
      (2.57,5.86),(3.73,6.83),(5.65,7.95),(8.24,8.6),(12.,9.08))
_GAUGE=(1.32,1.,.855)
_CURVE=(.68,.39,.21)


def _rise(i,u):
    return u*(1.-_CURVE[i]*(1.-u))



# A rolled nose at the main element extends into a separate lower skin.
# Gain at the centre and at the endplate, height at the inlet, position
# where the short lower return blends back into the pressure side.
# Do not thicken either slot or move the pivots with the leading edge.
ROLL={
    'williams':(.56,.36,8.,.51),
    'rb':(.87,.45,10.,.64),
    'haas':(.69,.53,9.,.58),
    'audi':(.52,.26,17.,.49),
    'cadillac':(.77,.41,12.,.61),
}


def _rolled(c,z,u,h):
    if c.id not in ROLL:
        return h
    at_axis,at_tip,lift,fall=ROLL[c.id]
    span=min(1.,abs(z)/655.)
    gain=at_axis+(at_tip-at_axis)*span**1.7
    inlet=max(0.,1.-u/fall)
    ret=inlet*inlet*(3.-2.*inlet)
    return lift*(1.-.81*span)*ret+h*(1.+gain*ret)


def _row(c,i,z):
    x,chord,y,rise=_dimensions(c,i,z)
    poles=_EDGE
    row=[]
    if i==0:
        for dx,h in _CAP:
            row.append((x+dx,y+_rolled(c,z,dx/chord,h)+rise*_rise(i,dx/chord),z))
        poles=_EDGE[5:]
    for u,h in poles:
        gauge=h*_GAUGE[i]
        if i==0:gauge=_rolled(c,z,u,gauge)
        row.append((x+chord*u,y+rise*_rise(i,u)+gauge,z))
    return row


def _foil(a,c):
    for i,name in enumerate(('Main plane','First flap','Trim flap')):
        ends=_splits(c,i)
        joints=sorted([s*x for s in (-1,1) for x in ends])
        intervals=zip([-655.]+[x+.8 for x in joints],[x-.8 for x in joints]+[655.])
        pitch=26. if c.id in ('aston_martin','alpine') else 34.
        for lo,hi in intervals:
            count=max(5,1+math.ceil((hi-lo)/pitch))
            rows=[_row(c,i,z) for z in np.linspace(lo,hi,count)]
            a.skin(name,9,rows,3,1 if not i else 2)
        for at in joints:
            axle=[]
            for dz in (-8.,8.):
                x,chord,y,rise=_dimensions(c,i,at+dz)
                axle.append((x+.091*chord,y+rise*_rise(i,.091),at+dz))
            a.rod('Front wing hinge pin',6,*axle,2.74,n=10)


# Normalised position on the supporting element, lower and upper half-span,
# foot chord, upper chord, fore-aft offset and leading-edge thickness radius.
_STANDS={
    'ferrari':(0.410,145,89,147,160,-19,19.6),
    'mclaren':(.482,118,73,108,138,  9,11.4),
    'redbull':(0.360,124,79,101,127,-13,8.9),
    'aston_martin':(.404,143,99,76,119,-29,8.4),
    'alpine':(0.302,86,65,89,98,-6,8.5),
    'williams':(0.364,133,90,113,146,1,12.6),
    'rb':(0.514,116,92,171,162,12,11.8),
    'haas':(0.431,140.8,84,134,136,6,11.95),
    'audi':(0.439,139,79,106,113,-2,8.7),
    'cadillac':(0.387,107,83,130,152,6,13.5),
}


# Bodywork clearance and foot setback, mm. Each delta is specific to a
# measured silhouette. W17, AMR26 and MCL40 keep the registered hardpoints.
# Aft at foot, chord at foot/head, head sweep, radius, foot span, mid bow.
_SEATING = {
    'ferrari':      (10, -18, -8, -17, 0, 0, -5),
    'redbull':      (20, -16, -9, -13, 0, 0, -5),
    'alpine':       (23, -12, 0, -4, 0, 0, 0),
    'williams':     (72, -47, -33.84, 3, 0.5, 2, 8),
    'rb':           (3, -30, -28, -7, 0, -1, -2),
    'haas':         (60, -47, -36, -9, 0.6, 5, 15),
    'audi':         (31, -13, -7, -6, 0, 0, 4),
    'cadillac':     (40, -28, -24, 1, 0, 0, 0.5),
}
# Fair each blade into the underside of its own nose. The four values
# before the break control the collar's reach, spread, offset and lift.
# The five aft shifts shape only the leading edge at rings 2 to 6.
_THROATS = {
    'ferrari':      (8, 6, 2, 3, 6, 3, -2, -2, -1),
    'redbull':      (6, 7, 0, 4, 1, 1, 0, 0, 0),
    'alpine':       (16, 7, 0, 4, 1, 1, 1, 0.5, 0),
    'williams':     (3, 7, 1, 3, -1, -1, 2, 7, 4),
    'rb':           (18, 4, -2, 2, 1, 2, -1, -1, 0),
    'haas':         (5, 6, -2, 3, 8, 3, 0, 0, 0),
    'audi':         (6, 4, -4, 3, -1, -1, 4, 3, 1),
    'cadillac':     (8, 4, -2, 3, -0.5, -1, -0.5, 0.5, 0.5),
}


def _throat(rows, side, profile):
    reach,spread,sweep,lift,*leading=profile
    for i,p,q,u,v in ((4,.19,.16,.08,.15), (5,1.,1.,1.,1.), (6,.87,.8,.67,.37)):
        x,y,z=rows[i].T
        z+=spread*q*(z-z.mean())/(.5*np.ptp(z))+side*u*sweep
        x-=reach*p*(.5-(x-x.mean())/np.ptp(x))
        y+=v*lift
    for row,dx in zip(rows[2:7],leading,strict=True):
        x=row[:,0]
        x+=dx*(.5-(x-x.mean())/np.ptp(x))


_FLEX = (0., .055, .24, .76, 1., .39, .057, 0.)


def _lower(nose,x,z):
    rows=nose[:,nose.shape[1]//2:]
    low=[np.interp(z,row[:,2],row[:,1]) for row in rows]
    return float(np.interp(x,rows[:,0,0],low))


def _top(c,i,z,u):
    # Sample the top control polygon away from the two chordwise edges.
    x,chord,y,rise=_dimensions(c,i,z)
    h=float(np.interp(u,[p[0] for p in _EDGE[:13]],[p[1] for p in _EDGE[:13]]))
    gauge=_GAUGE[i]*h
    if i==0:gauge=_rolled(c,z,u,gauge)
    return x+chord*u,y+rise*_rise(i,u)+gauge


def _socket(nose,x,span,chord,radius):
    # Seat the entire end face within the closed shell. The forward part of
    # the collar must clear its rapidly tapering shoulders, particularly on
    # short or narrow noses. A linear rake keeps the end face planar in STEP.
    x=max(x,nose[0,0,0]+.46*chord+38.)
    stations=nose[:,0,0]
    half=nose.shape[1]//2
    sample_x=np.linspace(x-.449*chord,x+.449*chord,11)
    edges=np.interp(sample_x,stations,nose[:,0,2])
    z=min(span,min(edges)-radius-5.5)
    lower=nose[:,half:]
    upper=nose[:,half::-1]
    for _ in range(5):
        target=z+radius+1.2
        base=np.interp(sample_x,stations,
                       [np.interp(target,k[:,2],k[:,1]) for k in lower])
        roof=np.interp(sample_x,stations,
                       [np.interp(target,k[:,2],k[:,1]) for k in upper])
        slope=float(np.clip((base[-1]-base[0])/(sample_x[-1]-sample_x[0]),-.16,.49))
        plane=slope*(sample_x-x)
        low=max(base-plane)
        high=min(roof-plane)
        if high-low>17.:
            return x,z,low+min(3.,.28*(high-low)),slope
        z-=4.
    raise ValueError('Pylon collar outside the live nose')


def _pillar(a,c,s,nose,*,prior_nose=False,prior_keel=False):
    u,root,top,base,head,dx,r=_STANDS[c.id]
    if not prior_nose:
        top={'williams':84.,'rb':83.,'audi':62.,'cadillac':73.}.get(c.id,top)
    bow=0.
    if not prior_nose and not prior_keel and c.id in _SEATING:
        from forebody_mould import pylon
        aft,db,dh,sweep,dr,ds,bow=pylon(c,_SEATING[c.id])
        u+=aft/_dimensions(c,0,root)[1]
        root+=ds
        base+=db
        head+=dh
        dx+=sweep
        r+=dr
    supporting=1 if c.id=='aston_martin' else 0
    x,y=_top(c,supporting,s*root,u)
    mount,top,cap,slope=_socket(nose,x+dx,top,head,r)
    joint=JOINTS.get(c.id)
    if joint:
        cap+=joint.lift
    rows=[]
    for t,w,k,q,offset in (
        (0.,.68,.92,.0,.0),(.038,.96,1.24,.0,-.03),(.113,1.,1.11,.022,-.05),
        (.289,.92,.81,.08,-.065),(.634,.85,.72,.39,-.05),(.83,.90,.9,.78,-.02),
        (.941,.97,1.13,.96,.0),(1.,.87,.98,1.,.0)):
        chord=w*(base+(head-base)*t)
        centre=x+(mount-x)*t*(.64+.36*t)+offset*base
        if c.id in ROLL:
            sweep={'rb':-6.,'haas':-9.,'audi':13.,'williams':-4.,'cadillac':6.}[c.id]
            chord*=1.+.079*math.sin(t*math.pi)
            centre+=sweep*math.sin(t*math.pi)
        if joint:
            easing=math.sin(math.pi*t)
            q=q**joint.turn
            k*=1.+.54*joint.flare*easing**2
            centre+=joint.sweep*easing
        span=s*(root+q*(top-root))
        ring=section(y-4.+(cap-y+4.)*t,centre-.5*chord,centre+.5*chord,
                     r*k,span,power=.642,n=14)
        ring[:,[0,1]]=ring[:,[1,0]]
        ring[:,1]+=slope*(ring[:,0]-centre)*t*t
        rows.append(ring)
    if bow:
        # Leave both contact rings on their sampled seats.
        for row,t in zip(rows,_FLEX,strict=True):
            row[:,0]+=bow*t
    if not prior_nose and not prior_keel and c.id in _THROATS:
        from forebody_mould import pylon
        _throat(rows,s,pylon(c,_THROATS[c.id]))
    a.skin('Nose pylon',0,rows,3,2)


# Span stations of the thin brackets visible in the two gaps. Each pair
# of adjacent skins has its own supports and its own point of attachment.
_SUPPORTS={
    'ferrari':((151,343,551),(131,329,533)),
    'mclaren':((163,352,543),(132,334,542)),
    'redbull':((152,341,540),(157,353,556)),
    'aston_martin':((232,468),(179,363,549)),
    'alpine':((132,347,551),(154,353,546)),
    'williams':((69,266,440),(74,250,418)),
    'rb':((95,263,523),(104,271,546)),
    'haas':((129,315,506),(124,319,523)),
    'audi':((82,267,508),(96,266,529)),
    'cadillac':((97,272,487),(118,293,518)),
}


def _centreline(skins,i,z,x):
    # A thin saddle needs an actual seat in the foil's rounded trailing lip.
    # Interpolate the sampled skin so that the V on AMR26 is followed here
    # rather than assuming that the control polygon lies on the surface.
    grid=next(g for g in skins[i] if g[0,0,2]<=z<=g[-1,0,2])
    k=max(1,np.searchsorted(grid[:,0,2],z))
    t=(z-grid[k-1,0,2])/(grid[k,0,2]-grid[k-1,0,2])
    ring=grid[k-1]*(1.-t)+grid[k]*t
    ring=np.roll(ring,-np.argmin(ring[:,0]),axis=0)
    turn=ring[:,0].argmax()
    upper=ring[:turn+1]
    lower=np.vstack((ring[:1],ring[:turn-1:-1]))
    return .5*(np.interp(x,upper[:,0],upper[:,1])+np.interp(x,lower[:,0],lower[:,1]))


def _brackets(a,c,s,skins):
    for i,stations in enumerate(_SUPPORTS[c.id]):
        for at in stations:
            z=s*at
            x,width,_,_=_dimensions(c,i,z)
            x2=_dimensions(c,i+1,z)[0]
            foot=x+width-10.
            low=_centreline(skins,i,z,foot)
            top=_centreline(skins,i+1,z,x2+5.)
            # A folded saddle is recessed into the trailing edge at the
            # lower end. A small top ear reaches into the next rolled lip.
            a.loft('Front flap bracket',7 if i==0 else 6,[
                (low,foot-3.4,foot+3.4,1.75,z),
                (low+2.02,foot-5.,foot+6.,2.02,z),
                (low+.55*(top-low),x2-4.2,x2+5.,1.52,z),
                (top-2.,x2-2.8,x2+7.,1.62,z),
                (top,x2+1.5,x2+8.,1.86,z)],.65,10,axis=1,steps=2,around=1)

# Photographic fit of the visible control hardware. The central housings
# and the lateral setup adjusters are independent parts. No internal drive
# geometry, telemetry or exact actuator travel is inferred.
_CENTRAL={ # Number of jacks, sleeve spacing from centre, chordwise seat, rake.
    'ferrari':(1,0,.28,12), 'mclaren':(2,39,.36,8),
    'redbull':(2,38,.35,15), 'aston_martin':(1,0,.27,14),
    'alpine':(1,0,.23,13), 'williams':(1,0,.18,16),
    'haas':(1,0,.31,9), 'cadillac':(1,0,.19,11),
}
_TRIM_SCREW={ # |Z|, height, link offset, cap.
    'ferrari':(537,37,22,6), 'aston_martin':(466,39,20,6),
    'williams':(448,66,30,20), 'haas':(487,36,22,6),
    'cadillac':(508,32,19,6),
}


def _nose_drive(a,c,nose,*,prior_nose=False):
    number,spacing,u,dx=_CENTRAL[c.id]
    blade=2 if c.id=='aston_martin' else 1
    for z in ((0.,) if number==1 else (-spacing,spacing)):
        x,y=_top(c,blade,z,u)
        cap=_lower(nose,x+dx,z)+11.5
        slot=max(10.,cap-y)
        low=y+.48*slot
        # RB22 twin pushrods retract into longer fixed guides. Keep the
        # pivots, collars and 3.35-degree wing sweep at their survey values.
        inset=0.
        if c.id=='haas' and not prior_nose:
            from forebody_mould import edition
            if edition()=='volume':
                # Set both sides of the socket 3.5 mm lower. Preserve the
                # original overlap and full mechanical sweep of VF-26.
                low-=3.5
        if c.id=='redbull' and not prior_nose:
            low-=4.
            inset=3.45
        w=12. if number==1 else 8.4
        a.loft('Central flap housing',0,[
            (low,x+dx-12,x+dx+14,w*.65,z),
            (low+.07*slot,x+dx-17,x+dx+22,w,z),
            (cap-.17*slot,x+dx-21,x+dx+27,w*1.06,z),
            (cap,x+dx-19,x+dx+25,w,z)],.69,12,axis=1,steps=3,around=1)
        a.rod('Flap actuator',6,(x,y-2.8,z),(x+dx,low+.14*slot-inset,z),3.9,3.2,n=10)
        a.rod('Actuator collar',0,(x-1,y-1.7,z),(x+dx*.17,y+slot*.12,z),6.4,5.7,n=12)


def _lateral_drive(a,c,s):
    # R26 and VCARB use two separate, faired outboard units. The pedestal
    # sits on the fixed mainplane. The short link picks up the second blade.
    rb=c.id=='rb'
    z=s*(392. if rb else 381.)
    x,y=_top(c,0,z,.594)
    target,deck=_top(c,1,z,.53 if rb else .59)
    b=max(y+36.,deck+8.)
    h=88. if rb else 96.
    w=15.9 if rb else 15.6
    d=target-x
    a.loft('Flap drive pedestal',0,[
        (y-3.,x-22,x+24,13,z),(y+2.,x-25,x+29,14,z),
        (y+13.,x-21,x+24,11,z),(b-9.,x-18,x+26,12,z)],.49,12,axis=1,steps=2,around=1)
    a.loft('Lateral flap housing',0,[
        (x-27,y+23,y+h*.42,w*.39,z),
        (x-22,y+17,y+h*.76,w*.81,z),
        (x-10,y+14,y+h*.97,w*.99,z),
        (x+15,y+15,y+h,w,z),
        (x+.31*d,y+24,y+h,w*.94,z),
        (x+.59*d,b+2,y+h*.93,w*.88,z),
        (x+.84*d,b+4,y+h*.79,w*.72,z),
        (target,b+5,y+h*.70,w*.44,z)],.58,14,steps=3,around=1)
    a.rod('Flap actuator',6,(target,deck-3.,z),(target-16,b+11.,z),4.15,3.55,n=12)
    a.rod('Actuator collar',0,(target-14,b+8.,z),(target-9,b+2.,z),6.2,n=12)
    if rb:
        a.rod('Drive inspection cap',20,(x-21,y+55,z),(x-28,y+55,z),5.5,4.7,n=10)


def _adjuster(a,c,s,skins):
    station,h,dz,mat=_TRIM_SCREW[c.id]
    x,y=_top(c,2,s*station,.523)
    top=y+h
    a.rod('Flap setting screw',6,(x,_centreline(skins,2,s*station,x),s*station),(x+9.,top,s*station),
          5.5 if h>38 else 4.35,3.1,n=10)
    a.rod('Setup collar',mat,(x+8.,top-3.,s*station),(x+9.,top+3.,s*station),
          7.0 if h>38 else 5.0,n=10)
    u,_=_top(c,2,s*(station+dz),.51)
    v=_centreline(skins,2,s*(station+dz),u)
    a.rod('Setup clevis',0,(x+7.,top-3.7,s*station),(u,v,s*(station+dz)),
          2.65,3.3,n=10)


class Sidewall(NamedTuple):
    fore: float
    aft: float
    peak: float
    crown: tuple
    heel: float
    flare: float
    rake: float


# The outer laminate turns up from a narrow rounded toe. Crown stations
# control the silhouette seen in side view independently of the direct
# chord of each blade. Positive flare leans the crest toward the tyre.
# Aft and fore offsets describe the toe and the lower trailing corner.
# The rear edge rakes forward as it rises, most strongly on the FW48.
_WALLS={
    'ferrari':Sidewall(-206,377,373,(173,213,253,295,340,364,372,368),106, 4,37),
    'mclaren':Sidewall(-239,326,374,(167,193,239,296,354,377,373,352), 93,-7,27),
    'redbull':Sidewall(-244,340,374,(169,216,264,318,356,376,376,375),109,-5,31),
    'aston_martin':Sidewall(-203,385,371,(184,214,263,299,355,371,369,368),114,-9,40),
    'alpine':Sidewall(-230,365,336,(163,198,219,262,312,335,337,335),103,-6,32),
    'williams':Sidewall(-203,419,360,(170,193,236,265,309,346,359,359),98, 5,63),
    'rb':Sidewall(-219,396,373,(212,255,277,309,349,372,374,368),100, 1,34),
    'haas':Sidewall(-221,395,375,(188,246,281,312,348,373,375,375), 98,-4,41),
    'audi':Sidewall(-190,334,338,(177,214,264,301,328,335,337,337),100,-8,47),
    'cadillac':Sidewall(-201,366,375,(176,218,258,292,353,374,375,375), 99,-7,46),
}


def _endplate(a,c,s,centre):
    wall=_WALLS[c.id]
    toe,heel,bottom=wall.fore,wall.aft,wall.heel
    # Vary the returning edge at the top of the rear corner. The flared
    # outer face stays in the same local sponsor coordinates as the shell.
    ends=(toe,toe+3,toe+13,toe+54,-103,16,115,191,heel-25,heel-4,heel)
    highs=(146.,)+wall.crown+(wall.crown[-1]-12,wall.crown[-1]-36)
    lows=(129.,bottom+9,bottom-4,87.,83.,83.,85.,88.,90.,102.,117.)
    if c.id in ROLL:
        # The outside face breaks away into an undercut. Endplate and
        # shoe remain separate, joined solids. The gap above the shoe
        # is visible in the wheel-side view on the Cadillac and Haas.
        mouth,sill,climb={
            'williams':(137.,96.,23.),'rb':(156.,95.,27.),
            'haas':(148.,98.,37.),'audi':(152.,91.,17.),
            'cadillac':(143.,109.,22.)}[c.id]
        highs=(mouth,*highs[1:])
        lows=(mouth-17.,sill+16.,sill+2.,sill-6.,84.,83.,87.,89.,
              99.,97.+climb,105.+climb)
    widths=(4.4,8.2,9.8,10.2,10.6,10.2,10.2,10.3,9.8,8.5,5.8)
    rows=[]
    for i,(x,lo,hi,w) in enumerate(zip(ends,lows,highs,widths)):
        ceiling=374.7+min(0.,centre+x-c.front+750.)*(125./300.)
        hi=min(hi,ceiling)
        ring=section(centre+x,lo,hi,w,655.,power=.311,n=20)
        t=(ring[:,1]-lo)/(hi-lo)
        bow=(1.-t)*4.+wall.flare*t + (2.4 if i<=2 or i>=8 else -1.9)*np.sin(t*math.pi)
        # Keep the trailing cross section planar as the heel kicks aft.
        ring[:,0]-=wall.rake*t*(0.,0.,0.,0.,0.,0.,.08,.31,.84,.99,1.)[i]
        ring[:,2]=s*(ring[:,2]+bow)
        rows.append(ring)
    a.skin('Front endplate',17,rows,3,2)
    if c.id in ROLL:
        # A short rounded carbon return ties the lip to the rolled
        # footplate rather than leaving a wafer-thin point at the toe.
        at=centre+toe
        a.loft('Endplate toe return',0,[
            (at+5,111,124,6,658*s),(at+16,99,136,11,659*s),
            (at+39,90,140,15,666*s),(at+78,85,126,19,673*s),
            (at+107,85,112,16,678*s),(at+128,87,98,12,680*s)],
            .56,18,steps=4)
    bolts=wall.peak-(30. if c.id=='mclaren' else 49.)
    cap=665.8+.90*wall.flare
    for at in (114.,154.):
        a.rod('Endplate bolt',6,(centre+at,bolts,s*(cap-20.)),
              (centre+at,bolts,s*cap),3.65,2.9,n=10)

class Tunnel(NamedTuple):
    base: float
    crest: float
    height: float
    tip: float
    sweep: float
    tail_drop: float


# Folded footplates use individual entry heights and crest diagonals.
_BOOTS={
    'ferrari':Tunnel(83,862,137,103,33,16),
    'mclaren':Tunnel(79,849,122,86,36,21),
    'redbull':Tunnel(85,848,163,107,23,45),
    'aston_martin':Tunnel(82,855,155,99,33,24),
    'alpine':Tunnel(79,843,134,94,38,29),
    'williams':Tunnel(84,864,166,87,27,22),
    'rb':Tunnel(91,852,156,95,36,28),
    'haas':Tunnel(85,863,161,86,12,26),
    'audi':Tunnel(84,847,161,115,38,32),
    'cadillac':Tunnel(87,870,136,91,27,21),
}
_SHOE=((-1.,0.),(-.989,2.6),(-.92,4.4),(-.65,4.65),(-.18,4.55),
       (.41,4.),(.94,2.82),(1.,.88),(1.,-.53),(.96,-1.83),(.52,-3.89),
       (-.1,-4.36),(-.7,-4.62),(-.92,-3.77),(-.99,-2.46))


def _shoe(a,c,s,centre):
    base,crest,high,tip,sweep,fall=_BOOTS[c.id]
    wall=_WALLS[c.id]
    front=wall.fore
    rear=wall.aft
    # A526 reaches inside the wall. VF-26 retains its square inner turn.
    inner=[(647,117,front+35,rear-66),(656,100,front+16,rear-34)]
    if c.id=='alpine':
        inner=[(577,91,front+110,174),(599,88,front+65,178),
               (633,86,front+26,rear-59),(657,88,front+11,rear-26)]
    crest_start=crest-44
    kink=crest-43 if c.id=='haas' else crest-25
    levels=inner+[
        (675,base+5,front+8,rear-7),(706,base,front+5,rear-1),
        (748,base,front+9,rear+3),(crest-69,base+2,front+14,rear+1),
        (crest_start,base+.21*(high-base),front+18,rear-2),
        (kink,base+.83*(high-base),front+23,rear-9),
        (crest-7,high,front+27,rear-15),(crest+8,high,front+31,rear-21),
        (crest+27,high+.22*(tip-high),front+37,rear-28),
        (922,tip+.12*(high-tip),front+47,rear-35),
        (935,tip,front+66,rear-43)]
    rows=[]
    for z,y,l,r in levels:
        q=max(0.,min(1.,(z-673.)/63.))
        phase=max(0.,min(1.,(z-673.)/262.))
        skew=sweep*math.sin(math.pi*phase)
        camber=max(0.,min(1.,(y-base)/(high-base)))
        # Return the shoe inside the 1,800 mm width without disturbing
        # its contact with the endplate and the upright footplate fence.
        span=z-35.4*max(0.,(z-754.)/181.)**1.5
        l=max(l,c.front-1250.+.375*(span-100.)-centre+1.)
        profile=[]
        for u,h in _SHOE:
            t=(u+1.)*.5
            depth=9.*t + fall*camber*t*t
            if c.id=='redbull':
                # Roll the rear of the raised arch down beneath the bull.
                depth+=camber*(23.*t+31.*math.exp(-((t-.59)/.22)**2))
            elif c.id=='williams':
                depth+=camber*12.5*math.sin(math.pi*t)**2
            deck=max(79.9,y+q*(3.-depth))
            if c.id in ROLL:
                h*=1.+.43*camber*(1.-t*t)
            profile.append((centre+l+t*(r-l),deck+h,s*(span+.80*skew*t)))
        rows.append(profile)
    a.skin('Outboard tunnel',0,rows,3,2)
    if c.id in ('williams','haas'):
        # The return on these two shoes rounds over sharply at the last
        # 15 mm. A half-interval chord crosses the analytic tangent plane.
        # Sample both turns more closely without editing their CAD poles.
        a.pieces[-1].section_samples=(.25,7.25,7.4,7.6,7.7,7.8,7.9,14.75)
    a.loft('Endplate shoe',0,[
        (centre+front+29,88,104,8,660*s),
        (centre+front+66,base+1,101,15,662*s),
        (centre-94,base-1,94,19,664*s),
        (centre+76,base+1,94,19,666*s),
        (centre+rear-43,base+3,99,14,664*s),
        (centre+rear-20,89,105,8,661*s)],.53,12,steps=3,around=1)


# Small upright webs on the return lip. The bar on the VF-26 is a full
# length fence. The FW48 carries a raised flag near its trailing edge.
_WEBS={
    'redbull':(764, .41,((91,19),(113,34),(181,36),(225,33),(272,19))),
    'aston_martin':(751,.25,((13,22),(46,45),(140,51),(248,45),(276,22))),
    'williams':(762,.17,((37,21),(53,39),(154,41),(172,44),(192,76),(265,76),(281,67),(288,29))),
    'rb':(766,.11,((29,42),(36,74),(76,80),(185,82),(274,70),(289,33))),
    'haas':(781,.035,((-168,25),(-157,48),(-132,68),(-73,71),(117,76),(229,63),(283,28))),
    'cadillac':(743,.24,((-44,21),(-31,42),(86,48),(178,45),(205,24))),
}


def _web(a,c,s,centre):
    z,splay,stations=_WEBS[c.id]
    base=_BOOTS[c.id].base
    rows=[]
    for x,h in stations:
        low=base-6.-.011*x
        ring=section(centre+x,low,base+h,3.4,z,power=.52,n=12)
        ring[:,2]=s*(ring[:,2]+splay*(ring[:,1]-low))
        rows.append(ring)
    a.skin('Footplate fence',0,rows,3,1)


def _strake(a,c,s):
    z,height={'alpine':(531,58),'williams':(554,43),'redbull':(515,31)}[c.id]
    x,w,y,rise=_dimensions(c,0,s*z)
    rows=[]
    for f,h in ((.09,.34),(.14,.62),(.26,.93),(.51,1.),(.76,.91),(.92,.61),(.95,.37)):
        top=y+rise*_rise(0,f)
        rows.append((x+f*w,top-height*h,top,2.58,s*(z+3*f)))
    a.loft('Underwing strake',0,rows,.54,10,steps=2,around=1)


# Diveplane stations are radial distance, local leading/trailing X, height,
# chordwise pitch and half-thickness. They sweep and taper ahead of the
# exposed wheel. The chosen SF-26, RB22 and day-three MAC-26 omit this part.
_WINGLETS={
    'mclaren':(
        (652,15,211,289,-1,5.9),(670,13,213,296,-4,6.1),
        (739,36,221,297,-8,5.9),(831,90,235,291,-8,5.2),
        (881,143,240,282,-6,4.1),(899,158,239,281,-4,3.4)),
    'aston_martin':(
        (650,-54,174,287,-3,5.2),(671,-51,179,288,-3,5.1),
        (729,-34,190,291,-2,5.4),(806,-8,197,293,-2,5.1),
        (853,32,206,290,-5,4.7),(885,61,204,293,-6,4.3),
        (899,96,196,300,-6,3.3)),
    'alpine':(
        (650,-28,167,274,7,6.1),(664,-31,173,279,6,6.2),
        (736,-18,177,303,5,5.5),(815,29,188,322,4,5.2),
        (858,64,188,332,1,4.2),(878,99,183,336,-1,3.6)),
    'williams':(
        (651,32,185,289,-6,5.9),(672,28,197,295,-8,6.0),
        (723,11,212,304,-10,5.1),(789,18,219,302,-9,4.8),
        (851,68,235,294,-8,4.6),(885,112,242,295,-7,4.0),
        (899,159,239,310,-4,3.6)),
    'cadillac':(
        (651,48,205,335,-1,5.7),(679,46,211,338,-4,6.4),
        (716,51,201,339,-3,5.1),(787,62,184,338,-1,4.5),
        (838,75,167,337,-1,3.9),(851,99,145,337,0,3.3)),

    'haas':(
        (651,-86,119,292,9,6.2),(669,-97,127,296,7,6.6),
        (714,-93,150,304,4,6.1),(818,-43,172,301,4,5.3),
        (871,15,178,301,1,4.7),(894,58,173,311,-2,3.6)),
    'audi':(
        (650,-74,78,288,12,5.5),(672,-81,79,294,12,5.7),
        (737,-78,89,309,11,5.4),(799,-62,92,312,5,5.2),
        (848,-30,91,305,1,4.9),(881,-6,85,303,0,4.0),
        (899,13,83,314,-2,3.5)),
}
_VANE_EDGE=((0.,.11),(.02,.69),(.14,1.),(.46,1.),(.8,.75),(.977,.39),
            (1.,.06),(.991,-.31),(.84,-.56),(.49,-.72),
            (.18,-.95),(.033,-.72),(.005,-.37))


def _vane(a,c,s,centre):
    rows=[]
    for z,l,r,y,pitch,h in _WINGLETS[c.id]:
        rows.append([(centre+l+u*(r-l),y+pitch*(u-.5)+v*h*(1.36 if c.id in ROLL else 1.),s*z)
                     for u,v in _VANE_EDGE])
    a.skin('Outwash vane',17,rows,3,2)


# The sensor is a small independent pod below the shelf on these examples.
# Existing SF-26 and VCARB fairings remain attached to their original stems.
_SENSORS={'williams':(210,243,48,10.8,-.4),'aston_martin':(243,232,47,10.9,.7)}


_REPLACED={'Main plane','First flap','Trim flap','Nose pylon','Slot gap separator',
           'Flap actuator','Flap actuation link','Actuator collar','Front endplate',
           'Endplate bolt','Outwash vane','Vane return','Outboard tunnel','Endplate shoe'}


def form(a,c,*,datum=None,prior_nose=False,prior_keel=False):
    """Fit one constructor-specific front module after the endplate pass."""
    if c.id not in _SECTIONS:
        return
    nose=datum if datum is not None else sample(
        next(p for p in a.pieces if p.name=='Survival cell and nose'))[0]
    centre=c.front-817+(FRONT[c.id][0]-242)*.7
    add=Assembly()
    add.group=1
    _foil(add,c)
    skins=[[sample(p)[0] for p in add.pieces if p.name==name]
           for name in ('Main plane','First flap','Trim flap')]
    if c.id in _CENTRAL:
        # The protected pylons keep their wing datum. The actuator sleeve
        # must instead be seated on the actual replacement keel.
        from forebody_mould import edition
        guide=nose
        if datum is not None and edition()=='volume':
            guide=sample(next(p for p in a.pieces if p.name=='Survival cell and nose'))[0]
        _nose_drive(add,c,guide,prior_nose=prior_nose)
    for s in (-1,1):
        _pillar(add,c,s,nose,prior_nose=prior_nose,prior_keel=prior_keel)
        _brackets(add,c,s,skins)
        if c.id not in _CENTRAL:
            _lateral_drive(add,c,s)
        if c.id in _TRIM_SCREW:
            _adjuster(add,c,s,skins)
        _endplate(add,c,s,centre)
        _shoe(add,c,s,centre)
        if c.id in _WEBS:
            _web(add,c,s,centre)
        if c.id in ('alpine','williams','redbull'):
            _strake(add,c,s)
        if c.id in _WINGLETS:
            _vane(add,c,s,centre)
        if c.id in _SENSORS:
            from track_endplates import _fairing
            _fairing(add,s,centre,_SENSORS[c.id])
    discard=_REPLACED|{p.name for p in add.pieces}
    a.pieces[:]=[p for p in a.pieces if p.group!=1 or p.name not in discard]+add.pieces


# Station corrections from the separate upper contours in the side and
# three-quarter views. Deltas in mm at the crown, linearly faded to the
# existing foot. Do not move the hard points of the three foil ends.
_CRESTS = {
    'ferrari':  (0,16,26,32,30,22,12,5,0,-4,-7),
    'williams': (0,6,10,14,19,17,17,17,16,9,4),
    'audi':     (0,2,5,9,16,20,21,21,17,12,6),
}
_CAMBERS = {
    'williams': (-4,-4,-6,-12,-10,-4,1,5,6,5,3),
    'audi':     (1,3,3,1,2,5,8,10,10,5,2),
}
_HEAD_SEATS = {'williams':(1.,2.6), 'audi':(7.7,8.6)}


def refine_endplate(a, c):
    if c.id not in _CRESTS:
        return
    centre = c.front-817+(FRONT[c.id][0]-242)*.7
    found, bolts = 0, 0
    for p in a.pieces:
        if p.group != 1:
            continue
        if p.name == 'Endplate bolt' and c.id in _HEAD_SEATS:
            shank, head, r1, r2, count = p.data
            amount = _HEAD_SEATS[c.id][int(head[0]-centre > 134.)]
            shift = [0., 0., amount*np.sign(head[2])]
            p.data = shank+shift, head+shift, r1, r2, count
            bolts += 1
        if p.name != 'Front endplate':
            continue
        src, steps, around = p.data
        rows = src.copy()
        for i,(ring, up) in enumerate(zip(rows, _CRESTS[c.id], strict=True)):
            t = (ring[:,1]-ring[:,1].min()) / np.ptp(ring[:,1])
            ring[:,1] += up*t
            if c.id in _CAMBERS:
                ring[:,2] += np.sign(ring[0,2])*_CAMBERS[c.id][i]*t
            if c.id == 'williams' and i < 4:
                # Leave room for the main plane at the front corner.
                ring[:,0] += (5.,5.,4.,3.)[i]
        p.data = rows, steps, around
        found += 1
    if found != 2 or bolts != (4 if c.id in _HEAD_SEATS else 0):
        raise ValueError('Unexpected endplate construction on '+c.id)
