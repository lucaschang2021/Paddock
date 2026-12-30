"""Stacked turning vanes at the front of the floor, in millimetres.

The leading and trailing edges are picked in the matched long-lens view.
Curvature in plan, overlap, the mounts and their small fasteners are estimates
from oblique views. Each return has a closed section and an independent root.
"""
from geometry import section

# Leading to trailing (x, underside, crown). Entries within a constructor
# run from lowest blade to top blade, then the optional upright.
PLATES={
    'mercedes':(
        ((-936,109,134),(-916,105,141),(-629,109,143),(-473,119,138)),
        ((-944,152,201),(-934,150,204),(-572,160,199),(-465,169,196)),
        ((-946,217,298),(-931,214,335),(-534,213,334),(-424,220,293),(-397,227,249))),
    'ferrari':(
        ((-853,116,201),(-825,115,203),(-486,125,212),(-351,153,180)),
        ((-828,223,280),(-738,220,284),(-411,222,279),(-359,234,249)),
        ((-817,305,343),(-767,302,353),(-528,301,358),(-453,310,329)),
        ((-996,108,433),(-971,103,498),(-832,114,501),(-781,124,437))),
    'mclaren':(
        ((-901,125,175),(-823,123,180),(-505,144,184),(-274,157,171)),
        ((-892,188,454),(-814,194,462),(-668,199,462),(-422,198,296),(-264,193,208)),
        ((-900,169,428),(-893,160,466),(-806,172,471),(-780,199,444))),
    'redbull':(
        ((-959,123,208),(-853,114,205),(-484,142,206),(-345,148,185),(-300,150,162)),
        ((-961,225,275),(-887,221,281),(-453,238,288),(-374,234,265)),
        ((-965,297,398),(-905,292,475),(-655,298,471),(-498,316,392),(-422,315,333))),
    'aston_martin':(
        ((-988,128,196),(-948,118,198),(-553,143,207),(-364,166,199)),
        ((-989,213,284),(-930,211,289),(-501,213,295),(-383,214,227)),
        ((-993,302,345),(-961,300,352),(-594,302,376),(-508,304,321))),
    'alpine':(
        ((-970,125,191),(-770,120,200),(-415,130,200),(-315,135,180)),
        ((-970,213,390),(-845,210,413),(-685,210,303),(-530,215,307),(-385,215,240))),
    'williams':(
        ((-975,155,433),(-935,160,450),(-780,165,464),(-605,180,388),(-495,190,320),(-370,195,219)),),
    'rb':(
        ((-851,119,344),(-672,131,351),(-522,141,334),(-386,153,269)),
        ((-964,113,382),(-944,114,394),(-882,117,396),(-823,129,386),(-797,144,351))),
    'haas':(
        ((-844,136,218),(-774,139,220),(-499,153,239),(-369,156,187)),
        ((-815,235,340),(-635,240,345),(-490,245,350),(-430,245,285)),
        ((-975,110,455),(-920,115,460),(-810,120,465))),
    'audi':(
        ((-968,111,158),(-920,110,178),(-508,128,177),(-291,134,152)),
        ((-966,192,340),(-944,184,356),(-671,183,359),(-504,186,307),(-367,188,204))),
    'cadillac':(
        ((-1000,150,358),(-920,150,370),(-570,155,370),(-355,155,260)),)
}

# x of the leg pair, half gauge of the panel, camber and index of upright
SUPPORT={
    'mercedes':(-902,-523,7,11,-1),
    'ferrari':(-791,-525,6,5,3),
    'mclaren':(-817,-483,6,9,2),
    'redbull':(-913,-520,7,14,-1),
    'aston_martin':(-928,-581,6,7,-1),
    'alpine':(-912,-489,6,13,-1),
    'williams':(-896,-529,7,9,-1),
    'rb':(-807,-553,7,11,1),
    'haas':(-801,-485,7,6,2),
    'audi':(-911,-511,6,8,-1),
    'cadillac':(-914,-478,7,6,-1)
}


def dimensions(c,i):
    _,_,gauge,bend,upright=SUPPORT[c.id]
    if i==upright:return 751,7,3
    return 725+6*i,gauge,bend


def sweep(c,x):
    # The foot curls out around the tyre, then returns inboard to the
    # floor edge. X stations stay in the photographed side projection.
    station=x-c.front
    return max(-24.,min(100.,100.-(station-780.)*.202))


def surfaces(c):
    from forebody_lower import boards as fit_plates
    return fit_plates(c,PLATES[c.id])


def profiles(c):
    # Four control sections for each analytical near-field shadow proxy.
    # Include all panels, including those that are partially overlapped.
    for i,rows in enumerate(surfaces(c)):
        z,half,bend=dimensions(c,i)
        dense=list(rows)
        while len(dense)<4:
            a,b=dense[:2]
            dense.insert(1,tuple((l+r)*.5 for l,r in zip(a,b)))
        if len(dense)>4:
            dense=[dense[0],dense[len(dense)//3],dense[(2*len(dense))//3],dense[-1]]
        yield [(x,y0,y1,half,z+sweep(c,x)+(bend*.4 if j in (1,2) else 0))
               for j,(x,y0,y1) in enumerate(dense)]


def panel(a,c,i,s,rows):
    z,half,bend=dimensions(c,i)
    net=[]
    for j,(x,low,high) in enumerate(rows):
        # Bow the centre of the sandwich and roll both edges back.
        # The end stations remain planar for the two B-rep caps.
        span=rows[-1][0]-rows[0][0]
        t=(x-rows[0][0])/span
        tip=j in (0,len(rows)-1)
        p=section(x,low,high,half*(.67 if tip else 1.),z+sweep(c,x),.238,20)
        height=(p[:,1]-low)/(high-low)
        p[:,2]+=bend*(height*(1.-height)*2.7-.27*height)+3.8*t*(1.-t)
        p[:,2]*=s
        net.append(p)
    upright=i==SUPPORT[c.id][-1]
    name='Wake return' if upright else 'Tyre wake board'
    a.skin(name,19,net,steps=5,around=2)


def rivet(a,x,y,z,s):
    a.rod('Vane collar',6,(x,y,s*(z-10)),(x,y,s*(z+7.4)),5.14,4.91,12)
    a.rod('Vane lock',7,(x,y,s*(z+7.1)),(x,y,s*(z+8.3)),3.88,3.53,10)
    a.rod('Vane recess',8,(x,y,s*(z+8.1)),(x,y,s*(z+8.61)),1.91,n=6)


def rig(a,c,s):
    x0,x1,_,_,upright=SUPPORT[c.id]
    plates=surfaces(c)
    top=len(plates)-1 if upright<0 else upright-1
    tz,_,_=dimensions(c,top)
    for x in (x0,x1):
        # A closed blade joins all levels to the deck. Allow for the
        # taper of the upper shelf and keep each stud on the dark hem.
        rows=plates[top]
        edges=next((r,b) for r,b in zip(rows,rows[1:]) if r[0]<=x<=b[0])
        r,b=edges
        u=(x-r[0])/(b[0]-r[0])
        low=r[1]*(1.-u)+b[1]*u
        high=r[2]*(1.-u)+b[2]*u
        y=low+min(16.,(high-low)*.39)
        lateral=tz+sweep(c,x)
        a.loft('Board hanger',0,[(91,x-15,x+28,7,(lateral-59)*s),
            (98,x-23,x+36,7,(lateral-26)*s),(117,x-16,x+17,6,(lateral-15)*s),
            (y+6,x-12,x+19,7,(lateral-1)*s)],.28,12,axis=1,steps=6)
        rivet(a,x,y,lateral,s)
    if upright>=0:
        rows=plates[upright]
        u=rows[-1][0]-24
        high=min(rows[-1][2]-32,306) if c.id!='rb' else 264
        # Mounting cleat set inboard of the more vertical leading return.
        for y in (163,high):
            a.rod('Upright clamp',0,(u-19,y,(750+sweep(c,u-19))*s),(x0+33,y,(721+sweep(c,x0+33))*s),9,7,12,.7)
            rivet(a,u,y,751+sweep(c,u),s)


def boards(a,c):
    a.group=7
    for s in (-1,1):
        for i,rows in enumerate(surfaces(c)):
            panel(a,c,i,s,rows)
        rig(a,c,s)
