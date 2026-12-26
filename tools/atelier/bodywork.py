"""Body station design for the eleven display assemblies, dimensions in mm."""
import math
import numpy as np
from geometry import section, sample


def fastening(a,p,n,size=3.3):
    """Recessed dark seat and a small titanium quarter-turn head."""
    a.rod('Panel fastener seat',8,p-1.35*n,p+.48*n,size*1.17,size,n=12)
    a.rod('Panel fastener head',6,p+.32*n,p+.93*n,size*.71,size*.61,n=10)
    a.rod('Hex socket',8,p+.80*n,p+1.07*n,size*.31,n=6)


def duct(ring, lip, run):
    """Roll a single surface from the inner bulkhead, over the rim, out to the shoulder.

    The lips may overhang. The first and last rings are planar for solid closures.
    """
    mid = ring.mean(axis=0)
    inset = ring-mid
    lining = []
    for dx,scale,lean in [(run,.69,0),(run*.58,.80,.45),(20,.84,.94),(1,.875,1),
                          (-5,.924,1),(-5,.973,1),(5,1.023,.98),(53,1.105,.60)]:
        row = mid + inset*scale
        row[:,0] += dx + lip*lean
        lining.append(row)
    return lining


def monocoque(a,c):
    a.group = 0
    tip,width,crown,_,_ = c.nose
    offset = c.front+1645
    # Narrow boats and broader snouts have their own lower keels and crown lines.
    a.loft('Survival cell and nose',1,[
        (-2562+offset,168,209,tip*.28),(-2555+offset,148,227,tip*.43),
        (-2527+offset,146,245,tip*.5),(-2475+offset,160,265,tip*.55),
        (-2250+offset,210,333,tip*.59),(-1944+offset,crown-240,crown-89,width*.442),
        (c.front,crown-181,crown,width*.5),(-1290,343,585,width*.58),
        (-1000,329,645,208),(-810,222,655,245),(-682,109,663,266),
        (-634,86,641,269),(-570,73,452,262),(-487,65,395,249),(-198,64,365,263),
        (186,64,388,288),(760,75,391,253),(1390,132,342,168),(1980,194,365,103)],
        power=.53,n=32,steps=5,around=2)
    shell = a.pieces[-1]
    # The fairing is fixed to the tub. The two suspension types use separate stays.
    for s in (-1,1):
        a.loft('Cockpit surround',1,[(-795,249,611,63,172*s),(-653,208,667,69,195*s),
            (-440,222,646,49,239*s),(-197,215,626,46,244*s),(37,245,668,52,246*s),
            (216,232,717,78,217*s),(478,207,600,83,195*s)],.60,n=20,steps=4)
    if c.id in ('mercedes','mclaren','redbull'):
        # Locate the flush adjuster on the crown, following its actual slope.
        p,n,_ = sample(shell)
        crown = p.shape[1]//4
        i = np.argmin(abs(p[:,crown,0]+2220-offset))
        head = p[i,crown]
        axis = n[i,crown]*np.sign(n[i,crown,1])
        a.rod('Front adjuster bezel',6,head-3*axis,head+.8*axis,9,8)
        a.rod('Front adjuster socket',8,head+.2*axis,head+1.1*axis,5,n=8)


def shoulder(x,bottom,top,outer,cut,gutter,s,team):
    # Keep the lip a smooth return into the undercut. The inboard wall goes under
    # the centre fairing. On the outer flank the widest point sits above mid-height.
    b = max(outer*.41, min(176,outer*.47)) if outer<360 else 164
    h = top-bottom
    span = outer-b
    cut = min(cut,span*.68)
    tilt = {'mercedes': 30, 'ferrari': 41, 'aston_martin': 49, 'audi': 14}.get(team,9)
    tilt = min(tilt,h*.18)
    # Points follow the matching inlet ring, from outside past the crown.
    pts = [(outer, .64), (outer-1,.80), (outer-.035*span,.935),
           (outer-.106*span,.986), (outer-.233*span,1), (outer-.379*span,.991),
           (outer-.5*span,.988), (b+span*.373,.997), (b+span*.224,1.026),
           (b+span*.123,1.051), (b+span*.041,1.041), (b,.904),
           (b,.654), (b,.407), (b,.154), (b+.026*span,.042),
           (b+.128*span,.006), (b+.267*span,0), (b+.39*span,.005),
           (outer-cut-span*.17,.028), (outer-cut,.081),
           (outer-.71*cut,.181), (outer-.24*cut,.324), (outer,.485)]
    frame = []
    for j,(z,k) in enumerate(pts):
        y = bottom+k*h
        if j<=11:
            y += tilt*(1-(z-b)/span)
            y -= gutter*math.exp(-((j-6.32)/1.94)**2)
        frame.append((x,y,s*z))
    return frame


def sidepod(a,c,s,*,stations=None):
    a.group = 3 if s<0 else 4
    x,inside,outside,bottom,top,projection = c.inlet
    if stations is not None:
        from track_radiators import pod
        pod(a,c,s,stations)
        return mirrors(a,s,x,top,outside)
    team = c.id
    t = np.arange(24)*math.tau/24
    power = {'haas':.29,'cadillac':.43,'audi':.59,'rb':.88,'alpine':.8,
             'ferrari':.47, 'redbull':.71}.get(team,.57)
    rim = section(x,bottom,top,(outside-inside)/2,(outside+inside)/2,power,24)
    z = (rim[:,2]-inside)/(outside-inside)
    yf = (rim[:,1]-bottom)/(top-bottom)
    if team == 'ferrari':
        # A short inner leg curves into the broad rounded P-shaped outer head.
        rim[:,1] += 92*(1-yf)*np.clip((z-.26)*2.18,0,1)
        rim[:,2] -= 19*(1-yf)
    elif team == 'rb':
        rim[:,1] -= 54*z*z
        rim[:,1] += (1-yf)*55*(1-z)
    elif team == 'audi':
        rim[:,2] += 37*yf*yf
        rim[:,1] -= 17*z
    elif team in ('aston_martin','mercedes'):
        rim[:,1] += 41*(1-yf)*z-19*z*z*yf
    elif team == 'redbull':
        rim[:,1] += 36*z*(1-yf)
    elif team == 'mclaren':
        rim[:,1] += 58*z*(1-yf)-17*z
    rim[:,2] *= s
    profile = duct(rim,(yf-.5)*projection + 24*(z-.5),126)
    for station,(outer,low,high,cut,gutter) in zip((-286,-10,435,902,1285,1641),c.shoulders):
        profile.append(shoulder(station, low, high, outer, cut, gutter, s, team))
    # The first two spans form the recessed throat, the rim is painted.
    a.skin('Sidepod and radiator throat',2,profile,5,3,lining=((2,8),))
    # Fastener axes follow each constructor's own rolled surface.
    p,n,_ = sample(a.pieces[-1])
    for i,j in ((31,10),(31,14),(31,18),(31,22),(31,26),(36,9),(40,9),(44,10),(48,11)):
        normal = n[i,j]*np.sign(n[i,j,1])
        fastening(a,p[i,j],normal)
    # The shutter sits behind the rolled inlet. Its vane endpoints follow the
    # upper and lower halves of the first section even on the P-shaped duct.
    row = profile[0]
    t = row[:,2]*s
    for u in np.linspace(.10,.90,11):
        z = t.min()+u*np.ptp(t)
        low = np.interp(z, np.r_[t[12:],t[:1]], np.r_[row[12:,1],row[:1,1]])
        high = np.interp(z,t[:13][::-1],row[:13,1][::-1])
        if high-low>9:
            a.rod('Radiator stay',6,(x+111,low-3,z*s),(x+115,high+3,z*s),2.1,1.8,n=8)
    # Small guide vanes in the mouth, including a divider in the vertical inlet.
    if team == 'audi':
        a.rod('Vertical inlet bridge',0,(x+23,440,262*s),(x+36,451,469*s),11,8,10,.24)
    elif team in ('williams','alpine','cadillac','haas'):
        a.rod('Inlet stay',0,(x+36,bottom+1,448*s),(x+14,top-3,456*s),8,5,10,.36)
    mirrors(a,s,x,top,outside)


def mirrors(a,s,x,top,outside):
    # Mirrors have two tapered carbon supports with an optical insert and a cap.
    a.rod('Mirror stalk',0,(x+68,top-15,(min(514,outside-29))*s),
          (-508,714,513*s),9,6,10,.56)
    a.rod('Mirror stabiliser',0,(-526,618,205*s),(-519,698,314*s),14,10,12,.6)
    a.rod('Mirror rail',0,(-520,698,307*s),(-509,695,609*s),11,8,10,.48)
    a.loft('Mirror shell',18,[(444*s,702,735,34,-512),(465*s,688,749,52,-513),
        (614*s,688,751,51,-489),(648*s,694,744,32,-479)],.41,16,axis=2,steps=6)
    a.loft('Mirror glass',23,[(464*s,705,730,3,-469),(477*s,696,742,5,-459),
        (611*s,697,741,6,-432),(629*s,703,734,4,-438)],.34,12,axis=2)
    a.rod('Mirror tip vane',0,(-511,745,482*s),(-486,746,618*s),6,4,10,.37)
    for at in (467,621):
        a.rod('Mirror trim screw',6,(-529,723,at*s),(-556+(at-467)*.19,723,at*s),2.4,n=8)


def engine(a,c):
    a.group = 5
    width,height,tri,dividers,gills,fin = c.cooling
    wide = width*.5
    slim = {'redbull':.78,'ferrari':.84,'aston_martin':.89,'rb':1.05,'haas':.95}.get(c.id,1.0)
    a.loft('Engine cowling',3,[(101,368,627,190),(154,278,730,267),(251,209,810,315),
        (361,186,948,311*slim),(483,181,979,288*slim),(634,157,948,269*slim),
        (986,138,775,227*slim),(1419,139,584,177*slim),(1785,165,501,139),
        (2038,226,429,102)],.97,32,steps=5,around=2)
    ridge = {
        'long':[(710,958),(1040,902),(1415,849),(1497,836),(1510,825),(1590,513)],
        'step':[(733,958),(805,953),(821,945),(838,889),(852,885),(1458,860),(1508,849),(1550,486)],
        'sail':[(744,957),(1211,923),(1510,902),(1556,895),(1573,875),(1600,482)],
        'cut':[(722,936),(1168,818),(1380,756),(1422,739),(1504,532),(1551,481)],
        'short':[(733,935),(1042,840),(1312,798),(1397,787),(1413,760),(1442,543)]
    }[fin]
    a.loft('Dorsal fin',13,[(363,565,964,41),(525,519,974,24)] +
           [(x,392 if x>950 else 485,y,10 if x>840 else 16) for x,y in ridge],.28,n=16,steps=5)
    rim = section(164,970-height,970,wide,power=.83,n=24)
    f = (rim[:,1]-(970-height))/height
    rim[:,2] *= 1 + tri*(.78-1.69*f)
    rings = duct(rim,(f-.5)*-26,109)
    for x,base,roof,w in [(313,746,983,wide+7),(451,722,976,wide),(602,702,936,wide*.79),
                          (828,643,842,wide*.5)]:
        rings.append(section(x,base,roof,w,n=24,power=.88))
    a.skin('Roll hoop intake',3,rings,5,3,lining=((2,8),(3,4)))
    if dividers:
        for offset in np.linspace(-1,1,dividers+2)[1:-1]:
            z = width*offset*.5
            a.rod('Airbox splitter',0,(183,971-height,z*1.08),(175,968,z*.77),6,4,10,.58)
    if c.id in ('ferrari','aston_martin','haas'):
        for s in (-1,1):
            a.loft('Airbox horn',3,[(201,826,865,8,wide*.97*s),
                   (241,824,949,23,wide*1.21*s),(305,812,977,17,wide*1.30*s),
                   (408,801,865,5,wide*1.19*s)],.68,12)
    for s in (-1,1):
        # Staggered lips on the shoulder of the engine cover follow its changing breadth.
        for i in range(gills):
            t = i / max(1,gills-1)
            x = 474+429*t
            z = (255-45*t)*slim
            y = 700-123*t
            a.loft('Cooling gill',8,[(x-21,y-41,y-13,14,s*z),
                   (x-6,y-76,y+73,23,s*(z+1)),(x+14,y-71,y+76,24,s*(z-4)),
                   (x+22,y-34,y+38,11,s*(z-21))],.45,12,steps=4,around=1)
            a.rod('Louvre lip',3,(x-16,y-56,(z+20)*s),(x+4,y+60,(z-6)*s),7,4,10,.62)
    a.box('Camera tower',0,301,1000,0,63,87,47)
    a.loft('Onboard camera',0,[(-134,1041,1070,32,305),(-112,1034,1076,53,302),
        (112,1034,1076,53,302),(134,1041,1070,32,305)],.43,12,axis=2,steps=6)
    for s in (-1,1):
        a.rod('Camera lens surround',6,(265,1056,96*s),(247,1056,96*s),14,11)
        a.rod('Lens',23,(249,1056,96*s),(245,1056,96*s),8)
    a.rod('Telemetry antenna',0,(301,1072,0),(301,1099,0),4,2.5)
