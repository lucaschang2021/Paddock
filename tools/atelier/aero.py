"""Front and rear wing assemblies, turning vanes, plank and diffuser."""
import math
import numpy as np


def foil(point, thickness):
    # Cosine-spaced, closed airfoil with a rolled leading edge and a small
    # trailing radius. Cross-section is normal to the span, in the XY plane.
    row = []
    for i in range(20):
        u = math.tau*i/20
        f = (1-math.cos(u))/2
        x,y,z = point(f)
        row.append((x, y+thickness*math.sin(u)*(1.35-.98*f), z))
    return row


def front(c,z,f):
    q = abs(z)/693
    sweep,rise = c.nose[-2:]
    x = c.front-1015+sweep*(math.sqrt(q*q+.058)-.241)+(460-91*q*q)*f
    y = 73+rise*(1-math.cos(math.pi*q))*.5+(76+42*q*q)*f**1.56
    return x,y,z


def front_wing(a,c):
    a.group = 1
    delta = c.front+1645
    for i,(start,stop,thick) in enumerate([(0,.444,14),(.427,.743,9),(.719,1,7)]):
        rows = []
        for z in np.linspace(-695,695,21):
            def station(f):
                x,y,_ = front(c,z,start+(stop-start)*f)
                return x,y+i*13,z
            rows.append(foil(station,thick))
        a.skin(('Main plane','First flap','Trim flap')[i],9,rows,3,2)
    sweep = c.nose[3]
    adj = (sweep-264)*.77
    for s in (-1,1):
        def xx(x):
            return x+delta+adj
        # Front wing endplates and outboard tunnels.
        rise = c.nose[4]-91
        a.loft('Front endplate',17,[(xx(-2582),107,149,8,711*s),
            (xx(-2507),96,260+rise,11,699*s),(xx(-2315),94,338+rise,12,691*s),
            (xx(-2100),109,382+rise,10,691*s),(min(xx(-2041),c.front-374),113,416+rise,8,693*s),
            (min(xx(-2028),c.front-365),122,395+rise,5,692*s)],.32,20,steps=5)
        a.loft('Outboard tunnel',0,[(s*z,y-8,y+8,width,xx(cx)) for z,y,width,cx in [
            (687,149,211,-2269),(711,107,242,-2284),(769,82,254,-2296),
            (831,99,254,-2299),(872,177,242,-2288),(918,164,223,-2284),
            (944,107,191,-2286)]],.38,20,axis=2,steps=5)
        angle = c.aero[4]
        if angle:
            dy = 215*math.sin(math.radians(angle))
            a.loft('Outwash vane',17,[(s*z,low-5,low+5,chord,xx(x)) for z,low,chord,x in [
                (691,238,185,-2274),(764,241+dy*.32,155,-2251),
                (865,241+dy*.72,105,-2221),(916,235+dy,43,-2186)]],.39,12,axis=2,steps=6)
        # Separate inboard pylon supports on the second element for W17 and AMR26.
        flap = .55 if c.id in ('mercedes','aston_martin') else .318
        lower = front(c,73*s,flap)
        a.rod('Nose pylon',0,lower,(-2428+delta,203,67*s),49,42,16,.165)
        for z in (159,307,481,623):
            for f in (.433,.727):
                x,y,_ = front(c,s*z,f)
                h = 0 if f<.6 else 13
                a.rod('Slot gap separator',7,(x-17,y+h,s*z),(x+11,y+h+18,s*z),3.4,n=8)
        x,y,z = front(c,s*578,.91)
        a.rod('Flap actuator',6,(x,y+17,z),(x+26,y+112,z),7,4)
        a.rod('Actuator collar',20,(x+23,y+108,z),(x+26,y+116,z),9,n=10)


def rear_wing(a,c):
    a.group = 2
    y0,bow,sweep,spacing,_,_ = c.aero
    for i in range(2):
        rows = []
        for z in np.linspace(-531,531,17):
            t = abs(z/531)
            def station(f):
                if i == 0:
                    return (2024+sweep*t**2+314*f*(1-.095*t*t),
                            y0+bow*t**2.4+106*f**1.63, z)
                return (2255+sweep*t**2+196*f*(1-.065*t*t),
                        y0+109+bow*.85*t**2.4+(135-.40*bow*t**2)*f**1.32,z)
            rows.append(foil(station,19 if i==0 else 11))
        a.skin(('Rear wing main plane','Active rear flap')[i],10,rows,3,2)
    for s in (-1,1):
        y = y0+bow
        a.loft('Rear endplate',15,[(1998+sweep,y-35,y+123,10,521*s),
            (2039+sweep,y-159,y+162,13,524*s),(2240+sweep,y-409,y+209,12,530*s),
            (2418+sweep,y-132,y+230,12,531*s),(2456+sweep,y-21,y+217,10,531*s),
            (2461+sweep,y+35,y+194,7,530*s)],.33,20,steps=5)
        a.rod('Rear endplate LED',12,(2449+sweep,y+33,532*s),(2455+sweep,y+186,532*s),6,n=8)
        a.rod('Wing pivot',7,(2315+sweep,y+125,516*s),(2315+sweep,y+125,545*s),17,n=16)
        a.rod('Pivot retainer',6,(2315+sweep,y+125,543*s),(2315+sweep,y+125,547*s),10,n=6)
        for z in (211,431):
            x = 2298+sweep*(z/531)**2
            h = y0+bow*(z/531)**2
            a.rod('Flap hinge',0,(x-21,h+73,z*s),(x+8,h+140,z*s),12,7,10,.32)
    for z in ((-spacing/2,spacing/2) if spacing else (0,)):
        a.loft('Rear pylon',0,[(362,1811,1963,16,z),(490,1941,2100,16,z),
               (y0-32,2032,2224,11,z),(y0+35,2146,2240,9,z)],.52,16,axis=1,steps=7)
    a.loft('Active wing servo',6,[(2122,y0+4,y0+34,26),(2218,y0+35,y0+126,25),
           (2289,y0+84,y0+144,17)],.53,16)
    if c.id == 'ferrari':
        a.skin('Exhaust winglet',0,[foil(lambda f:(2116+132*f,443+46*f**1.33,z),8)
               for z in (-167,-114,114,167)],6,2)
        for s in (-1,1):
            a.rod('Exhaust winglet strut',0,(2063,345,86*s),(2174,464,86*s),15,8,10,.42)


def floor(a):
    a.group = 7
    a.loft('Carbon floor',0,[(-1165,46,71,230),(-1100,42,80,526),(-978,41,93,723),
         (-732,38,94,744),(192,37,86,752),(972,39,86,737),(1191,39,88,698),
         (1330,44,94,529),(1458,54,99,388),(1741,93,145,379),(2153,214,244,454)],
         .19,32,steps=5)
    a.loft('Skid plank',21,[(-1141,44,63,74),(-1081,29,58,144),(-932,26,60,148),
        (612,26,60,148),(1261,28,62,144),(1503,51,96,130)],.2,20,steps=4)
    for x in (-943,-276,621,1211):
        for s in (-1,1):
            a.rod('Titanium skid',7,(x,22,94*s),(x,45,94*s),32,n=20)
            a.rod('Skid socket',6,(x,21,94*s),(x,24,94*s),12,n=8)
    for s in (-1,1):
        for z in (293,463,632):
            a.loft('Floor strake',0,[(-891,44,57,6,z*s),(-548,27,61,8,z*s),
                (812,24,62,8,(z-60)*s),(1398,42,82,6,z*.61*s)],.48,12,steps=6,around=1)
        a.loft('Floor edge',0,[(-948,64,112,6,693*s),(-799,65,130,11,722*s),
            (-391,66,104,10,743*s),(379,52,96,11,743*s),(995,62,128,9,715*s),
            (1246,60,97,6,634*s)],.4,12,steps=6)
        for j in range(3):
            a.loft('Floor scroll',0,[(940+j*75,66,94,4,680*s),
                (1070+j*68,62,125,6,685*s),(1086+j*64,71,84,6,604*s)],.35,10,around=1)
    for z in np.linspace(-439,439,9):
        a.loft('Diffuser fence',0,[(1549,59,116,5,z*.71),(1776,66,141,6,z*.81),
           (2072,79,227,5,z*.97),(2148,82,242,4,z)],.28,12,steps=5,around=1)


def boards(a,c):
    a.group = 7
    for s in (-1,1):
        for j in range(4):
            z = s*(307+j*117)
            a.loft('Underfloor fence',0,[(-1054,67,144,6,z),(-966,64,257,8,z+44*s),
                (-734,71,133,6,z+68*s)],.31,12,around=1)
        split = c.id in ('mclaren','redbull','williams','audi','alpine')
        high = 376 if c.id in ('haas','ferrari','rb') else 345
        for i in range(2 if split else 1):
            low = 123 if i==0 else 246
            top = 231 if split and i==0 else high
            a.loft('Tyre wake board',19,[(-999+27*i,low,top-72,11,691*s),(-883+28*i,low,top,14,726*s),
                 (-591,low+6,top-8,12,749*s),(-302,low+53,top-26,7,724*s)],.31,16,steps=7)
        for x,z in [(-907,708),(-666,725),(-491,727)]:
            a.rod('Board hanger',0,(x,75,688*s),(x+10,211,z*s),10,7,10,.58)
