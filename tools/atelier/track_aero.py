"""Three-element front wing and folded rear endplates for the circuit builds.

Coordinates are control stations in mm in the loaded model frame. Each foil
has a rolled leading edge, a finite trailing radius and independently sampled
hinges. Endplate, diveplane and tunnel are separate solids.
"""
import math
import numpy as np

from aero import foil
from track_aperture import rear_height
from geometry import sample


# Outboard sweep and the rise above the low centre. At the shoulder a
# second local radius forms the spoon or a hollow ahead of the front tyre.
# The two outer heights govern the tunnel lip and the gurney respectively.
FRONT={
    'mercedes':    (248,90,63,  5,-10,147,296,399),
    'ferrari':     (222,90,53, 14, -8,151,219,378),
    'mclaren':     (276,92,59, 20,  6,132,209,393),
    'redbull':     (274,97,66, 21,-12,167,233,361),
    'aston_martin':(217,88,55, 24,-14,154,224,385),
    'alpine':      (255,80,60, 29,-22,143,239,376),
    'williams':    (212,90,42,  7, 13,126,214,387),
    'rb':          (259,91,51,  8, -6,154,226,355),
    'haas':        (234,91,71, 12, -8,151,216,361),
    'audi':        (267,102,47, 16,-12,142,249,372),
    'cadillac':    (236,89,59, 20, -7,139,230,382)
}


def leading(c,z,f):
    q=abs(z)/654
    sweep,low,rise,bump,dip,*_=FRONT[c.id]
    x=c.front-1249+sweep*(math.sqrt(q*q+.035)-.187)*1.18
    x+=(475+43*q-81*q*q)*f
    y=low+rise*(1-math.cos(math.pi*q))*.5
    y+=bump*math.exp(-((q-.598)/.159)**2)+dip*math.exp(-((q-.822)/.106)**2)
    y+=(76+34*q*q+16*math.sin(q*math.pi))*f**1.55
    if c.id=='mercedes':
        # Shallower incidence building up to the upper outboard flap.
        # Keep leading edge height, chord and the swept end joint fixed.
        y-=(22+32*math.exp(-((q-.404)/.352)**2))*f**1.39
    return x,y,z


def front_package(a,c):
    a.group=1
    lower=sample(next(p for p in a.pieces if p.name=='Survival cell and nose'))[0]
    sweep,low,rise,bump,dip,lip,vane,peak=FRONT[c.id]
    for i,(start,stop,gauge) in enumerate([(0,.442,13.1),(.416,.738,8.7),(.709,1.,6.1)]):
        rows=[]
        for z in np.linspace(-655,655,29):
            def station(f):
                x,y,_=leading(c,z,start+(stop-start)*f)
                return (x,y+i*12.8,z)
            rows.append(foil(station,gauge))
        a.skin(('Main plane','First flap','Trim flap')[i],9,rows,3,2)
    delta=sweep-242
    centre=c.front-817+delta*.7
    for s in (-1,1):
        # A rounded front, a sharp rising heel and a closed tunnel underneath.
        a.loft('Front endplate',17,[(centre-273,134,148,7,662*s),
            (centre-267,106,201,10,661*s),(centre-219,94,241,12,656*s),
            (centre-130,87,283,12,652*s),(centre+66,90,peak-18,11,652*s),
            (centre+189,94,peak+2,10,654*s),(centre+245,102,peak,9,659*s),
            (centre+267,108,peak-21,9,662*s),(centre+278,127,peak-65,7,665*s)],
            .34,16,steps=4)
        # A thin lip wraps continuously under the two outer vanes.
        tunnel=[(647,151,206,16),(660,99,246,2),(690,82,262,0),
                (736,80,266,0),(781,83,264,-1),(812,94,258,1),
                (841,lip-12,251,1),(869,lip,245,6),(890,lip-3,238,9),
                (915,lip-19,227,12),(937,lip-46,205,16)]
        a.loft('Outboard tunnel',0,[(s*z,y-6.5,y+6.5,w,centre+dx)
            for z,y,w,dx in tunnel],.42,16,axis=2,steps=4)
        a.loft('Endplate shoe',0,[(centre-255,95,104,21,666*s),
            (centre-217,84,99,61,669*s),(centre+68,82,96,57,679*s),
            (centre+238,94,107,37,673*s)],.46,14,steps=5)
        dy=185*math.sin(math.radians(c.aero[4]))
        # The W17 diveplane rolls back into its support closer to the tyre.
        span=.847 if c.id=='mercedes' else 1.
        a.loft('Outwash vane',17,[(s*(651+(z-651)*span),h-4.8,h+4.8,w,centre+v)
            for z,h,w,v in [(651,vane,176,20),(724,vane+dy*.22,141,37),
                 (832,vane+dy*.73,112,68),(893,vane+dy,65,103),
                 (914,vane+dy-7,34,134)]],.43,12,axis=2,steps=5)
        if c.id in ('mercedes','ferrari','aston_martin','rb','williams','audi'):
            # A second short return, flush with the painted endplate.
            a.loft('Vane return',0,[(651*s,vane+24,vane+33,103,centre+94),
                (675*s,vane+26,vane+34,97,centre+94),
                (707*s,vane+31,vane+36,66,centre+99)],.44,10,axis=2,steps=4)
        for dz in (114,154):
            a.rod('Endplate bolt',6,(centre+dz,peak-51,647*s),
                  (centre+dz,peak-51,668*s),4,3.2,n=10)
        # The pylon attaches at its own chordwise station on the foil.
        flap=.54 if c.id in ('mercedes','aston_martin') else .323
        bx,by,bz=leading(c,s*68,flap)
        # Close the pylon at the actual lower skin. An assumed constant
        # height can leave an open gap below a high nose.
        mount=bx-27
        half=lower.shape[1]//2
        j=np.argmin(abs(lower[:,0,0]-mount))
        throat=lower[j,half:]
        ycap=np.interp(bz,throat[:,2],throat[:,1])+21
        a.loft('Nose pylon',0,[(by-6,bx-53,bx+57,7.9,bz),
             (by+6,bx-61,bx+66,8.5,bz),(by+22,bx-57,bx+55,7.8,bz),
             (ycap-8,mount-54,mount+59,8,bz),
             (ycap,mount-47,mount+52,8.6,bz)],.65,14,axis=1,steps=5)
        for z in (134,271,449,604):
            for f in (.426,.715):
                x,y,_=leading(c,s*z,f)
                h=0 if f<.6 else 13
                a.rod('Slot gap separator',7,(x-17,y+h-2,s*z),(x+11,y+h+19,s*z),3.4,n=8)
        x,y,z=leading(c,s*566,.9)
        cap=63 if c.id=='mercedes' else 101
        a.rod('Flap actuator',6,(x,y+18,z),(x+26,y+cap,z),6.7,4)
        a.rod('Actuator collar',20,(x+23,y+cap-4,z),(x+26,y+cap+5,z),8.4,n=10)
        a.rod('Flap actuation link',0,(x+25,y+cap-4,z),(x+19,y+39,z+s*40),5,4,10,.63)


def tailplane(a,c,profile):
    a.group=2
    lead,end,foot,top,base,taper=profile.wing
    _,bow,sweep,spacing,*_=c.aero
    # The main aerofoil rises outboard from its saddle. The flap travels
    # on four pivots under a central servo. The exit is open between them.
    lead=max(1878,lead)
    top=rear_height(profile)
    centre=top-151
    base=min(346,base)
    pivot=2258
    for i in range(2):
        rows=[]
        for z in np.linspace(-557,557,25):
            q=abs(z)/557
            def station(f):
                if not i:
                    x=1917+293*f+q*q*(sweep*.36+9)
                    y=centre+(36+bow*.36)*q**2.1+(67-28*q*q)*f**1.62
                else:
                    x=2173+199*f+q*q*(sweep*.32-7)
                    y=centre+75+(27+bow*.29)*q**2.1+(71-42*q*q)*f**1.22
                return x,y,z
            rows.append(foil(station,12.4 if i==0 else 7.5))
        a.skin(('Rear wing main plane','Active rear flap')[i],10,rows,3,2)
    for s in (-1,1):
        # Lateral position follows the folded endplate section. It meets
        # the diffuser inside the wheel and sweeps out to the flap.
        a.loft('Rear endplate',15,[
            (base,foot-18,end-taper-33,8,s*358),
            (base+9,foot-38,end-taper-7,11,s*358),
            (base+33,foot-58,end-taper-1,12,s*359),
            (414,foot-74,end-taper+2,13,s*361),
            (468,foot-112,end-taper+17,13,s*382),
            (585,lead+94,end-taper*.49,14,s*464),
            (686,lead+38,end-15,15,s*537),
            (748,lead+7,end-3,13,s*557),
            (top-109,lead,end,13,s*561),
            (top-53,lead,end,12,s*561),
            (top-11,lead+6,end-1,11,s*561),
            (top-4,lead+23,end-2,10,s*561),
            (top,lead+58,end-13,9,s*561)],.30,20,axis=1,steps=4)
        a.rod('Rear endplate LED',12,(end-8,top-144,570*s),
              (end-6,top-14,570*s),5,n=10)
        a.loft('Lower trailing blade',0,[(foot-124,base+9,base+21,13,s*351),
            (foot-77,base,base+32,38,s*351),(end-taper-48,base-7,base+29,41,s*356),
            (end-taper-7,base+2,base+24,17,s*356)],.45,14,steps=4)
        # A separate mount at the diffuser. Keep the attachment broad
        # enough to carry the recessed auxiliary lamp.
        a.loft('Rear light plinth',0,[(2114,214,253,42,s*355),
            (2185,204,base+56,49,s*355),(end-taper-58,207,base+51,41,s*355),
            (end-taper-25,229,base+38,35,s*355)],.42,14,steps=4)
        for j in range(4):
            a.box('Auxiliary lamp',12,end-taper-24,245+j*19,355*s,6,11,59)
        for v in range(3):
            a.rod('Endplate fastener',6,(end-21,top-25-47*v,562*s),
                  (end-21,top-25-47*v,574*s),3.75,n=10)
        a.rod('Wing pivot',7,(pivot,top-48,548*s),(pivot,top-48,575*s),15,n=16)
        a.rod('Pivot retainer',6,(pivot,top-48,574*s),(pivot,top-48,577*s),9,n=6)
        for z in (212,441):
            h=centre+(40+(bow*.32))*(z/557)**2
            a.rod('Flap hinge',0,(2163,h+45,z*s),(2204,h+88,z*s),10,7,10,.38)
    for z in ((-spacing/2,spacing/2) if spacing else (0,)):
        a.loft('Rear pylon',0,[(362,1811,1963,16,z),(490,1918,2079,16,z),
              (centre-36,2016,2144,11,z),(centre+54,2091,2166,9,z)],
              .52,16,axis=1,steps=7)
    a.loft('Active wing servo',6,[(2104,centre+32,centre+64,24),
           (2196,centre+53,centre+103,23),(2289,centre+73,centre+120,17)],.53,16)
    if c.id=='ferrari':
        a.skin('Exhaust winglet',0,[foil(lambda f:(2116+132*f,443+46*f**1.33,z),8)
               for z in (-167,-114,114,167)],6,2)
        for s in (-1,1):
            a.rod('Exhaust winglet strut',0,(2063,345,86*s),(2174,464,86*s),15,8,10,.42)
