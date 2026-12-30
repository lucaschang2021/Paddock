"""Race-day double wishbones and inboard brake scoops. Millimetres, Y up.

The upper edges and strut inclinations follow the registered oblique views
and the suspension pairs in the W17 head-on study. Enclosed bearings, rear
links, section depths and the concealed brake exits are visual estimates.
These fixed pieces belong to the chassis. Moving wheel groups and all
axle, tyre, rim and rotor dimensions remain defined by running_gear.
"""
import numpy as np

from geometry import basis, signed_power, unit

# Overlapping links in a single frame cannot locate a hidden pivot in
# depth. The first value is a plausible longitudinal station on the tub.
# The rest describe upper foreleg and rear leg heights, upright, rocker,
# outboard strut and local elbow bow. Positive X points towards the rear.
FRONT = {
    'mercedes':     ( 89,556,488,500,625,363.5,1),
    'ferrari':      (-98,566,470,525,535,397, -3),
    'mclaren':      ( 43,618,430,548,540,390, -5),
    'redbull':      ( 44,586,492,538,618,339, -2),
    'aston_martin': (-78,597,418,541,613,422, -1),
    'alpine':       (218,591,399,544,328,502, -4),
    'williams':     (132,594,413,531,313,480,-11),
    'rb':           ( 50,592,500,536,627,340, -3),
    'haas':         (-26,582,427,517,627,380,-10),
    'audi':         (-45,586,435,534,601,336, -2),
    'cadillac':     (-50,574,463,512,318,484,  1),
}

# Front foreleg chord, thickness, incidence (deg), scoop width, height,
# centre height, opening shear and section exponent. The less exposed
# rear wishbones retain their original pickups.
SECTION = {
    'mercedes':     (68,19, 4.0,44,87,427,  5,.65),
    'ferrari':      (65,21, 3.8,51,81,431,  7,.64),
    'mclaren':      (71,21, 5.2,45,85,430,  8,.54),
    'redbull':      (63,20, 2.7,58,79,429,  5,.62),
    'aston_martin': (69,22, 2.1,52,85,437,  7,.89),
    'alpine':       (75,21, 2.9,72,70,404, -6,.57),
    'williams':     (73,22, 4.1,44,79,414, -3,.60),
    'rb':           (62,18, 4.5,50,85,423,  6,.58),
    'haas':         (70,22, 5.1,49,82,419,  4,.73),
    'audi':         (58,17, 2.2,64,86,421, 11,.84),
    'cadillac':     (74,23, 3.5,46,76,416,  2,.66),
}

# Rounded stagnation edge and a finite trailing land. The section is
# expressed in chord and thickness, not a flattened circular sweep.
FOIL = np.array([
    (-.390, .00),(-.382,.277),(-.305,.467),(-.168,.548),
    ( .041,.481),( .276,.309),( .509,.130),( .606,.066),
    ( .609,-.045),(.518,-.114),(.238,-.295),(-.015,-.451),
    (-.213,-.496),(-.367,-.338)])
_phi = np.arange(len(FOIL))*(2.*np.pi/len(FOIL))
SOCKET = np.stack((-.48*np.cos(_phi),.52*np.sin(_phi)),axis=1)


def _blade(a,name,start,end,chord,thickness,incidence,bow=0.,taper=.76):
    first,last = np.asarray(start,float),np.asarray(end,float)
    span = unit(last-first)
    forward = unit(np.array([1.,0.,0.])-span*span[0])
    up = np.cross(span,forward)
    if up[1]<0:
        up = -up
    rows = []
    for t,width,depth,twist,bend in ((0.,1.10,1.20,1.07,0.),
        (.12,1.,1.03,1.,.03),(.54,.924,.97,.97,.18),
        (.925,taper,.83,.67,1.),(1.,taper*.92,.95,.43,0.)):
        angle = np.radians(incidence*twist)
        u = np.cos(angle)*forward + np.sin(angle)*up
        v = np.cos(angle)*up - np.sin(angle)*forward
        anchor = first+(last-first)*t + np.array([0.,bow*bend,0.])
        shape = .25*FOIL+.75*SOCKET if t in (0.,1.) else FOIL
        rows.append(anchor + shape[:,0:1]*chord*width*u + shape[:,1:2]*thickness*depth*v)
    a.skin(name,0,rows,steps=3,around=2)


def _pivot(a,end):
    """Shield the small spherical joint between two dark retaining faces."""
    px,py,pz = end
    sign = np.sign(pz)
    z = pz - sign*13.
    def pin(name,mat,bottom,top,r,sides):
        a.rod(name,mat,(px,py+bottom,z),(px,py+top,z),r,n=sides)
    pin('Suspension clevis',6,-10.,10.,12.,12)
    pin('Pivot dust seal',8,8.8,12.3,11.,12)
    pin('Pivot retainer',7,11.9,13.7,6.,12)
    pin('Pivot socket',8,13.4,13.95,3.1,6)


def _ferrule(a,p,q,r):
    p,q = np.array(p,float),np.array(q,float)
    u = unit(q-p)
    # A short machined sleeve immediately before the dust boot.
    a.rod('Damper link ferrule',6,q-u*49,q-u*25,r,r*.93,12)
    # The short adjustment nut has real flats and eased shoulders in both
    # representations. Restrict bright metal to these small retention faces.
    b,c = basis(u)
    phase = np.arange(6)[:,None]*(np.pi/3.)
    corners = np.cos(phase)*b + np.sin(phase)*c
    flats = np.stack([corners+.15*(np.roll(corners,k,axis=0)-corners)
                      for k in (1,0,-1)],axis=1).reshape(-1,3)
    a.skin('Rod end locknut',7,[q-u*d+r*scale*flats for d,scale in
        ((40.,1.04),(39.,1.27),(34.,1.27),(33.,1.04))],steps=4,around=1)
    a.rod('Rod end boot',8,q-u*29,q-u*10,r*1.03,r*1.15,12)
    a.rod('Rod end spindle',6,q-u*15,q+u*3,r*.83,n=10)


def _rolled_pad(piece,at,axis,span,rocker,from_below):
    """Turn the shroud onto the actual blade axis without moving the suspension."""
    from geometry import section
    grid,steps,around=piece.data
    s=np.sign(axis[2])
    forward=unit(np.array([1.,0.,0.])-axis*axis[0])
    up=s*np.cross(axis,forward)
    # Keep the buried foot. Follow the frame used by _blade so that
    # even the most swept leading leg enters through its entire end face.
    # z, local lower and upper limits, chord fraction and amount of turn.
    middle=((132.,-31.,9.,1.04,.76),(149.,-15.,16.,1.03,1.),
            (167.,-10.,11.,.91,1.)) if rocker else (
            (132.,-31.,12.,1.09,.76),(149.,-19.,20.,1.12,1.),
            (167.,-11.,12.,1.01,1.))
    net=[grid[0]]
    for z,low,high,width,turn in ((113.,-56.,-35.,.97,.18),*middle,(182.,-4.,4.,.48,1.)):
        if from_below:
            low,high=-high,-low
        plane=section(0.,low,high,span*width,0.,power=.72,n=12)
        x=(1.-turn)*np.array([1.,0.,0.])+turn*forward
        y=(1.-turn)*np.array([0.,1.,0.])+turn*up
        net.append(at(z)+plane[:,2:3]*x+plane[:,1:2]*y)
    piece.data=(np.array(net),steps,around)


def _root(a,p,q,span,rocker=False,*,align=False):
    """The retaining pad emerges progressively from the sloping tub."""
    p,q = np.array(p,float),np.array(q,float)
    s = np.sign(p[2])
    def at(z):
        return p+(q-p)*((z*s-p[2])/(q[2]-p[2]))
    from_below = rocker and q[1]>p[1]
    rows = []
    for z,low,high,f in ((91.,-79.,-58.,.85),(113.,-56.,-35.,.96),
        (132.,-31.,8.,1.06),(149.,-16.,14.,1.),(167.,-10.,11.,.91),
        (182.,-4.,4.,.48)):
        x,y,_ = at(z)
        if from_below:
            low,high = -high,-low
        rows.append((s*z,y+low,y+high,f*span,x))
    name = 'Rocker fairing' if rocker else 'Wishbone root fairing'
    a.loft(name,0,rows,.72,12,axis=2,steps=3)
    if align:
        _rolled_pad(a.pieces[-1],at,unit(q-p),span,rocker,from_below)
    return at(148.)


def _w17_pad(p,rocker):
    """Extended return over the inboard pin. All metal and blade stations fixed."""
    from geometry import section
    grid,steps,around=p.data
    s=np.sign(grid[0,0,2])
    assert (grid.shape,steps,around)==((6,12,3),3,2) and not p.lining
    # Retain the outer sleeve, continuing its centreline into the cover.
    x0,x1=grid[-1,:,0].mean(),grid[-2,:,0].mean()
    z0,z1=abs(grid[-1,0,2]),abs(grid[-2,0,2])
    slope=(x0-x1)/(z0-z1)
    # Half span, lower and upper levels, half chord, pitch (dy/dx).
    # Inboard rows lie below the crest. The outer rows turn into the
    # original transverse stations at 167 and 182 mm without moving a pin.
    if rocker:
        rows=[
            (74,543,594,23,0.126),
            (94,543,591,40,0.138),
            (106,544,591,53,0.143),
            (119,547,595,62,0.127),
            (132,554,603,55,0.083),
            (144,564,610,42,0.047),
            (154,570,610,32,0.023),
            (162,575,604,26,0)]
    else:
        rows=[
            (89,478,551,29,0.146),
            (103,479,554,45,0.151),
            (114,483,555,54,0.157),
            (127,491,555,58,0.145),
            (138,505,560,55,0.088),
            (148,519,565,50,0.046),
            (156,527,564,45,0.016),
            (163,533,561,40,0.004)]
    net=[]
    for z,base,roof,half,tilt in rows:
        x=x0+slope*(z-z0)
        power=.86-.14*np.clip((z-123.)/40.,0.,1.)
        a=section(s*z,base,roof,half,x,power=power,n=12)[:,[2,1,0]]
        a[:,1]+=tilt*(a[:,0]-x)
        net.append(a)
    # The additional knots give 14 strips in place of nine even with
    # two samples per span. Keep all 24 transverse samples at each ring.
    p.data=(np.concatenate([net,grid[-2:]]),2,around)
    # Silver film returns into bare carbon on the sixth knot span.
    p.lining=((6,18),)


def _duct(a,c,x,y,h,s,back):
    """Closed wall around an open bore. Roll the lip at both ends."""
    _,_,_,width,height,centre,shear,power = SECTION[c.id]
    if back:
        width,height,centre,shear = 47,91,y+40,5
    t = np.arange(16)*(np.pi/8.)
    top = signed_power(np.sin(t),power)
    side = signed_power(np.cos(t),power)
    inset = width*.5+18.
    # Wind from the rear of the throat up the inside, round the intake lip,
    # down the exterior, and back around the hidden exit. Cubic periodicity
    # closes both directions while leaving a true transverse section.
    rows = []
    for f,wall in ((1.,-4.7),(.86,-4.5),(.49,-4.5),(.14,-4.3),
                    (.032,-4.2),(.001,-3.4),(-.006,-1.7),(.012,-.15),
                    (.12,.35),(.51,.25),(.88,.0),(1.,0.),(1.014,-1.4),(1.014,-3.6)):
        mix = f*f*(3.-2.*f)
        axial = x-166. + 138.*f + (1.-f)*(6.*top - 4.*side)
        z = h-inset+(inset+10.)*mix
        half = width*.5 + 8.*f + wall
        yy = centre - 18.*mix + (height*.5+12.*f+wall)*top
        zz = z + half*side*(1.+.097*top) + shear*top*(1.-f)
        rows.append(np.column_stack((axial,yy,s*zz)))
    a.skin('Brake scoop',0,rows,steps=2,around=2,lining=((5,8),))
    a.pieces[-1].kind = 'periodic'
    if not back and c.id in ('alpine','redbull'):
        a.loft('Brake duct splitter',0,[
            (x-161,centre-1.,centre+1.,width*.5-1.,s*(h-inset)),
            (x-153,centre-2.,centre+1.8,width*.5,s*(h-inset+1.5)),
            (x-138,centre-3.,centre+.3,width*.5,s*(h-inset+5.)),
            (x-124,centre-5.,centre-2.,width*.5,s*(h-inset+11.))],
            .51,8,steps=3,around=1)
    # A two-piece carbon fence parts round the hose. A single full-height
    # cheek would block the feed between the roll and the brake shroud.
    top = centre+height*.5
    low = centre-height*.5
    a.loft('Brake duct fence',0,[
        (x-185,y-54,low-9,2.4,(h-19)*s),
        (x-158,y-119,low+1,4.2,(h-20)*s),
        (x-93,y-154,low-14,4.1,(h-18)*s),
        (x-29,y-163,low-26,3.7,(h-11)*s),
        (x+17,y-141,y+48,3.5,(h-9)*s),
        (x+52,y-96,y+13,2.6,(h-7)*s)],.53,12,steps=3,around=1)
    a.loft('Brake duct fence',0,[
        (x-136,top+6,top+9,2.6,(h-19)*s),
        (x-100,top+2,top+34,3.8,(h-18)*s),
        (x-55,top-5,top+45,4.1,(h-13)*s),
        (x-18,top-9,top+58,3.6,(h-11)*s),
        (x+29,y-17,y+156,3.3,(h-9)*s),
        (x+68,y-61,y+98,2.6,(h-6)*s)],.63,12,steps=3,around=1)


def suspension(a,c,x,y,z,d,s,back,*,prior_root=False):
    """Author one static corner from running_gear.corners after group=0."""
    align=c.id!='mercedes' and not prior_root
    h = z-d
    fore,upper,aft,head,rocker,strut,bow = FRONT[c.id]
    chord,gauge,pitch = SECTION[c.id][:3]
    if back:
        head,rocker,strut,bow = 462,481,195,0
        chord,gauge,pitch = 65,22,3.3
    neck = max(0.,(head-510)*.9)
    # Raised steering knuckle with separate shoulders at all four clevises.
    a.loft('Upright',0,[
        (167,x-31,x+42,17,s*(h+5)),
        (226,x-62,x+63,33,s*(h+13)),
        (289,x-79,x+72,42,s*(h+23)),
        (383,x-68,x+71,40,s*(h+24)),
        (head-16,x-62,x+58,28,s*(h+13-neck*.72)),
        (head+14,x-46,x+45,16,s*(h+6-neck))],.54,12,axis=1,steps=4)
    for k in (-1,1):
        for high in (True,False):
            if back:
                mount = (476 if high else 298) - 27*k
                if c.id=='aston_martin' and high:
                    mount = 518+36*k
                base = x+k*(228 if high else 291)
                if high:
                    # The AMR26 mounts the aft leg directly through the
                    # paired tailplane pillars above the exhaust.
                    if c.id!='aston_martin' or k<0:
                        a.rod('Gearbox pickup',0,(base-58,314,77*s),(base,mount,78*s),30,22,12,.72)
                    a.rod('Pickup pin',6,(base,mount,72*s),(base,mount,102*s),7,n=8)
                tip = 462 if high else 245
            elif high:
                mount = upper if k<0 else aft
                base = x+(fore if k<0 else 339)
                tip = head if k<0 else head-3
            else:
                mount = 358 if k<0 else 365
                base = x+k*298
                tip = 301 if k<0 else 283
            first,end = (base,mount,79*s),(x+k*33,tip,s*(h+6-(neck if high else 0.)))
            if high:
                if not back and k<0:
                    first = _root(a,first,end,.56*chord,align=align)
                    if c.id=='mercedes' and not prior_root:
                        _w17_pad(a.pieces[-1],False)
                    if not prior_root:
                        from forebody_lower import socket as runout
                        first=runout(c,a.pieces[-1],first,end)
                _blade(a,'Upper wishbone',first,end,chord if k<0 else chord*.81,
                       gauge if k<0 else gauge*.83,pitch if k<0 else -pitch*.7,bow if k<0 else 0)
            else:
                _blade(a,'Lower wishbone',first,end,68 if k<0 else 59,
                       21 if k<0 else 18,-3.3 if k<0 else 2.1)
            _pivot(a,end)
    track = (x-39,331 if back else 341,(h+21)*s)
    _blade(a,'Track rod',(x-226,357 if back else 420,75*s),track,49,16,2.4)
    # The W17 shares the same carrier, with a swept front rocker and
    # a rearward 12 mm offset of the outboard eye. Constrained jointly
    # by the head-on and Japan practice views, not a measured hardpoint.
    rearward=not back and c.id=='mercedes'
    p = (x+(-153 if back else 253 if rearward else 211),rocker,94*s)
    q = (x+(12 if rearward else 0),strut,(h+11)*s)
    pulling = rocker<strut
    if back:
        # Route the rocker behind the forward pickup on the same support.
        a.rod('Rocker mounting lug',0,(x-236,441,77*s),p,21,16,12,.76)
    else:
        p = _root(a,p,q,21.,rocker=True,align=align)
        if c.id=='mercedes' and not prior_root:
            _w17_pad(a.pieces[-1],True)
    # The carbon blade seats in the sleeve, before the actual rod end.
    p,q = np.asarray(p,float),np.asarray(q,float)
    socket=p
    if not back and not prior_root:
        from forebody_lower import socket as runout
        socket=runout(c,a.pieces[-1],p,q)
    _blade(a,'Pull rod' if pulling else 'Push rod',socket,q-unit(q-p)*42,
           35,16,1.4,taper=.56)
    _ferrule(a,p,q,10.3)
    if not back:
        # A single exposed steering tie rod terminates in a short knuckle
        # arm. There is no second full-width metallic shaft on the front.
        a.rod('Steering link',6,track,(x,y,(h+63)*s),17,15,n=12)
    else:
        a.rod('Driveshaft',0,(x,y,95*s),(x,y,(h+63)*s),22,21,n=16)
        # Compression folds are formed in the surface of one rubber boot.
        profile = ((-61,24),(-57,25),(-50,25),(-47,24),(-41,33),(-38,33),
                   (-34,23),(-29,35),(-26,35),(-22,24),(-17,36),(-14,36),
                   (-10,25),(-5,31),(8,31),(11,30))
        a.loft('Driveshaft bellows',8,[(s*(h+dz),y-r,y+r,r,x)
               for dz,r in profile],1.,14,axis=2,steps=2,around=1)
        a.rod('Boot clamp',7,(x,y,(h-56)*s),(x,y,(h-50)*s),26,n=14)
    _duct(a,c,x,y,h,s,back)
