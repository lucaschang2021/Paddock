"""Surgical mirror cassette, side signal and inboard rear sightline.

Local u measures distance across the glass from its centre, positive outboard.
The air-side panel, gasket, reflector and optical cells are separate solids.
Parting lines use a shallow seating overlap. Pedestal and stays remain specific
to the original body. Dimensions in mm. Photographic fit, not FIA supply CAD.
"""
import math
import numpy as np
from geometry import section
from track_setup import MIRROR_REACH,PROFILES

# Reference frame for the estimated installation. The headrest cheek's
# rear tangent defines a proxy XC. Z starts on the upper plank plane, not
# at the tyre contact patch. These are display datums, not team CAD.
XC=178.
FLOOR=36.
SWEEP=80./210.
HALF=104.1
# Chord to datum, arch, entry radius, inboard reflector X, tip return, lamp.
CASES = {
    'mercedes':     (74.,30.6,10.8,-567., 9., 70.),
    'ferrari':      (56.,30.1, 8.4,-574.,12., 69.),
    'mclaren':      (61.,30.7,11.6,-580.,16., 64.),
    'redbull':      (56.,30.1,13.9,-585.,13., 72.),
    'aston_martin': (53.,30.6,14.8,-585.,10., 73.),
    'alpine':       (58.,30.4,10.8,-583.,15., 68.),
    'williams':     (65.,30.0, 9.0,-561.,13., 72.),
    'rb':           (54.,30.8,14.0,-582.,18., 70.),
    'haas':         (61.,30.5,10.0,-578.,12., 69.),
    'audi':         (58.,30.2, 7.6,-557., 8.,-32.),
    'cadillac':     (72.,30.0, 9.1,-561., 8., 59.),
}
CANT=math.tan(math.radians(4.58))
WIDTH=200.7
SLOPES=np.tan(np.radians([26.05,14.95]))
REPLACED={'Mirror shell','Mirror trim screw','Mirror glass','Mirror tip vane'}
ELEMENTS={'Mirror shell','Mirror trim screw','Mirror glass','Mirror back seal',
          'Mirror signal well','Mirror signal lens'}


def datums(car):
    y=PROFILES[car.id].cockpit[-1]
    # Choose the installation only where side and oblique observations
    # and the independent wheel-based pose all favour the same correction.
    correction={'mercedes':15,'mclaren':-2,'redbull':4,'haas':6}.get(car.id,0)
    return CASES[car.id][3],float(np.clip(y,708.,724.)+correction),575.


def curve(distance):
    # dX/dY of the reflector in the horizontal plane lies between the
    # control edge slopes. A monotone sequence keeps the exposed side convex.
    z=np.r_[distance,WIDTH-np.asarray(distance[::-1])]
    mid=(z[1:]+z[:-1])*.5
    a,b=SLOPES
    slope=a+(b-a)*(mid-mid[0])/(mid[-1]-mid[0])
    for j,k in [(1,0),(-2,-1)]:
        slope[j]=slope[k]+.53*(slope[j]-slope[k])
    return z-WIDTH*.5,np.r_[0.,np.cumsum(np.diff(z)*slope)]


def rear(u):
    a,b=SLOPES
    q=u+WIDTH*.5
    return a*q+(b-a)*q*q/(2.*WIDTH)


def optic(a,car,side):
    x,y,z=datums(car)
    station,sag=curve([0.,.84,3.83,11.,31.,73.])
    glass=[]
    seal=[]
    for i,(d,f) in enumerate(zip(station,sag)):
        trim=(4.82,1.39,.09,0.,0.,0.)[min(i,len(station)-1-i)]
        h=25.89-trim
        # Six poles share one X at each transverse station. The vertical
        # strip is ruled. A narrow roundover closes the uncoated edge.
        top=[(0.,h-1.43),(0.,h-.69),(0.,h),(-.72,h+.47),
             (-3.11,h+.47),(-3.81,h-.28),(-3.9,h-3.4)]
        section_xy=top+[(dx,-dy) for dx,dy in reversed(top)]
        glass.append([(x+f+dx,y+dy,side*(z+d)) for dx,dy in section_xy])
        s=d*(204.4/WIDTH)
        v=27.55-trim
        top=[(-3.22,v-6.),(-3.22,v-1.),(-3.46,v),(-5.82,v),
             (-6.78,v-1.1),(-6.78,v-6.)]
        seal.append([(x+rear(s)+dx,y+dy,side*(z+s))
                     for dx,dy in top+[(dx,-dy) for dx,dy in reversed(top)]])
    a.skin('Mirror glass',23,glass,steps=2,around=1)
    a.skin('Mirror back seal',8,seal,steps=1,around=1)


def housing(a,car,side):
    x,y,z=datums(car)
    depth,height,radius,_,kick,location=CASES[car.id]
    rings=[]
    # The leading surface follows the skewed volume except for a
    # locally flattened lamp pad. The side returns turn into the seal.
    stations=sorted({-HALF,-103.,-99.,-92.,-81.,-54.,-17.,17.,
                     54.,81.,92.,99.,103.,HALF,
                     *(location+float(j) for j in (-23,-18,-11,0,11,18,23))})
    stations=[u for u in stations if abs(u-location)<=23. or abs(u-location)>27. or abs(u)>=97.]
    for u in stations:
        cap=max(0.,(abs(u)-91.)/(HALF-91.))**2.65
        nose=(u+WIDTH*.5)*SWEEP-depth-(SWEEP-CANT)*np.clip(u-location,-23.,23.)
        nose+=cap*(kick if u<0 else radius*.84)
        tail=rear(u)-5.07-cap*2.6
        half=height-5.62*cap
        shoulder=min(radius*(1.-.155*cap),.276*(tail-nose))
        # Deep rounded leading edge, slender return above the optical seal.
        # The signal lives in the planar strip of the forward panel.
        top=[(nose,half-shoulder-6.),(nose,half-shoulder*.66),
             (nose+shoulder*.208,half-shoulder*.197),
             (nose+shoulder*.683,half-.91),(nose+shoulder*1.38,half-.11),
             ((nose+tail)*.5,half+.52),(tail-7.,half-.18),
             (tail-1.38,half-1.21),(tail,half-3.34),(tail,half-9.)]
        p=top+[(dx,-dy) for dx,dy in reversed(top)]
        rings.append([(x+dx,y+dy,side*(z+u)) for dx,dy in p])
    a.skin('Mirror shell',18,rings,steps=2,around=1)
    for direction in (-1,1):
        u=HALF*direction
        at=(x+rear(u)-15.5,y-3.33,side*(z+u))
        normal=np.array([0.,0.,side*direction])
        a.rod('Mirror trim screw',6,at-4.9*normal,at+.53*normal,2.78,2.34,n=10)


def lamp_points(car,side):
    x,y,z=datums(car)
    depth,_,_,_,_,location=CASES[car.id]
    origin=np.array([x+SWEEP*(location+WIDTH*.5)-depth,y-.14,side*(z+location)])
    normal=np.array([-1.,0.,side*CANT])*math.cos(math.atan(CANT))
    across=np.array([CANT,0.,side])*math.cos(math.atan(CANT))
    up=np.array([0.,1.,0.])
    return origin,normal,across,up


def emitter(a,car,side):
    centre,normal,z,y=lamp_points(car,side)
    # Upturned, continuous dark lip. The optical cells are individually
    # seated in the surround with a short hidden root in the well.
    rows=[]
    for x,r,h in [(1.11,14.8,7.68),(1.19,16.1,8.63),(2.56,16.9,9.33),
                  (2.36,18.45,10.65),(.21,19.29,11.46),(-3.66,19.1,11.4)]:
        _,b,u=section(0.,-h,h,r,power=.56,n=16).T
        rows.append(centre+x*normal+b[:,None]*y+u[:,None]*z)
    a.skin('Mirror signal well',8,rows,steps=2,around=1)
    for i in range(-2,3):
        for j in (-1,0,1):
            seat=centre+(5.52*i)*z+(4.95*j)*y
            a.rod('Mirror signal lens',7,seat+normal*.55,seat+normal*3.01,2.39,2.16,n=7)


def returns(parts,car):
    """Re-seat the free ends. Hold both body-end rings of primary stays."""
    old,y0=PROFILES[car.id].cockpit[-2:]
    z0=546.+MIRROR_REACH[car.id]
    x,y,z=datums(car)

    def fit(row,side,share):
        u=side*row[:,2].mean()-z
        depth=CASES[car.id][0]
        centre=x+rear(u)-depth*.525
        row[:,0]=centre+(row[:,0]-row[:,0].mean())*min(1.,depth*share/np.ptp(row[:,0]))

    for p in parts:
        if not p.name.startswith('Mirror '):
            continue
        rows=p.data[0]
        side=-1 if p.group==3 else 1
        delta=np.array([x-old,y-y0,side*(z-z0)])
        if p.name=='Mirror underplane':
            # Maintain a shadow gap under the mirror up to the end socket.
            for row,top,w in zip(rows[-4:],(-33.5,-34.5,-31.5,-27.9),(.3,.79,.96,1.)):
                row+=delta*w
                row[:,1]+=min(y+top-row[:,1].max(),0.)
            for row in rows[-2:]:
                fit(row,side,.492)
        elif p.name=='Mirror saddle':
            for row,w in zip(rows[-3:],(.68,.94,1.)):
                row+=delta*w
                fit(row,side,.548)
        elif p.name=='Mirror blade':
            for row,w,cap in zip(rows[-3:],(.3,.8,1.),(0.,-6.,-13.)):
                row+=delta*w
                row[:,0]+=min(x+cap-row[:,0].max(),0.)
            fit(rows[-1],side,.409)
        elif p.name=='Mirror stalk':
            # The two long swept blades have reversed section order.
            if car.id in ('rb','audi'):
                weights=np.r_[[1.,.97,.75,.4,.13],np.zeros(len(rows)-5)]
            else:
                weights=np.array([0.,0.,.1,.38,.78,.97,1.])
            rows+=weights[:,None,None]*delta
            # Enter the flat lower skin at the forward third of the case.
            col=0 if car.id in ('rb','audi') else -1
            u=side*rows[col,:,2].mean()-z
            mid=x+rear(u)-(44. if col==0 else 38.)
            rows[:,:,0]+=weights[:,None]*(mid-rows[col,:,0].mean())
            if col!=0:
                for row in rows[-4:]:
                    dz=row[:,2].mean()
                    row[:,2]=dz+(row[:,2]-dz)*min(1.,9.35/np.ptp(row[:,2]))
                for row,weight in zip(rows[-3:],(.28,.83,.96)):
                    original=row[:,0].copy()
                    fit(row,side,.49)
                    row[:,0]=row[:,0]*weight+original*(1.-weight)
                    if car.id=='aston_martin':row[:,0]+=3.9
        elif p.name=='Mirror rail':
            # Turn early enough to keep the inboard sightline clear.
            shoulder=rows.mean(axis=0)
            centre=[x-34.,y-25.,side*(z-146.)]
            shoulder+=centre-shoulder.mean(axis=0)
            end=[x-21.,y-17.,side*(z-91.)]
            rows[-1]+=end-rows[-1].mean(axis=0)
            p.data=(np.array([rows[0],shoulder,shoulder+[6.,1.4,29.*side],rows[-1]]),8,p.data[2])
        elif p.name=='Mirror arch':
            # The AMR26 crest occupies the raised inlet shoulder. Only
            # its high mid-span needs to settle under the new lower lip.
            a=rows[:,:,1].max(axis=1)-y
            rows[:,:,1]-=np.maximum(0.,a+34.)[:,None]
            rows[3,:,1]+=12.
        elif p.name=='Mirror ledge':
            rows[:3]+=np.array([1.,.86,.51])[:,None,None]*delta
            rows[:3,:,1]-=np.array([.9,6.,3.])[:,None]


def form(a,c):
    """Preserve the mount footprints. Re-seat the free ends and replace the head."""
    a.pieces[:]=[p for p in a.pieces if p.name not in REPLACED]
    returns(a.pieces,c)
    for side in (-1,1):
        a.group=3 if side<0 else 4
        housing(a,c,side)
        optic(a,c,side)
        emitter(a,c,side)
