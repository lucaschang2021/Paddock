"""Uprights, wheel assemblies, cockpit fittings and thermal hardware."""
import math
import numpy as np
from geometry import section
from edition import TRACK

# Common parts are uploaded once. Only the front axle needs a longitudinal
# translation on the shorter display chassis. These are model dimensions.
# Track uses a 6 mm narrower station on each front stub axle. Keep the
# design studies, wheel seat widths and static tyre diameters unchanged.
AXLES = [(-1645, 784 if TRACK else 790, 280, 353), (1745, 744, 375, 355)]


def corners(a,c=None,*,circuit=False,prior_root=False):
    for axle,(station,z,width,y) in enumerate(AXLES):
        for s in (-1,1):
            a.group = 8+axle*2+int(s>0)
            if c is None:
                wheel(a,station,y,z,width/2,s,circuit=circuit)
            else:
                x = station if axle else c.front
                # Keep the wheels in axle-local coordinates until assembly.
                if circuit:
                    from track_wheels import seats
                    inner=-seats(axle)[0]
                else:
                    spokes(a,c,station,y,z,width/2,s)
                    inner=width/2
                a.group = 0
                if circuit:
                    from track_links import suspension as circuit_suspension
                    circuit_suspension(a,c,x,y,z,inner,s,axle,prior_root=prior_root)
                else:
                    suspension(a,c,x,y,z,inner,s,axle)


def brake_ducts(a,x,y,z,d,s):
    """The two friction faces are bridged by swept vanes, open at both ends."""
    for i in range(28):
        theta = math.tau*i/28
        c,sn = math.cos(theta), math.sin(theta)
        rows = []
        for r,u,w in [(87,-2,4.2),(114,0,4.9),(142,9,4.3),(162,19,2.8)]:
            row = section(r,u-w,u+w,11.65,s*(z+d-83),power=.35,n=8)
            row[:,:2] = row[:,:2] @ np.array([[c,sn],[-sn,c]]) + [x,y]
            rows.append(row)
        a.skin('Rotor cooling vane',6,rows,steps=3,around=1)


def wheel(a,x,y,z,d,s,*,circuit=False):
    def turn(name,mat,profile,n=72,smooth=False):
        a.lathe(name,mat,x,y,z*s,s,profile,n,smooth)
    # The tyre returns through the bead. Its rounded crown is tangent to the road.
    turn('Slick',5,[(226,-d+9),(241,-d-2),(269,-d-6),(y-49,-d-6),
        (y-27,-d-1),(y-11,-d+6),(y-3,-d+17),(y,-d+33),(y,-d+67),(y,0),
        (y,d-67),(y,d-33),(y-3,d-17),(y-11,d-6),(y-27,d+1),(y-49,d+6),
        (269,d+6),(241,d+2),(226,d-9),(226,0)],112,True)
    # Leave an uninterrupted print band across the outboard sidewall.
    ribs=[(257,d+5.5)] if circuit else [(243,d+.88),(255,d+3.83),(320,d+2.22),(323,d+1.39)]
    for r,lip in ribs:
        turn('Tyre sidewall rib',5,[(r-1.2,lip-2.8),(r-1.1,lip+.36),
            (r,lip+1.11),(r+1.1,lip+.45),(r+1.35,lip-2.9)],96,True)
    if circuit:
        from track_wheels import wheel_rim
        wheel_rim(a,x,y,z,d,s)
        from track_stamp import emboss
        emboss(a,x,y,z,d,s)
    else:
        turn('Rim barrel',6,[(205,-d),(229,-d),(231,-d+13),(226,-d+25),
            (226,d-12),(231,d-8),(230,d+3),(218,d+7),(207,d+3),(202,d-10),
            (201,d-22),(213,d-30),(216,-d+8)],80)
        turn('Rim bright lip',7,[(212,d+3),(215,d+7.3),(217,d+8.2),(221,d+7.6),
             (223,d+6.6),(222,d+2)],104)
        turn('Bead register',6,[(218,d+6.8),(218.4,d+8.3),(219.3,d+8.3),(219.7,d+6.6)],96)
        turn('Rim seat',6,[(183,d-26),(191,d-9),(204,d-5),(208,d-21),(202,d-33),(185,d-34)])
    if circuit:
        from track_brake import carrier
        carrier(turn,d)
    else:
        turn('Brake shroud',0,[(47,d-104),(180,d-104),(199,d-111),(200,-d+1),(44,-d+1)],72)
    turn('Rotor inboard face',24,[(65,d-104),(161,d-104),(164,d-101),(164,d-94),(65,d-94)])
    turn('Rotor outboard face',24,[(65,d-72),(164,d-72),(164,d-65),
        (161,d-62),(155,d-62),(154,d-62.85),(112,d-62.85),(111,d-62),(65,d-62)],56 if circuit else 88)
    brake_ducts(a,x,y,z,d,s)
    turn('Brake rotor bell',6,[(33,d-69),(104,d-69),(99,d-56),(58,d-51),(54,d-34),(33,d-32)],48)
    turn('Hub',7,[(24,d+8),(45,d+9),(53,d+4),(56,d-28),(47,d-48),(24,d-49)],48)
    turn('Hub recess',6,[(16,d+11),(29,d+13),(36,d+7),(34,d-16),(16,d-17)],36)
    turn('Centre lock',4 if circuit else 20,[(16,d+12),(19,d+17),(29,d+17),(35,d+13),(35,d+8),(16,d+8)],12)
    turn('Spindle ferrule',7,[(12,d+11),(12,d+16),(14,d+17),(16,d+16),(16,d+11)],32)
    a.rod('Wheel spindle',8,(x,y,s*(z+d-62)),(x,y,s*(z+d+12)),16,n=24)
    turn('Rotor retaining lip',7,[(98,d-58),(99,d-55),(102,d-56),(103,d-62),(98,d-62)],44 if circuit else 72)
    # A service valve seated against the inside of the barrel.
    a.rod('Tyre valve',6,(x-159,y+113,s*(z+d-21)),(x-158,y+112,s*(z+d+3)),5,4,n=10)
    a.rod('Valve cap',7,(x-158,y+112,s*(z+d+2)),(x-158,y+112,s*(z+d+7)),4.7,n=8)
    for i in range(6):
        angle = math.tau*i/6
        px,py = x+23*math.cos(angle),y+23*math.sin(angle)
        a.rod('Axle nut socket',8,(px,py,s*(z+d+14)),(px,py,s*(z+d+17.17)),2.85,n=8)
    for i in range(10):
        t = math.tau*i/10
        px,py = x+41*math.cos(t),y+41*math.sin(t)
        a.rod('Wheel drive pin',6,(px,py,s*(z+d+5)),(px,py,s*(z+d+13)),5,n=6)
        px,py = x+88*math.cos(t),y+88*math.sin(t)
        a.rod('Rotor fixing',7,(px,py,s*(z+d-65)),(px,py,s*(z+d-52)),6.7,n=8)
        a.rod('Rotor hex socket',8,(px,py,s*(z+d-54)),(px,py,s*(z+d-51.4)),3.6,n=6)
    if circuit:
        from track_brake import caliper
        caliper(a,x,y,z,d,s)
        return
    # Visible through wheel apertures in wheel inspection.
    a.loft('Brake caliper',25,[(y-104,x+72,x+135,18,s*(z+d-82)),
        (y-62,x+97,x+184,37,s*(z+d-78)),(y+76,x+89,x+182,35,s*(z+d-78)),
        (y+116,x+73,x+131,18,s*(z+d-81))],.37,12,axis=1,steps=6)
    for i in (-1,0,1):
        px,py = x+136-3*abs(i),y+43*i
        a.rod('Caliper piston housing',25,(px,py,s*(z+d-69)),(px,py,s*(z+d-38)),20,17,n=16)
        a.rod('Piston retaining ring',7,(px,py,s*(z+d-42)),(px,py,s*(z+d-37)),13,12,n=14)
        a.rod('Caliper piston cap',6,(px,py,s*(z+d-39)),(px,py,s*(z+d-36)),10,n=14)
        a.rod('Caliper cap drive',8,(px,py,s*(z+d-37)),(px,py,s*(z+d-35.6)),4,n=6)
    for k in (-1,1):
        a.rod('Caliper bridge bolt',7,(x+123,y+k*73,s*(z+d-66)),
              (x+123,y+k*73,s*(z+d-41)),6.6,n=8)
        a.rod('Caliper bridge socket',8,(x+123,y+k*73,s*(z+d-43)),
              (x+123,y+k*73,s*(z+d-40.6)),3.4,n=6)
    a.pipe('Brake crossover',7,[(x+102,y-90,s*(z+d-61)),(x+161,y-64,s*(z+d-44)),
        (x+169,y,s*(z+d-39)),(x+162,y+67,s*(z+d-45)),(x+106,y+96,s*(z+d-66))],
        3.1,n=8,steps=5)


def spokes(a,c,x,y,z,d,s):
    style = c.aero[-1]
    count = {'fork':6,'star':5,'web':8,'blade':10,'split':7}[style]
    def polar(t,r,depth):
        return np.array((x+r*math.cos(t), y+r*math.sin(t), s*(z+d-depth)))
    for i in range(count):
        angle = i*math.tau/count
        if style in ('fork','star','split'):
            reach = {'fork':126,'star':84,'split':150}[style]
            spread = {'fork':.134,'star':.239,'split':.105}[style]
            a.rod('Spoke base',6,polar(angle,42,10),polar(angle,reach,26),20,13,12,.71)
            for k in (-1,1):
                a.rod('Spoke fork',6,polar(angle,reach-7,25),
                    polar(angle+k*spread,194,21),13,9,10,.86)
        else:
            twist = .22 if style=='blade' else .057
            a.rod('Forged spoke',6,polar(angle,44,14),polar(angle+twist,194,20),
                  17,12,12,.76)
            if style=='web':
                a.rod('Wheel brace',6,polar(angle,76,16),polar(angle-.27,185,26),10,7,10)
        if c.id in ('ferrari','audi','williams'):
            a.rod('Spoke highlight',7,polar(angle,56,-1),polar(angle+.035,106,12),3,2,n=8)


def suspension(a,c,x,y,z,d,s,back):
    inboard = z-d
    # An upright and two pairs of individual wishbones, plus the track rod.
    a.loft('Upright',0,[(167,x-31,x+42,17,s*(inboard+5)),
           (271,x-79,x+72,42,s*(inboard+23)),(424,x-76,x+71,40,s*(inboard+24)),
           (509,x-34,x+29,14,s*(inboard+6))],.46,12,axis=1,steps=5)
    anti = {'aston_martin':87,'mclaren':74,'ferrari':29,'audi':48}.get(c.id,54)
    for k in (-1,1):
        for high in (True,False):
            # High rear pickup on the AMR, with different inboard dimensions.
            if back:
                mount = (476 if high else 298) - 27*k
                if c.id=='aston_martin' and high:
                    mount = 518+36*k
                base = x+k*(228 if high else 291)
                if high:
                    a.rod('Gearbox pickup',0,(base-58,314,77*s),(base,mount,78*s),30,22,12,.72)
                    a.rod('Pickup pin',7,(base,mount,72*s),(base,mount,102*s),7,n=8)
            else:
                # Forward upper pickups sit below the sloping nose crown.
                # Rear leg is lower, but still within the rising keel.
                mount = (c.nose[2]-90-(anti if k>0 else 0)) if high else (327 if k<0 else 369)
                base = x+k*(159 if high and k<0 else 229 if high else 298)
            end = (x+k*33,462 if high else 245,s*(inboard+6))
            a.rod('Upper wishbone' if high else 'Lower wishbone',0,
                   (base,mount,79*s),end,31,18,12,.30)
            a.rod('Suspension clevis',6,(end[0],end[1]-9,end[2]),
                  (end[0],end[1]+9,end[2]),13,n=10)
    pull = not back and c.id in ('alpine','cadillac')
    a.rod('Track rod',0,(x-226,329,75*s),(x-39,331,(inboard+21)*s),18,13,12,.41)
    a.rod('Pull rod' if pull else 'Push rod',6,
          (x+(-231 if back else 213), (372 if pull else 481),94*s),
          (x,480 if pull else 195,(inboard+11)*s),14,10)
    a.rod('Driveshaft' if back else 'Steering link',6,
        (x,y,95*s),(x,y,(inboard+63)*s),24 if back else 11)
    a.loft('Brake scoop',0,[(x-189,277,438,27,(inboard-41)*s),
        (x-179,258,458,41,(inboard-43)*s),(x-85,236,475,44,(inboard-31)*s),
        (x+28,232,469,31,(inboard-8)*s)],.46,12,steps=5)
    a.box('Brake duct inlet',8,x-191,356,(inboard-42)*s,6,142,49)


def harness(a, s):
    # Keep the broad face of the webbing against the curved seat. The
    # longitudinal control rows share their centre with both bound edges.
    # A free parallel-transport tube would roll the strap into the seat.
    shoulder = [(-242,448,21),(-210,440,38),(-176,441,49),(-145,448,56),
                (-105,459,64),(-65,479,72),(-31,504,80),(-2,534,85),
                (28,568,91),(53,597,98),(83,623,104)]
    a.loft('Shoulder belt',26,[(x,y-2.1,y+2.1,21.5,z*s) for x,y,z in shoulder],
           .28,16,steps=4,around=1)
    for edge in (-1,1):
        a.loft('Belt binding',26,[(x,y+.48,y+2.6,1.24,(z+edge*19.7)*s)
                                 for x,y,z in shoulder],.63,8,steps=4,around=1)
    # Two radiused, brushed bars leave the textile visible through the
    # centre of the adjuster. A tongue slips under the forward bar.
    for edge in (-1,1):
        a.box('Adjuster cheek',6,-146,450,(56+edge*22.8)*s,32,9,4.8)
    for x,y,z in [(-160,449,53),(-132,456,59)]:
        a.rod('Harness adjuster',7,(x,y,(z-24.7)*s),(x,y,(z+24.7)*s),3.2,n=14)
    a.box('Strap tongue',6,-146,452,56*s,24,4,33)
    a.pipe('Lap belt',26,[(-237,448,16*s),(-243,444,98*s),(-201,452,157*s),
           (-169,478,206*s)],18,.22)
    # A pair of lower straps returns to the seat pan in front of the
    # release. The anchor ends disappear below the seat trim.
    a.loft('Lower belt',26,[(x,y-1.7,y+1.7,12.4,z*s) for x,y,z in [
        (-395,446,56),(-378,469,53),(-337,455,46),(-285,447,28),(-238,445,13)]],
        .30,12,steps=5,around=1)
    a.box('Lower belt tongue',6,-278,450,25*s,8,4.2,28)
    a.box('Buckle blade',7,-243,451,39*s,23,7,34)


def cockpit(a,studio_harness=True):
    a.group = 0
    a.rod('Pitot stem',6,(-1170,584,0),(-1185,803,0),4,2.5)
    for y in (759,789):
        a.rod('Pitot sensor',7,(-1222,y,0),(-1180,y,0),2,n=8)
    a.loft('Nose camera',0,[(-937,629,662,51),(-905,633,679,63),(-770,631,651,50)],.53,16)
    a.box('Camera window',8,-939,649,0,6,14,82)
    a.loft('Seat',8,[(-621,331,488,145),(-477,366,482,193),(-243,315,410,205),
         (-31,336,456,212),(91,346,652,205),(207,398,667,193)],.50,24,steps=5)
    a.loft('Head restraint',5,[(48,441,686,146),(121,436,731,177),(243,453,682,184)],.47,20)
    for s in (-1,1):
        a.loft('Bolster',5,[(-509,333,503,22,s*170),(-409,326,539,48,s*171),
               (-122,308,536,41,s*183),(78,394,624,48,s*178),(135,434,658,36,s*156)],
               .69,16,steps=4)
        if studio_harness:
            harness(a,s)
        a.rod('Seat rail',6,(-422,478,151*s),(-109,472,144*s),5.5,n=10)
        a.pipe('Bolster piping',6,[(-430,518,170*s),(-253,534,172*s),
                (-102,535,177*s),(68,626,176*s),(119,642,159*s)],3,n=8,steps=4)
    if studio_harness:
        a.rod('Harness release',6,(-243,403,0),(-243,467,0),31,n=24)
        a.rod('Buckle',6,(-243,466,0),(-243,470,0),19,n=16)
        for i in range(6):
            t = math.tau*i/6
            x,z = -243+24*math.cos(t),24*math.sin(t)
            a.rod('Harness fixing',7,(x,464,z),(x,469,z),2.8,n=8)
        a.box('Release tab',12,-241,472,0,8,4,18)
    a.rod('Steering column',6,(-562,467,0),(-419,589,0),23)
    a.box('Steering wheel',0,-415,580,0,48,131,216)
    a.box('Instrument surround',6,-389,598,0,12,68,121)
    a.box('Dash panel',27,-381,598,0,7,55,107)
    for i in range(14):
        a.box('RPM indicator',[4,20,12][i//5],-381,644,-58.5+i*9,5,5,7)
    for s in (-1,1):
        a.pipe('Grip',5,[(-411,639,83*s),(-392,647,111*s),(-384,624,122*s),
                (-398,536,117*s),(-411,523,92*s)],15,steps=4)
        a.box('Shift paddle',6,-457,579,91*s,12,91,43)
        for j in range(3):
            a.rod('Thumb control',[4,12,20][j],(-397,618-j*23,80*s),(-377,618-j*23,80*s),9,n=12)
        for z in (28,63):
            a.rod('Rotary switch',7,(-400,545,z*s),(-381,545,z*s),14,n=12)
            a.rod('Switch cap',6,(-383,545,z*s),(-375,545,z*s),11,n=10)
            a.box('Switch pointer',4,-374,551,z*s,3,9,3)
    a.group = 6
    a.rod('Halo post',11,(-635,610,0),(-463,823,0),20,14,24)
    a.pipe('Halo',11,[(203,677,-237),(65,730,-254),(-127,784,-268),(-321,825,-229),
        (-433,831,-168),(-470,831,-83),(-476,831,0),(-470,831,83),(-433,831,168),
        (-321,825,229),(-127,784,268),(65,730,254),(203,677,237)],31,n=16,steps=6,around=2)
    for s in (-1,1):
        a.loft('Halo foot',11,[(64,642,731,35,245*s),(127,620,739,44,243*s),
              (223,598,706,56,228*s),(305,594,649,43,214*s)],.65,16,steps=5)
        a.rod('Halo retention collar',6,(132,705,243*s),(132,729,243*s),14,12,n=16)
        a.rod('Halo retention pin',7,(132,726,243*s),(132,731,243*s),6,n=8)


def tail(a):
    a.group = 0
    a.rod('Exhaust heat shield',6,(1890,375,0),(2111,387,0),71,67,n=48)
    # Start inside the exhaust, turn around the rolled lip and return on
    # the outside. A single closed shell leaves the mouth genuinely recessed.
    profile = [(2114,389,46),(2138,391,48),(2160,393,50),(2172,394,51),
               (2175,394,52),(2175,394,54),(2173,394,55),(2167,393,55),
               (2155,392,56),(2110,388,63),(2084,386,64)]
    a.skin('Exhaust outlet',28,[section(x,y-r,y+r,r,power=1,n=24) for x,y,r in profile],
           steps=4,around=2,lining=((2,8),))
    for s in (-1,1):
        a.rod('Exhaust stay',6,(2044,282,58*s),(2121,357,42*s),6,4,n=10)
    a.box('Crash box',0,2102,237,0,240,176,121)
    a.box('Rain light housing',6,2223,236,0,17,136,91)
    for i in range(5):
        for j in range(3):
            a.box('Rain light',12,2235,189+23*i,(j-1)*25,10,16,19)
