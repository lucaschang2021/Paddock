"""Separate race-day control nets. Millimetres, +Y up, nose to -X.

The workshop assembly remains available with the original creative finishes.
These exterior shapes are authored from side elevations and oblique photographs.
Only the four tyres and mechanical running gear serve as shared scale anchors.
"""
import numpy as np
from track_setup import MIRROR_REACH, PROFILES
from track_trim import trim_mirror
from track_aperture import cap, head_pads
from track_fittings import camera as camera_housing
from track_wheels import wheel_inserts
from geometry import Assembly, sample
from running_gear import corners
from bodywork import sidepod, engine
from track_boards import boards
from track_aero import front_package, tailplane


def translate(piece,x=0,y=0,z=0):
    if piece.kind=='skin':
        piece.data[0][:]+=(x,y,z)
    elif piece.kind=='rod':
        for end in piece.data[:2]:
            end[:]+=(x,y,z)
    else:
        raise ValueError(piece.name)


def probes(a,c,shell,*,prior_root=False):
    """Set the pitot base directly on the individual crown, not on an axle template."""
    a.group=0
    xf=c.front
    vertices,_,_=sample(shell)
    upper=vertices[:,vertices.shape[1]//4]
    # Positions inferred from the first side study and trackside detail views.
    delta,crest,rake={
        'mercedes':(-66,780,-16),'redbull':(-89,764,-26),
        'mclaren':(-13,799,-34),'ferrari':(-88,808,-14),
        'haas':(-72,794,-21),'rb':(-48,751,-31),
        'cadillac':(-31,795,-40),'alpine':(-25,742,-25),
        'audi':(-128,804,-151),'williams':(-38,782,-27),
        'aston_martin':(-92,770,-23)
    }[c.id]
    x=xf+delta
    if prior_root:
        floor=np.interp(x,upper[:,0],upper[:,1])
        direction=np.array([rake,crest-floor,0.])
        origin=np.array([x,floor,0.])
        a.rod('Instrument mast collar',6,origin-direction*.06,origin+direction*.10,10,6,14)
        a.rod('Pitot stem',7,origin+direction*.02,origin+direction,2.64,1.74,12,.62)
        for level in ((.76,.94) if c.id in ('haas','ferrari','rb','mercedes') else (.94,)):
            head=origin+direction*level
            a.rod('Pitot sensor',7,head-(43,0,0),head+(6,0,0),2.3,1.9,10)
            a.rod('Pitot aerial tip',0,head-(49,0,0),head-(39,0,0),2.67,2.4,10)
    else:
        from track_root import instrument
        instrument(a,c,upper)
    for dx in (164,483):
        # The first AMR26 aerial sits aft of the pressure head. Retaining
        # the old foredeck datum here would bury the aerial in the boot.
        station=x+dx
        if not prior_root and c.id=='aston_martin':
            station=xf+(293. if dx==164 else 430.)
        height=np.interp(station,upper[:,0],upper[:,1])
        a.rod('Aerial socket',6,(station,height-7,0),(station,height+3.1,0),6,4.5,n=12)
        rise=74 if dx==164 else 111
        a.rod('Telemetry whisker',0,(station,height+.5,0),(station+19,height+rise,0),1.78,1,n=8)


def nose_rows(c,p):
    xf=c.front
    tip,width=c.nose[:2]
    length,tip_y,lower,upper,h,tub=p.nose
    if c.id=='mercedes':
        tip*=1.055
    if c.id=='redbull':
        # The yellow nose stays nearly full width down to the first
        # plane. Its dark shoulders fall away below this sightline.
        tip*=1.341
    if c.id=='rb':
        tip*=1.125
    end=xf-length
    rise={'mercedes':48,'mclaren':85,'audi':60,'rb':70,'alpine':47,
          'redbull':62,'ferrari':60,'williams':59}.get(c.id,67)
    if c.id=='redbull':
        lead=[(end,tip_y-14,tip_y+13,tip*.353),(end+4,tip_y-26,tip_y+29,tip*.466),
              (end+17,tip_y-31,tip_y+37,tip*.512),(end+92,tip_y-22,tip_y+rise,tip*.528)]
    elif c.id=='rb':
        lead=[(end,tip_y-14,tip_y+16,tip*.344),(end+6,tip_y-26,tip_y+33,tip*.477),
              (end+33,tip_y-31,tip_y+rise*.65,tip*.529),(end+92,tip_y-18,tip_y+rise,tip*.553)]
    elif c.id=='mercedes':
        lead=[(end+1,tip_y-13,tip_y+17,tip*.195),(end+4,tip_y-23,tip_y+27,tip*.313),
              (end+11,tip_y-31,tip_y+33,tip*.426),(end+39,tip_y-32,tip_y+36,tip*.484),
              (end+98,tip_y-17,tip_y+rise,tip*.548)]
    else:
        lead=[(end,tip_y-14,tip_y+16,tip*.29),(end+5,tip_y-28,tip_y+34,tip*.448),
              (end+30,tip_y-31,tip_y+rise*.65,tip*.493),(end+88,tip_y-18,tip_y+rise,tip*.55)]
    stations=lead+[
        (xf-818,lower-129,lower,tip*(.574 if c.id=='redbull' else .615)),(xf-547,upper-154,upper,width*.436),
        (xf-292,324,h-43,width*.48),(xf,344,h,width*.54),
        (-1301,331,tub-34,width*.654),(-1100,308,tub-1,212),(-955,238,tub+2,237),
        (-865,142,tub,252),(-787,112,tub-42,263),(-650,81,479,265),
        (-532,72,409,258),(-208,63,359,267),(186,64,388,288),
        (760,75,391,253),(1390,132,342,168),(1980,194,365,103)]
    return stations


def nose(a,c,p,*,prior_nose=False,prior_root=False,prior_keel=False):
    from track_monocoque import frames
    a.group=0
    xf=c.front
    end=xf-p.nose[0]
    net=frames(c,nose_rows(c,p),prior_nose=prior_nose,prior_root=prior_root,prior_keel=prior_keel)
    a.skin('Survival cell and nose',1,net,steps=6,around=2)
    shell=a.pieces[-1]
    probes(a,c,shell,prior_root=prior_root)
    from track_monocoque import instrument_pod
    instrument_pod(a,c,shell,p.cockpit[0])
    from track_fittings import coaming
    coaming(a,c)
    grid,normals,_=sample(shell)
    mid=grid.shape[1]//4
    from track_access import CAPPED,EXPOSED,fitting
    for station,radius,depth in ((end+277,8.8,4.),(xf+298,4.3,2.2)):
        i=np.argmin(abs(grid[:,mid,0]-station))
        head=grid[i,mid]
        axis=normals[i,mid]*np.sign(normals[i,mid,1])
        if station==end+277 and (c.id==EXPOSED or c.id in CAPPED):
            fitting(a,c,shell,end,head,axis,prior_nose=prior_nose,prior_root=prior_root)
            continue
        a.rod('Flush adjuster bezel',6,head-depth*axis,head+.88*axis,radius,.91*radius)
        a.rod('Flush adjuster socket',8,head+.15*axis,head+1.08*axis,radius*.56,n=8)


def halo_arch(a,path):
    """Fit the 29.2 mm by 0.92 section from the centreline outwards.

    Projecting only from one end introduces a roll bias in an elliptical
    section. Average the orientations arriving from the two feet, never
    the radii. The crown and foot positions remain the authored datums.
    """
    from geometry import unit, basis
    p=np.asarray(path,dtype=float)
    mirror=np.array([1.,1.,-1.])
    assert len(p)%2 and np.array_equal(p,p[::-1]*mirror)
    t=unit(np.gradient(p,axis=0))
    u,_=basis(t[0])
    axes=[]
    for tangent in t:
        u=unit(u-np.dot(u,tangent)*tangent)
        axes.append(u)
    axes=np.asarray(axes)
    u=unit(axes+axes[::-1]*mirror)
    v=np.cross(t,u)
    assert np.min(np.sum(u*axes,axis=1))>.998
    angle=np.arange(20)[:,None]*(np.pi/10.)
    rings=p[:,None]+29.2*(u[:,None]*np.cos(angle)+.92*v[:,None]*np.sin(angle))
    assert np.allclose(rings,rings[::-1]*mirror,atol=1e-10,rtol=0.)
    a.skin('Halo',11,rings,steps=5,around=2)


def protection(a,c,p,*,prior_root=False):
    a.group=6
    if prior_root:
        foot,top,height=p.cockpit[:3]
        base=p.nose[-1]
        curve=[
            (203,677,237),(94,715,249),(-24,744,264),(-153,756,272),
            (top+235,height-52,268),(top+132,height-39,251),
            (top+61,height-25,202),(top+17,height-9,131),
            (top+1,height-2,61),(top,height,0)]
        if c.id=='mercedes':
            curve=[(x+dx,y+u,z+v) for (x,y,z),dx,u,v in zip(curve,
                (0,0,0,0,0,0,3,8,14,15),(0,1,3,4,7,8,10,12,10,10),
                (0,4,11,18,23,22,18,16,7,0))]
        arch=[(x,y,-z) for x,y,z in curve]+curve[-2::-1]
        halo_arch(a,arch)
        # A curved tapered stanchion grows from the nose. Its side profile is
        # much deeper than its frontal width.
        a.loft('Halo post',11,[(base-44,foot-32,foot+107,14),(base,foot-21,foot+100,12),
            (base+54,foot+25,foot+146,9.5),(height-61,top-172,top-83,8.7),
            (height-18,top-84,top+3,12),(height+5,top-28,top+32,19)],
            .62,16,axis=1,steps=6)
    else:
        from track_halo import make_halo
        make_halo(a,c,p,halo_arch)
    for s in (-1,1):
        a.loft('Halo foot',11,[(64,642,731,35,245*s),(127,620,739,44,243*s),
               (223,598,706,56,228*s),(305,594,649,43,214*s)],.65,16,steps=5)
        a.rod('Halo retention collar',6,(132,705,243*s),(132,729,243*s),14,12,n=16)
        a.rod('Halo retention pin',7,(132,726,243*s),(132,731,243*s),6,n=8)


def canopy(a,c,profile,*,prior_plan=False):
    x,roof,_=profile.intake
    lead,spine,tail,fin_x,fin_y=profile.fin
    start=len(a.pieces)
    engine(a,c)
    skip={'Dorsal fin','Camera tower','Onboard camera','Camera lens surround',
          'Lens','Telemetry antenna'}
    # The relief follows the race fairings rather than the studio vents.
    skip.update(('Cooling gill','Louvre lip'))
    a.pieces=[p for p in a.pieces if p.name not in skip]
    dx=x-164+(8 if c.id=='mercedes' else 0)
    dy=roof-970
    for p in a.pieces[start:]:
        if p.name in ('Airbox splitter','Airbox horn'):
            translate(p,dx,dy)
            if c.id=='audi' and p.name=='Airbox splitter':
                # The red leading edges converge strongly towards the
                # crown on the R26. Keep the root in the intake return.
                ring=p.data[0]
                for row,target in zip(ring,(74.,21.)):
                    z=row[:,2].mean()
                    row[:,2]+=np.sign(z)*target-z
                p.material=18
        elif p.name=='Roll hoop intake':
            ring=p.data[0]
            if c.id=='mercedes':
                ring[:,:,2]*=np.linspace(.780,.960,len(ring))[:,None]
            ring[:8]+=(dx,dy,0)
            ring[8:]+=np.array([dx,dy,0])*np.linspace(.91,0,len(ring)-8)[:,None,None]
        elif p.name=='Engine cowling':
            ring=p.data[0]
            ring[:6,:,0]+=np.array([.59,.56,.51,.43,.33,.14])[:,None]*dx
            ring[:,:,1]+=np.clip((ring[:,:,1]-505)/450,0,1)*dy
            if c.id=='mercedes':
                # Blend the cowling into the intake instead of a second
                # bulge on each side of the roof. Retain its lower flange.
                u=np.clip((ring[:,:,1]-602.)/310.,0.,1.)
                roll=np.interp(ring[:,:,0],[242.,361.,483.,634.,986.],
                               [1.,.91,.804,.887,1.])
                ring[:,:,2]*=1.-u*u*(3.-2.*u)*(1.-roll)
    camera_housing(a,c,profile,prior_plan=prior_plan)
    if c.id=='rb':
        from track_fittings import roll_hoop_cover
        roll_hoop_cover(a)
    # The thin spine starts in the fairing. Its fall to the rear face
    # and the squared or cut trailing edge differ by constructor.
    row=[(254,597,roof-34,56),(322,570,roof-4,49),(474,501,lead+1,30),
         (603,485,lead+4,18)]
    if c.id=='mclaren':
        # Two small pressure-release steps at the leading edge of the fin.
        # On the test car these are well behind the geometric centre,
        # with a long shallow run into the first step above the diagonal.
        row.extend([(850,448,982,15),(998,439,960,14),
                    (1014,438,958,14),(1022,437,934,14),
                    (1029,436,931,14),(1252,411,919,11),
                    (1266,408,918,11),(1276,405,895,11),(1281,404,892,11)])
    elif c.id=='ferrari':
        # Four short drops between the HP roundel and the red number
        # panel. Closely spaced pairs keep a small radius at each riser
        # without introducing a separate plate or a break in the skin.
        row[-1]=(603,485,lead-11,18)
        for xx,level in ((831,971),(925,953),(1019,935),(1113,917)):
            for delta,fall in ((-7,0),(-1,0),(1,18),(7,18)):
                u=xx+delta-603
                row.append((603+u,485-.129*u,level-fall,18-.014*u))
        row.extend([(1193,408,899,10),(1205,408,898,10),
                    (1210,407,884,10),(1226,405,881,10)])
    elif c.id=='alpine':
        row[-2]=(474,501,lead-13,30)
        row[-1]=(603,485,lead-7,18)
        row.extend([(751,437,lead-17,14),(1046,412,spine,11)])
    else:
        row.extend([(745,437,lead-13,14),(1042,412,spine,11)])
    row.extend([(1342,391,tail,9),(fin_x-40,390,fin_y+3,9),
                (fin_x-6,395,fin_y,8),(fin_x,401,fin_y-8,8),
                (fin_x+25,413,fin_y-109,8),(fin_x+72,420,479,6)])
    a.loft('Dorsal fin',13,row,.30,n=16,steps=5)
    from track_intake import form
    form(a,c)
    from track_cooling import afterbody
    afterbody(a,c)
    from track_rollover import form as rollover
    rollover(a,c)


def pods(a,c,profile):
    from track_sections import stations,fairing
    index=len(a.pieces)
    for s in (-1,1):
        sidepod(a,c,s,stations=stations(c,s))
        fairing(a,c,s)
    a.pieces=[p for p in a.pieces if p.name!='Mirror trim screw']
    _,_,_,x,y=profile.cockpit
    reach=MIRROR_REACH[c.id]
    for p in a.pieces[index:]:
        if not p.name.startswith('Mirror') or p.name=='Mirror arch':
            continue
        move=(x+500,y-720)
        s=-1 if p.group==3 else 1
        if p.name in ('Mirror stalk','Mirror stabiliser'):
            ring=p.data[0]
            ring[-1]+=(*move,(reach-1)*s if p.name=='Mirror stalk' else 0)
        elif p.name=='Mirror rail':
            rail=p.data[0]
            rail[0]+=(*move,0)
            rail[-1]+=(*move,(reach-3)*s)
        else:
            translate(p,*move,reach*s)
            if p.name=='Mirror shell':
                if c.id=='mercedes':
                    # The carbon housing projects ahead of the optical
                    # backing. Do not move its two anchors or the glass.
                    shell=p.data[0]
                    shell[:,:,0]+=np.minimum(0.,shell[:,:,0]-x)*.69
                from track_fittings import mirror_case
                mirror_case(p,c,x)
                trim_mirror(a,p)
    from track_fittings import supports
    supports(a,c,profile,reach)
    if c.id=='rb':
        from track_fittings import vcarb_mirror
        vcarb_mirror(a)
    if c.id=='audi':
        # A swept blade carries the outboard mirror. Its foot sits on
        # the broad radius behind the narrow vertical mouth. The small
        # inner steady and the transverse stay are independent parts.
        a.pieces=[p for p in a.pieces if p.name!='Mirror stalk']
        for s in (-1,1):
            a.group=3 if s<0 else 4
            a.loft('Mirror stalk',2,[(-638,687,716,11,s*576),
                (-619,664,717,18,s*579),(-588,643,696,19,s*579),
                (-515,617,659,17,s*572),(-433,598,634,16,s*557),
                (-372,581,625,22,s*540),(-334,571,625,23,s*524),
                (-308,578,617,13,s*512)],.491,16,steps=4)
            a.loft('Mirror stay foot',2,[(-423,571,586,6,s*496),
                (-396,554,607,17,s*508),(-356,545,613,24,s*524),
                (-324,548,611,26,s*536),(-295,558,602,14,s*545)],
                .725,16,steps=4)
            # A radiused sill overhangs the five projections on the
            # leading edge of the floor. Its underside remains open.
            a.loft('Lower inlet sill',2,[(-693,303,308,27,s*302),
                (-678,287,323,61,s*308),(-649,274,329,79,s*323),
                (-595,254,320,98,s*352),(-525,233,298,121,s*380),
                (-438,212,289,127,s*401),(-363,189,287,123,s*403),
                (-282,190,279,97,s*412),(-203,199,256,59,s*398)],
                .552,24,steps=5,around=2)
    if c.id=='mercedes':
        # The coloured cap sits flush within the continuous housing.
        a.pieces=[p for p in a.pieces if p.name!='Mirror tip vane']
        # The wide logo-bearing stabiliser meets the optical fairing and
        # both stays. Its rounded nose is distinctly visible in plan.
        for s in (-1,1):
            a.group=3 if s<0 else 4
            a.loft('Mirror blade',19,[(237*s,678,687,23,-604),(265*s,677,691,42,-610),
                   (312*s,679,693,51,-614),(389*s,677,692,51,-612),
                   (436*s,676,691,49,-608),(482*s,674,691,39,-598)],
                   .57,16,steps=4,axis=2)


def race_parts(c, *, before_endplate=False, before_rear=False, prior_plan=False,
               prior_nose=False, prior_root=False, prior_keel=False):
    prior_nose = prior_nose or prior_plan or before_rear or before_endplate
    a=Assembly()
    profile=PROFILES[c.id]
    prior_root = prior_root or prior_nose
    prior_keel = prior_keel or prior_root
    nose(a,c,profile,prior_nose=prior_nose,prior_root=prior_root,prior_keel=prior_keel)
    protection(a,c,profile,prior_root=prior_root)
    cap(a,c,profile,prior_root=prior_root)
    if not prior_keel:
        from track_halo import dress
        dress(a,c)
    head_pads(a,c)
    pods(a,c,profile)
    canopy(a,c,profile,prior_plan=prior_plan)
    front_package(a,c)
    tailplane(a,c,profile)
    from track_tail import form as rear_rows
    rear_rows(a,c)
    from track_stern import form as afterbody
    afterbody(a,c)
    from track_floor import floor
    floor(a,c)
    boards(a,c)
    corners(a,c,circuit=True,prior_root=prior_root)
    wheel_inserts(a,c)
    from track_endplates import form
    form(a,c)
    # Refit the shell over the protected supports. The AMR26 carries
    # its original attachment to the first flap, not the main plane.
    datum=None
    if not prior_nose and c.id in ('mercedes','mclaren','aston_martin'):
        from track_monocoque import frames
        reference=Assembly()
        original=frames(c,nose_rows(c,profile),prior_nose=True)
        reference.skin('Lower datum',1,original,steps=6,around=2)
        datum=sample(reference.pieces[0])[0]
    if c.id=='mercedes':
        from track_w17_wing import form as front_rows
        front_rows(a,c,datum=datum)
        from track_w17_span import form as footplate
        footplate(a,c)
        if not before_endplate:
            from track_w17_wall import form as front_wall
            front_wall(a,c)
    else:
        from track_foreplane import form as foreplane
        foreplane(a,c,datum=datum,prior_nose=prior_nose,prior_keel=prior_keel)
        if not before_endplate:
            from track_foreplane import refine_endplate
            refine_endplate(a,c)
    from track_monocoque import tip_hardware
    tip_hardware(a,c)
    if c.id=='redbull' and not prior_root:
        # Evaluate the same closed spline with twice the angular density
        # under the exposed RB22 service seal. Keep the original stations
        # when attaching the wing and satellite parts.
        shell=next(p for p in a.pieces if p.name=='Survival cell and nose')
        net,steps,around=shell.data
        shell.data=net,steps,2*around
    from track_mould import form as mould_splits
    mould_splits(a,c)
    from track_mirrors import form as optical_units
    optical_units(a,c)
    if not (before_rear or before_endplate):
        from track_rear_wall import form as rear_panel
        rear_panel(a.pieces,c)
    if not prior_keel:
        from forebody_mould import install
        install(c,a.pieces)
    return a.pieces
