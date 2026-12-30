"""Monocoque crowns, nose waists, keels and front-axle returns.

The oblique and Bahrain studies constrain the silhouette. Hidden section
radii and the return below the front links are design estimates. A single
clamped longitudinal spline keeps the front and back of the tub watertight.
"""
import numpy as np
from geometry import section
from track_bridge import return_surface

# At the first two bands: vertical belt-line offset, top and bottom powers,
# lower return and upper chamfer. The belt moves up for an inverted trapezoid.
# The second set applies at the front bulkhead (tapered into the footwell).
PROFILES={
    'mercedes':   ((.061,.631,.827,.074,.024),(.081,.488,.678,.092,.015)),
    'ferrari':    ((.106,.501,.912,.128,.011),(.124,.441,.726,.131,.004)),
    'mclaren':    ((.036,.802,.697,.076,.041),(.039,.532,.788,.112,.011)),
    'redbull':    ((.148,.438,.721,.157,.009),(.105,.455,.888,.086,.022)),
    'aston_martin':((.064,.483,.711,.076,.005),(.116,.621,.791,.141,.063)),
    'alpine':     ((.018,.728,.803,.038,.041),(.041,.619,.673,.046,.024)),
    'williams':   ((.024,.492,.616,.021,.012),(.121,.467,.754,.113,.026)),
    'rb':         ((.132,.581,.703,.129,.024),(.139,.412,.754,.166,.032)),
    'haas':       ((.092,.586,.914,.176,.041),(.079,.541,.851,.088,.042)),
    'audi':       ((.088,.414,.792,.127,.026),(.129,.413,.754,.146,.039)),
    'cadillac':   ((.092,.441,.709,.089,.029),(.079,.494,.762,.087,.013)),
}

# Four half-width corrections, longitudinal movement of the snout,
# bridge and chassis keel changes. All values are millimetres.
TRIM={
    'mercedes': (-2.,-1.5,2.,0.,-4.,-3.,-4.),
    'ferrari': (9.,11.,3.,-8.,0.,1.,17.),
    'mclaren': (11.,7.,7.,11.,-34.,-20.,0.),
    'redbull': (2.,9.,-7.,-10.,0.,-16.,-2.),
    'aston_martin': (-3.,-3.,5.,-12.,-29.,-20.,-21.),
    'alpine': (-9.,-12.,-13.,-8.,-32.,21.,26.),
    'williams': (0.7,-3.7,-13.3,-11.,3.,-12.,-14.),
    'rb': (9,18.1,0.4,-9.,33.,-12.,9.),
    'haas': (-13.3,-7.5,-5.9,-11.,-50.,-17.,-18.),
    'audi': (-15,-12.5,-5.4,-8.,-13.,-14.,-9.),
    'cadillac': (-16,-21,-21,-8.,-13.,-21.,-20.),
}


# Local changes to the crown at shoulder and bridge stations, measured
# against the independent Bahrain side study. No change to the keel.
CROWN={
    'mercedes':    (-6., -2., 2., -2.),
    'ferrari':     (-3.,  1., 3., -2.),
    'mclaren':     (-1.,  7.,-6., -1.),
    'redbull':     (-5.,  1., 1., -1.),
    'aston_martin':(-3.,  1., 3.,  0.),
    'alpine':      (-14.,-9., 3.,-12.),
    'williams':    (-1.,  3., 0., -2.),
    'rb':          (-7.,  0., 1., -2.),
    'haas':        (-1.,  0., 0., -2.),
    'audi':        (-4.,  4., 4.,  0.),
    'cadillac':    (-5., -1., 4., -1.),
}


# Shoulder and lower return of the five blunt forebodies. The side
# photographs give the changing pitch and the forward break. The second
# view resolves the corner radius and how much width remains at the bridge.
# X since tip, keel drop, crest gain, side bevel in mm. The bevel pulls
# material out into the chines without inflating the whole cross section.
CHEEKS={
    'rb':((0,4,0,1),(12,8,1,5),(39,14,4.1,9),(94,17,10.5,11),
          (241,20,11.4,10),(488,18,2.8,8),(784,14,1.3,5),(1030,4,4,2)),
    'williams':((0,1,0,0),(9,2,-1.9,4),(36,9,-1.5,8),(95,14,1.4,9),
                (271,17,4.5,9),(521,11,-4.5,7),(758,10,3.5,7),(981,4,3,3)),
    'haas':((0,1,0,1),(13,6,-3.8,6),(50,19,-11.9,9),(116,27,-21,12),
            (246,19,-2.2,12),(514,15,-3.4,9),(802,8,2.4,8),(1047,3,3,2)),
    'audi':((0,1,0,0),(16,5,-3.4,4),(35,11,-7.4,9),(108,20,-19.5,11),
            (260,13,7.9,8),(495,14,6.6,8),(776,9,-2,6),(1032,2,0,3)),
    'cadillac':((0,1,0,0),(15,4,-3.5,4),(42,12,-8.9,7),(121,20,-16,11),
                (237,19,-2.5,11),(466,15,4.7,8),(742,11,5.8,5),(1063,5,2,3))
}


# Additional roll in mm derived from the two photographic views.
# Crown lift, lower chine, step and shoulder offset. Preserve the tip,
# both axle stations and the position of each pitot mounting hole.
ROLL_FINISH={
    'mercedes':(1.,.6,-2.,-2.25),          'ferrari':(2.,.6,-2.,2.25),
    'mclaren':(2.5,1.6,-9.,2.25),          'redbull':(1.,1.7,-2.,-2.25),
    'aston_martin':(-.8,1.,-2.,-2.25),     'alpine':(1.5,1.15,-2.,-2.25),
    'williams':(2.4,2.4,-2.,-2.25),        'rb':(3.8,3.3,-4.,-2.25),
    'haas':(2.5,2.2,-4.,-2.25),            'audi':(-1.,2.6,-2.,-5.),
    'cadillac':(-1.,2.6,-2.,-5.),
}


def crown_tension(rows,params):
    # Controlled shoulder roll between the level crown and the two
    # flanks, with an independent kick just ahead of each support.
    p=rows.copy()
    crown,chine,step,outer=params
    for ring in p:
        x,y,z=ring.T
        distance=float(x[0]-p[0,0,0])
        if distance>=1000:break
        zone=np.interp(distance,[0,40,130,430,775,1000],[0,.54,1.,.82,.31,0])
        v=(y-y.min())/np.ptp(y)
        h=np.abs(z)/np.max(abs(z))
        # Smooth roll-off at the cheek keeps the tip centre and keel
        # tangent. Respect the original top of the spine on all teams.
        upper=np.interp(v,[0.,.48,.64,.79,.905,1.],[0.,0.,.19,.76,1.,0.])
        rail=np.interp(v,[0.,.08,.19,.31,.49,.62,.73,.85,1.],
                       [0.,.65,1.,.49,-.31,-.43,-.1,.25,0.])
        z+=np.sign(z)*zone*(chine*rail+upper*crown*.38+outer*h)
        y+=zone*crown*upper
        # Change the slope across the short front flats without
        # rounding the tip or moving the rear half of the tub.
        saddle=np.interp(distance,[0.,20.,93.,180.,345.,612.,840.],
                         [0.,.075,.61,1.,-.27,.093,0.])
        y+=saddle*step*v
    return p


def shoulders(car,rows):
    if car.id not in CHEEKS:
        return rows
    profile=np.array(CHEEKS[car.id]+((1210.,0.,0.,0.),),float)
    # Preserve the planar end of the small nose duct. The extra heel
    # station ends the flat underface before it climbs up to the bulkhead.
    first=rows[0,0,0]
    u={'rb':.245,'williams':.327,'haas':.289,'audi':.38,'cadillac':.293}[car.id]
    heel=rows[3]*(1.-u)+rows[4]*u
    rows=np.insert(rows,4,heel,axis=0)
    for row in rows:
        d=row[0,0]-first
        if d>=1210.:break
        down,up,bevel=[np.interp(d,profile[:,0],v) for v in profile[:,1:].T]
        x,y,z=row.T
        t=(y-y.min())/np.ptp(y)
        # Sharper lower chine at about 24 percent height. Keep the
        # roof pole and the bottom centre on their separate datum lines.
        rail=np.interp(t,[0.,.06,.23,.42,.64,.79,.91,1.],
                       [0.,.41,1.,.3,.09,.57,.37,0.])
        z+=np.sign(z)*bevel*rail
        y+=t*up-(1.-t)*down
    return rows


def frames(car,stations,delta=None,*,prior_nose=False,prior_root=False,prior_keel=False):
    x0=stations[0][0]
    ax=car.front
    delta=TRIM[car.id] if delta is None else delta
    *adjust,snout,front,rear=delta
    start,axle=np.array(PROFILES[car.id])
    # Identical angular ordering on every frame allows the wing links,
    # pitot boss and the suspension sockets to pick up the actual mould.
    t=np.arange(32)*np.pi/16.
    s,q=np.sin(t),np.cos(t)
    s[::16]=0.
    q[8::16]=0.
    upper=s>=0.
    rows=[]
    for x,low,high,half in stations:
        high+=np.interp(x,[x0+31.,x0+95.,ax-818.,ax-547.,ax,-1100.,-865.],
                       [0.,*CROWN[car.id][:3],0.,CROWN[car.id][3],0.])
        if x>=-955:
            rows.append(section(x,low,high,half,power=.53,n=32))
            continue
        mix=np.clip((x-x0-65.)/(ax-x0-65.),0.,1.)
        fade=np.clip((-955.-x)/(-955.-ax),0.,1.)
        a,top,keel,trim,edge=start+(axle-start)*mix
        top=.53+(top-.53)*fade
        keel=.53+(keel-.53)*fade
        a*=fade
        v=np.sign(s)*abs(s)**np.where(upper,top,keel)
        lateral=np.sign(q)*abs(q)**np.where(upper,.53+.64*(top-.53),.53+.65*(keel-.53))
        # Lower roll-in steepens near the floor; the crown has a softer
        # radius transition on the cars with a coloured longitudinal rail.
        lateral*=1.-fade*np.where(upper,edge,trim)*v*v
        y=low+(high-low)*(.5+.5*v+a*(1.-abs(v)))
        dy=np.interp(x,[x0+65.,ax-788.,ax-415.,ax,-955.],[*adjust,0.])
        w=half+dy*min(1.,.373+.0096*(x-x0))
        # Vary the lower surface while keeping the spine and pitot datum.
        taper=np.clip((x0+445.-x)/359.,0.,1.)
        toe=taper*snout
        # The leading edge of the front wing has a different datum from
        # the limit on the forward body. Do not use its span to size the tip.
        tip_shift={'alpine':-6.,'rb':-9.,'haas':-2.,'mclaren':-4.,
                   'aston_martin':2.}.get(car.id,0.)
        floor=front*max(0.,1.-abs(x-x0-382.)/590.)+rear*max(0.,1.-abs(x-x0-950.)/514.)
        y+=floor*(high-y)/(high-low)
        rows.append(np.column_stack((np.full(32,x+toe),y+taper*tip_shift,lateral*w)))
    mould=crown_tension(shoulders(car,np.asarray(rows)),ROLL_FINISH[car.id])
    body=return_surface(car,mould)
    if prior_nose:
        return body
    from track_nose_volume import fair
    from track_root import shoulder, crown_return, deepen
    fitted=fair(car,body)
    if prior_root:
        return fitted
    upper=crown_return(car,shoulder(car,fitted))
    if prior_keel:return upper
    from forebody_mould import skin
    return skin(car,deepen(car,upper))

# Cover width, depth over the skin and distance ahead of the post. The
# body and mounting flange follow a local measurement of the mould. The
# internal sensor arrangement is illustrative, not team instrumentation.
PODS={
    'mercedes':(59.,31.,63.),'ferrari':(49.,29.,67.),
    'mclaren':(56.,27.,55.),'redbull':(47.,26.,64.),
    'aston_martin':(54.,29.,62.),'alpine':(51.,23.,51.),
    'williams':(55.,26.,56.),'rb':(51.,28.,63.),
    'haas':(50.,27.,52.),'audi':(48.,24.,69.),'cadillac':(55.,29.,62.)
}


def instrument_pod(a,c,shell,foot):
    from geometry import sample
    net=sample(shell)[0]
    top=net[:,net.shape[1]//4]
    wide,h,reach=PODS[c.id]
    at=foot-reach
    def crown(x):
        return np.interp(x,top[:,0],top[:,1])
    # The front lip follows the same mounting pad on both sides. The
    # returned skirt straddles the crown, even on the low A526 tub.
    rows=[]
    for dx,lift,w in ((0.,.83,.863),(1.8,.94,.912),(7.,1.,.96),
                       (18.,1.,1.),(.59*reach,.94,.954),
                       (reach,.82,.774),(reach+31.,.34,.468),(reach+51.,.13,.276)):
        x=at+dx
        y=crown(x)
        rows.append((x,y-13.,y+lift*h,w*wide))
    a.loft('Nose camera',0,rows,.557,16,steps=3,around=2)
    # Shallow radiused bezel instead of a square solid with sharp corners.
    yc=crown(at)+h*.431
    a.loft('Camera window',8,[(at+x,yc-k*h,yc+k*h,b*wide)
           for x,k,b in ((-3.3,.167,.62),(-3.,.208,.708),(-1.,.216,.737),
                         (1.,.221,.749),(3.,.221,.750))],.465,16,steps=3,around=2)


# Length, height, corner exponent, vertical offset from the first
# silhouette section, estimated blind depth. The grille blades are
# separate solids. The photos do not establish internal duct routing.
TIP_PORTS={
    'mercedes':(32.,11.,.646,4.,29.),
    'mclaren':(41.,15.,.839,1.,31.),
    'aston_martin':(28.,11.5,.568,3.,23.),
    'rb':(46.,14.6,.94,1.5,27.),
    'audi':(42.,14.5,.62,3.75,30.)
}


def tip_profile(car,poles):
    """Return the throat first, then turn around the lip into the tub."""
    if car.id not in TIP_PORTS:return poles
    w,h,exponent,offset,depth=TIP_PORTS[car.id]
    x=poles[0,0,0]
    yy=poles[0,:,1]
    mid=.5*(yy.min()+yy.max())+offset
    # Follow the original angular sense on both sides of the radius.
    # All stations are periodic. The back face closes the recess,
    # leaving air between the inlet and the first axial section.
    def seat(dx,dw,dh,dy=0.):
        return section(x+dx,mid-.5*h-dh+dy,mid+.5*h+dh+dy,
                       .5*w+dw,power=exponent,n=poles.shape[1])
    extra=[seat(depth,-1.,-.5,-1.),seat(.73*depth,-.75,-.5,-.7),
           seat(10.,-.36,-.27),seat(3.,0.,0.),seat(.45,.41,.36),
           seat(0.,2.6,2.),seat(0.,8.,4.,-.8)]
    return np.concatenate((np.array(extra),poles),axis=0)


def tip_hardware(a,car):
    # Earlier operations sampled the uninterrupted outer contour to
    # locate the wing pylons. They do not use points inside the recess.
    if car.id not in TIP_PORTS:return
    body=next(p for p in a.pieces if p.name=='Survival cell and nose')
    poles,steps,around=body.data
    body.data=tip_profile(car,poles),steps,around
    body.lining=((3,8),(4,0))
    if car.id!='audi':return
    a.group=body.group
    x=poles[0,0,0]
    yy=poles[0,:,1]
    y=.5*(yy.min()+yy.max())+TIP_PORTS[car.id][3]
    for z in (-10.65,-3.55,3.55,10.65):
        a.loft('Nose grille blade',6,[(y-8.4,x+2.9,x+9.1,.81,z),
               (y-6.2,x+1.7,x+10.9,.98,z),(y+4.9,x+2.1,x+11.2,.94,z),
               (y+8.4,x+3.6,x+9.6,.74,z)],.47,12,axis=1,steps=3,around=1)
