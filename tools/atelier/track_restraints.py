"""Six-point webbing and recessed quarter-turn release for the track cockpit.

The two shoulder films are lofted flat against the seat, with separate
stitched bindings. Axis units are millimetres. The release sits below the
removable wheel, ahead of the two adjustment buckles.
"""
from math import cos, sin, tau


def liner(a):
    # The removable bucket sits over a padded former. Its two turned
    # returns rise towards the cockpit opening, well outside the lap belt.
    # Each cross section follows the seat in X. The inner contour remains
    # low along the spine and rises on the sides under the arms.
    stations=[
        (-452,477,101,12),(-410,466,116,19),(-370,453,125,41),
        (-340,447,131,51),(-308,444,134,53),(-271,439,138,59),
        (-241,438,137,60),(-222,436,136,62),(-204,437,134,65),
        (-155,444,130,65),(-103,457,126,57),(-65,478,125,43),
        (-31,505,126,38),(4,543,132,31),(32,571,138,31),(67,608,142,24)
    ]
    contour=[(1.09,-18), (1.09, .71), (1.04, .996),(.975,1.),(.921,.69),
             (.85,.35),(.78,.153),(.69,.027),(.54,.01),(.32,.019),(0.,.0)]
    contour+= [(-z,t) for z,t in contour[-2::-1]]
    contour+= [(-1.,-31),(-.71,-33),(-.42,-34),(0.,-34),(.42,-34),(.71,-33),(1.,-31)]
    a.skin('Formed bucket',0,[[(x,y+(r*h if r>=0 else r),w*z) for z,r in contour]
                              for x,y,w,h in stations],steps=3,around=1)
    for s in (-1,1):
        a.pipe('Bucket return',6,[(x,y+h-2.,w*.99*s)
               for x,y,w,h in stations],3.2,n=8,steps=2)


def restraints(a):
    a.group=0
    liner(a)
    # The spigot passes through the seat cushion. A grooved collar, inner
    # detent and cast tab project through a narrow gap between the tongues.
    x=-348
    a.rod('Harness release',0,(x,405,0),(x,467,0),33,34,n=28)
    a.rod('Buckle',6,(x,466,0),(x,471,0),30,29,n=28)
    a.rod('Buckle recess',8,(x,470,0),(x,471.7,0),23,n=24)
    a.rod('Release button',0,(x,471,0),(x,474,0),17.1,16.2,n=24)
    a.rod('Detent',6,(x,473,0),(x,474.6,0),6.6,n=8)
    a.rod('Button bezel',6,(x,471,0),(x,472.2,0),20.1,19.9,n=28)
    a.rod('Release pin',7,(x,474,0),(x,474.8,0),3.9,3.4,n=10)
    a.rod('Pin drive',8,(x,474,0),(x,475.1,0),1.81,1.73,n=6)
    for i in range(6):
        u,v=x+26*cos(tau*i/6),26*sin(tau*i/6)
        a.rod('Harness fixing',7,(u,469,v),(u,471.3,v),1.9,n=8)
    a.box('Release tab',0,x-15,474,0,13,3.4,18)
    for s in (-1,1):
        shoulder=[(-348,460,24),(-309,455,35),(-256,449,42),(-212,447,47),
                  (-171,452,51),(-145,458,56),(-105,468,61),(-79,478,65),
                  (-57,489,67),(-29,515,71),(-4,544,73),(24,573,72),(53,597,70),(83,623,73)]
        a.loft('Shoulder belt',26,[(x0,y-2.1,y+2.1,20,z*s) for x0,y,z in shoulder],
               .27,16,steps=4,around=1)
        for edge in (-1,1):
            a.loft('Belt binding',26,[(x0,y+.51,y+2.56,1.19,(z+18.4*edge)*s)
                   for x0,y,z in shoulder],.53,8,steps=4,around=1)
            a.loft('Adjuster cheek',6,[(x0,y-5.5,y+5.5,2.33,(z+21.5*edge)*s)
                for x0,y,z in [(-90,475,63),(-85,478,64),(-63,489,66),(-59,489,67)]],
                .46,8,steps=3,around=1)
        for dx,dy,z in [(-87,478,64),(-65,491,66)]:
            a.rod('Harness adjuster',6,(dx,dy,(z-23.6)*s),(dx,dy,(z+23.6)*s),3.5,n=14)
        a.rod('Adjuster roller',7,(-85,479,43*s),(-85,479,85*s),2.8,n=14)
        a.loft('Strap tongue',0,[(-82,474,480,18,64*s),(-71,479,487,18,65*s),
                                    (-61,485,490,17,66*s)],.34,10,steps=3,around=1)
        # Doubled-back webbing folds over the inner bar. A dark stitched
        # label carries the pale registration threads, without guessing a
        # harness supplier from a blurred tag.
        a.loft('Webbing return',26,[(dx,y-1.6,y+1.6,17,z*s) for dx,y,z in [
            (-76,481,66),(-69,493,66),(-53,503,67),(-27,526,70),(-8,544,73),
            (2,550,73)]],.38,12,steps=4,around=1)
        a.loft('Harness label',5,[(-62,495,500,12,67*s),(-55,499,505,13,67*s),
                                  (-27,524,529,13,70*s),(-16,530,536,12,71*s)],
               .35,10,steps=3,around=1)
        for n,dz in enumerate((-3.3,0.,3.3)):
            end=-31+(-4,2,0)[n]
            a.rod('Woven tag thread',7,(-56,504.6,(67+dz)*s),(end,505.6+.845*(end+55),
                  (70+dz)*s),1.17,n=7)
        a.loft('Lap belt',26,[(z*s,h-2,h+2,21,x0) for x0,h,z in [
            (-351,461,23),(-351,462,60),(-347,471,105),(-344,497,120),
            (-341,508,139),(-330,514,159),(-309,486,181),(-302,491,194)]],.28,14,axis=2,steps=5,around=1)
        a.loft('Lower belt',26,[(dx,h-1.7,h+1.7,12.1,z*s) for dx,h,z in [
            (-463,446,60),(-436,480,54),(-413,479,42),(-385,465,25),(-351,455,11)]],
            .30,12,steps=5,around=1)
        a.box('Lower belt tongue',6,-382,465,25*s,8,4.2,28)
        a.box('Buckle blade',0,-350,459,37*s,21,7,33)
