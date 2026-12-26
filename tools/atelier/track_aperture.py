"""Serviceable race-car details. All stations in mm in the vehicle datum.

The central visor is a thin aero cover over the structural post. Separate
fairings, bearing lands, returns and fasteners have real cross sections, so
there is no screen-space outline or camera-facing patch.
"""
import numpy as np
from geometry import sample


def cap(a,c,p,*,prior_root=False):
    # Locate the bridge cover relative to the installed ring.
    a.group=6
    foot,front,height,*_=p.cockpit
    chord={'mercedes':151,'ferrari':115,'mclaren':118,'redbull':137,
           'aston_martin':112,'alpine':124,'williams':123,'rb':141,
           'haas':128,'audi':147,'cadillac':161}[c.id]
    flare={'mercedes':111,'mclaren':96,'aston_martin':93,'audi':105}.get(c.id,98)
    # The leading edge touches the rising blade along the outside. Its
    # centre section wraps over the hard point at the crown of the bow.
    a.loft('Halo fairing',11,[
        (front-chord,height-77,height-67,6),
        (front-chord*.89,height-67,height-45,13),
        (front-chord*.68,height-51,height-17,24),
        (front-chord*.48,height-36,height+9,43),
        (front-chord*.29,height-25,height+22,70),
        (front-13,height-21,height+26.4,flare),
        (front+6,height-20,height+25.9,flare+19),
        (front+21,height-19,height+13,flare)],.64,16,steps=4,around=2)
    if not prior_root:
        from track_halo import BOW, fairing
        post=next(q for q in a.pieces if q.name=='Halo post')
        dx,dy=BOW[c.id][:2]
        fairing(a.pieces[-1],post,front+dx,height+dy,175. if c.id=='mercedes' else chord)
    for s in (-1,1):
        # The rear feet taper into the cockpit cut-out. Keep a negative
        # space around the lateral release and wrap the outer bolt seat.
        a.loft('Cockpit return',11,[(4,641,657,13,s*242),
               (41,639,669,29,s*236),(105,636,687,41,s*224),
               (171,617,704,52,s*213),(282,588,676,35,s*218),
               (355,557,627,23,s*217)],.63,12,steps=4)
        a.rod('Headrest fastener bezel',6,(26,630,231*s),(26,663,231*s),10,9,n=12)
        a.rod('Headrest fastener core',8,(26,661,231*s),(26,665,231*s),5.2,4.8,n=8)
    # Sloping cowl behind the steering wheel, clear of the gloved hands.
    a.group=0
    a.loft('Instrument binnacle',1,[(-769,524,609,113),(-729,523,635,161),
           (-676,511,634,179),(-635,510,626,176),(-602,526,622,161),
           (-577,532,612,135)],.59,18,steps=3)
    for s in (-1,1):
        a.loft('Dash return',0,[(-636,557,619,29,165*s),(-607,596,636,23,164*s),
               (-548,584,632,17,159*s),(-521,550,593,9,165*s)],.49,12,steps=4)


def wing_pivots(a,c,p):
    # Hollow-looking axle bosses and an inset hex were visible in the
    # end-on photography. Fit from the skin, including flap sweep.
    a.group=2
    flap=next(z for z in a.pieces if z.name=='Active rear flap')
    skin,n,_=sample(flap)
    for s in (-1,1):
        for z in (109,463):
            i=int(np.argmin(abs(skin[:,:,2].mean(1)-s*z)))
            # Use an interior upper sample; foil leading and trailing edges
            # are both too thin to retain a full-length insert.
            x=skin[i,:,0]
            t=np.abs((x-x.min())/np.ptp(x)-.527)
            j=int(np.argmin(t+(skin[i,:,1]<np.median(skin[i,:,1])).astype(float)*.04))
            site=skin[i,j]
            normal=n[i,j]*np.sign(n[i,j,1])
            a.rod('Flap bearing land',0,site-4.1*normal,site+.91*normal,10.65,10.29,n=12)
            a.rod('Flap pivot ring',6,site-.28*normal,site+1.55*normal,6.7,6.4,n=12)
            a.rod('Flap pivot socket',8,site+.86*normal,site+1.75*normal,3.3,3.1,n=6)


def head_pads(a,c):
    # Tapered removable shoulders beside the seat. The bright face sits
    # inside the halo, just in front of the main head restraint. The aft
    # end tucks into the engine cowling and the lower flange into the tub.
    a.group=0
    peak={'mercedes':758,'mclaren':746,'redbull':716,'ferrari':746,
          'aston_martin':738,'alpine':738,'rb':740,'williams':750,
          'haas':756,'audi':747,'cadillac':749}[c.id]
    for s in (-1,1):
        a.loft('Headrest cheek',30,[
            (596,-57,125,31,s*182),(612,-67,134,49,s*183),
            (641,-62,159,55,s*188),(peak-47,-24,181,54,s*191),
            (peak-14,7,180,51,s*193),(peak-3,24,154,41,s*190),
            (peak,41,119,39,s*189)],.38,16,axis=1,steps=4)
        a.rod('Cheek lining bolt',6,(79,peak-7,s*172),(79,peak+.4,s*172),
              4.4,4.35,n=12)
        a.rod('Cheek lining socket',8,(79,peak-.9,s*172),(79,peak+.48,s*172),
              2.2,n=6)


def active_links(a,c,p):
    # Trailing-edge Gurney and the return on the adjustable rear aerofoil.
    # The foot of the lip follows the actual swept exit and its slight
    # twist. Keep the corners and endplate lights exposed.
    a.group=2
    _,bow,sweep,spacing,*_=c.aero
    top=rear_height(p)
    reach={'redbull':7.4,'mercedes':5.6,'alpine':8.4,'williams':7.2,
           'rb':6.1,'haas':5.8,'ferrari':7.1,'cadillac':5.5,
           'mclaren':5.8,'aston_martin':7.6,'audi':6.4}[c.id]
    trim=[]
    for z in np.linspace(-534,534,23):
        q=abs(z)/557
        x=2372+q*q*(.32*sweep-7)
        y=top-5+(27+bow*.29)*q**2.1-42*q*q
        trim.append((z,y-3.4,y+reach,1.52,x-4.4))
    a.loft('Flap Gurney',0,trim,.46,10,axis=2,steps=3,around=1)
    # Track photos show both a single spine and a pair of narrow bridges.
    # Rise from the fixed surface, hook over the flap and return through
    # the bearing. The central gearbox stays below the aerodynamic slot.
    for z in ((-spacing*.5,spacing*.5) if spacing else (0.,)):
        a.loft('Wing control bridge',0,[
            (top-105,2074,2164,9,z),(top-63,2093,2174,8.2,z),
            (top-22,2134,2191,7.1,z),(top+3,2171,2220,7.45,z),
            (top+7,2199,2274,7.65,z),(top+10,2238,2305,7.4,z)
        ],.65,14,axis=1,steps=4)
        a.rod('Control bridge spindle',6,(2251,top+3,z-9),(2251,top+3,z+9),
              5.2,n=12)
        a.rod('Flap linkage',7,(2251,top+5,z),(2295,top-44,z),3.4,n=10)
        a.rod('Flap actuator shoe',0,(2292,top-51,z),(2294,top-30,z),8,5,n=10)


def rear_height(profile):
    return 906+.68*(profile.wing[3]-904)
