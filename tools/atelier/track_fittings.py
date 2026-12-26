"""Airbox-mounted camera package and its individually swept pedestal.

X aft, Y up. All values are mm. The long-lens elevation sets the fore/aft
envelope and rake. Front photographs constrain the much thinner face of
the post, the outer end caps and the width of the transverse housing.
These are visible envelopes, not claims about the various teams' electronics.
"""
import numpy as np

# Post front and back at deck, housing X/Y, barrel semi-span,
# distance to the swept rear post edge, forward and aft fin heights,
# base half width and forward inclination of the top lip.
CAMERAS={
    'mercedes':     (166,344,244,1059,127,116,43,34,33,1),
    'ferrari':      (166,355,250,1071,134,122,45,38,32,-2),
    'mclaren':      (165,354,252,1088,133,127,49,39,31,-1),
    'redbull':      (97,278,179,1071,131,120,46,39,29,0),
    'aston_martin': (49,217,132,1098,136,111,51,43,34,-2),
    'alpine':       (151,342,240,1044,135,123,38,32,31,1),
    'williams':     (90,272,178,1077,133,117,47,37,30,1),
    'rb':           (135,317,222,1081,134,119,44,33,32,-2),
    'haas':         (153,334,234,1061,130,115,46,36,30,2),
    'audi':         (116,292,192,1083,129,120,50,41,29,0),
    'cadillac':     (196,377,281,1084,132,118,47,40,34,-1),
}


# Cross-bar corner exponent, socket half span, lens setback and cone rake.
# The two most visible windows are square on some photographs and
# rounder on others. Exposed glass stays inside its anodised shroud.
WINDOWS={
    'mercedes':(.432,15.6,3.1,12.), 'ferrari':(.708,14.6,2.3,16.),
    'mclaren':(.493,16.1,2.2,12.), 'redbull':(.466,16.3,3.2,16.),
    'aston_martin':(.701,14.1,2.7,10.),'alpine':(.443,15.7,3.4,14.),
    'williams':(.725,14.,2.8,12.),'rb':(.462,16.3,2.9,10.),
    'haas':(.523,15.7,3.,11.),'audi':(.825,14.9,2.7,15.),
    'cadillac':(.509,17.,3.1,14.)
}


# A transverse pair on the leading deck, one shorter post on the aft
# shelf. The two supplied W17 studio photographs show a separate twin
# centreline installation. Keep that series intact. All measurements here
# are estimates at model scale, not electronic or production dimensions.
#   half pitch, front base dx, rear base dx, forward/rear height adjustment,
#   forward/rear tip rake in mm, width of the forward socket.
POSTS={
    'ferrari':       (40.,-8.,79.,2.,2.,7.,9.,42.),
    'mclaren':       (45.,-12.,78.,4.,3.,6.,8.,44.),
    'redbull':       (43.,-10.,76.,3.,1.,7.,8.,44.),
    'aston_martin':  (44.5,-14.,69.,0.,-1.,5.,6.,43.),
    'alpine':        (43.,-11.,74.,3.,1.,5.,7.,42.),
    'williams':      (42.,-10.,77.,2.,6.,5.,5.,42.),
    'rb':            (44.,-13.,72.,3.,2.,5.,7.,44.),
    'haas':          (41.5,-12.,73.,3.,3.,5.,7.,42.),
    'audi':          (40.,-4.,77.,-1.,-2.,7.,10.,42.),
    'cadillac':      (42.,-10.,75.,2.,1.,5.,6.,42.)
}


# These lenses show an uninterrupted left half as seen from the front.
# Keep the known window on the opposite side. Do not infer a second
# forward optic from the end visible in a rear view.
ONE_WINDOW={'mclaren','redbull','rb','haas','audi','cadillac'}


def deck_cover(a,c,x,y,b,roll,camber):
    from geometry import section
    # The China plan photograph of RB22 shows a long near-flat crown.
    # The extension behind the third seat runs into a tapered return.
    # Blend it into the original ferrules without changing the end planes.
    edge=max(104.,POSTS[c.id][2]+31.)
    rings=[]
    for s in (-1,1):
        controls=[
            (6.,  58.,edge,21.,.39),
            (27., 58.,edge,21.,.39),
            (42., 58.,edge-2.,21.,.405),
            (55., 58., 95. if s>0 else 89.,20.9,.406+.10*(camber-.406)),
            (67., 58., 80. if s>0 else 72.,20.8,.406+.42*(camber-.406)),
            (b-54.,58.6,67.,20.7,.406+.86*(camber-.406)),
            (b-48.,59.,65.,20.55,camber),
            (b-43.,59.,65.,20.5,camber),
            (b-33.,59.,65.,20.5,camber),
            (b-12.,56.,60.,18.5,camber),
            (b-3., 54.,56.,16.5,camber),
            (b,    49.,51.,14.5,camber)]
        if s<0 and c.id in ONE_WINDOW:
            # Round the uninterrupted cap into the old optical envelope.
            # The edge of the ferrule and the lateral datum do not move.
            controls[-4:-3]=[(b-34.,61.,65.,20.5,camber),
                              (b-24.,66.5 if c.id=='cadillac' else 64.,64.,20.,camber),
                              (b-16.,61.5,62.,19.,camber)]
        for z,front,aft,r,corner in (controls if s>0 else controls[::-1]):
            centre=y+roll*z/b-max(0.,min(.5,(z-b+52.)/18.))
            ring=section(s*z,centre-r,centre+r,(front+aft)*.5,
                         x+(aft-front)*.5,power=corner,n=20)
            rings.append(ring[:,[2,1,0]])
    a.skin('Onboard camera',29,rings,steps=4,around=2)


def posts(a,c,x,y,b,h,k,roll):
    gap,front,rear,dh,dk,rf,rr,width=POSTS[c.id]
    # Each seal enters the shell. The second plate has a radiused outer
    # edge, and is clamped on a diagonal clear of the tapered grommet.
    start=len(a.pieces)
    for side in (-1,1,0):
        z=side*gap
        q=x+(front if side else rear)
        u=y+roll*abs(z)/b
        top=y+(h+dh if side else k+dk)
        rake=rf if side else rr
        span=width*.5 if side else 20.25
        end=24.4 if side else 20.05
        a.loft('Aerial base seal',8,[
            (u+10.,q-end+1.,q+end-1.,span-1.,z),
            (u+18.,q-end,q+end,span,z),
            (u+21.47,q-end,q+end,span,z),
            (u+22.09,q-end+.48,q+end-.48,span-.48,z)],
            .23,16,axis=1,steps=3,around=2)
        a.loft('Aerial plinth',0,[
            (u+20.9,q-end+.99,q+end-.99,span-.99,z),
            (u+22.7,q-end+.99,q+end-.99,span-.99,z),
            (u+23.58,q-end+1.43,q+end-1.43,span-1.43,z),
            (u+23.92,q-end+2.33,q+end-2.33,span-2.33,z)],
            .23,16,axis=1,steps=3,around=2)
        r=13.05 if side else 11.65
        a.loft('Aerial grommet',6,[
            (u+22.4,q-r-.66,q+r+.66,r,z),
            (u+24.5,q-r-.66,q+r+.66,r,z),
            (u+25.45,q-r+.38,q+r-.38,r-.67,z),
            (u+25.9,q-r+1.1,q+r-1.1,r-1.41,z)],
            .96,16,axis=1,steps=3,around=2)
        # Short capped cones, with a soft edge at the tip. No open
        # shells at the root or through the insulating collars.
        t=top-(u+25.)
        mid=q+.52*rake
        tip=q+rake
        name='Telemetry antenna' if side else 'Aerial lead'
        a.loft(name,0,[
            (u+23.7,q-r+1.,q+r-1.,r-1.5,z),
            (u+26.0,q-r+1.,q+r-1.,r-1.5,z),
            (u+25.+.52*t,mid-9.4,mid+9.4,8.58,z),
            (top-2.9,tip-8.,tip+8.,7.58,z),
            (top-1.1,tip-7.15,tip+7.15,6.48,z),
            (top,tip-5.42,tip+5.42,4.5,z)],
            .94,16,axis=1,steps=4,around=2)
        for j in (-1,1):
            dx=q+j*(end-6.)
            dz=z+j*(span-6.)*(side or 1)
            a.rod('Plinth fastener',7,(dx,u+22.7,dz),(dx,u+24.4,dz),2.34,2.01,n=12)
            a.rod('Plinth drive',8,(dx,u+24.,dz),(dx,u+24.57,dz),1.21,1.1,n=6)
    # End discs are small enough for the usual diagonal to collapse on
    # the phone. Choose a common closed fan on both sample grids.
    for part in a.pieces[start:]:
        if part.kind=='skin':part.packed_fan=True


def bevel_case(a,x,y):
    # Turn the overhanging lip under the lid. The lower envelope lines up
    # with the separate Bahrain elevation rather than extruding the plan.
    grid=a.pieces[-1].data[0]
    xa,ya=grid[:,:,0],grid[:,:,1]
    xa-=np.clip((y+18.-ya)/15.,0.,1.)*np.clip((xa-x-82.)/68.,0.,1.)*57.47
    a.pieces[-1].packed_fan=True


def pair_of_blades(a,x,y,h,k):
    """The two centreline stubs sit in their own raised, rolled collars."""
    for name, centre, height in (('Telemetry antenna',x+18.,h),
                                 ('Aerial lead',x+103.9,k)):
        a.loft(name,6,[
            (y+23.,centre-10.8,centre+10.8,4.45),
            (y+26.,centre-11.2,centre+11.2,4.55),
            (y+28.,centre-11.6,centre+11.6,4.74),
            (y+28.+.48*(height-28.),centre-13.8,centre+12.4,5.06),
            (y+height-1.45,centre-14.6,centre+12.7,4.8),
            (y+height-.25,centre-13.6,centre+12.6,4.25),
            (y+height,centre-12.,centre+12.,3.25)],
            .762,16,axis=1,steps=3,around=2)
        a.pieces[-1].packed_fan=True
        a.loft('Aerial grommet',6,[(y+hh,centre-r,centre+r,b)
            for hh,r,b in ((21.,15.,8.2),(24.7,16.,9.),
                           (26.4,15.8,8.7),(27.3,14.8,7.3),(27.6,14.,6.7))],
            .736,16,axis=1,steps=3,around=2)


def overhead_case(a, x, y):
    """W17 photo fit. Z<0 is the notched side of the housing in plan.

    Keep both camera windows, their clamped flange plane and the tower.
    One return is cut back behind the optical head. The opposite shoulder
    runs all the way to the spine. Stations are in the original part frame.
    """
    # Signed span, front, rear, underside relief, drop of the upper edge.
    rows = [(-128,-18,82,3.3,4.5), (-126.5,-22,89.6,1.7,2.2),
            (-123,-24,90.1,.6,.9), (-117,-25,90.55,0,.2),
            (-102,-25,90.55,0,0), (-98,-25,90.55,0,0),
            (-94,-25,92.5,0,0), (-91,-25,95.5,0,0),
            (-69.1,-25,142.8,0,0), (-66,-25,151.8,0,0),
            (-61,-25,153.35,0,0), (-50,-25,153.35,0,0),
            (10,-25,153.35,0,0), (82,-25,153.35,0,0),
            (118,-25,153.35,0,.1), (124,-24,152.4,.4,.5),
            (127,-22,150.8,1.7,1.9), (128,-18,146.1,3.3,4.5)]
    poles=[(span,y-11.+cut,y+25.-drop,(rear-front)*.5,x+(front+rear)*.5)
           for span,front,rear,cut,drop in rows]
    a.loft('Onboard camera',29,poles,.295,20,axis=2,steps=4)
    bevel_case(a,x,y)


def camera(a,c,profile,*,prior_plan=False):
    a.group=5
    f,t,x,y,b,tail,h,k,w,roll=CAMERAS[c.id]
    deck=profile.intake[1]+6.
    camber,window,stand,rake=WINDOWS[c.id]
    # Thin saddle, crowned flange and a separate narrow-waisted strut.
    # Its long chord is seen in profile. Looking through the inlet the
    # actual face is only 35–43 mm across.
    a.loft('Camera saddle',0,[
        (deck-13,f,t,w-3),(deck-3,f-5,t+6,w+3),
        (deck+4,f-3,t+4,w+4),(deck+9,f+3,t-3,w+1),
        (deck+11,f+8,t-9,w-1)],.69,20,axis=1,steps=4)
    pt=-36. if c.id=='mercedes' else 0.
    a.loft('Camera tower',0,[
        (deck+5,f+6,t-7,w-6),(deck+12,f+7,t-6,w-7),
        (deck+16,f+10,t-6,w-10),
        (deck+(y-deck)*.57,f+16,(t+x+tail)*.5-4,w-12),
        (y-14,x-39+pt*.65,x+tail-9,w-10),(y-4,x-48+pt,x+tail-5,w-7),
        (y+6,x-42+pt,x+tail,w-8)],.77,20,axis=1,steps=4)
    fitted=c.id=='mercedes' and not prior_plan
    if fitted:
        overhead_case(a,x,y)
    elif c.id=='mercedes':
        # The plan photograph shows a short, almost rectangular window
        # face and a much longer centre spine at the back. A cylinder
        # of constant chord only matched the side photograph.
        poles=[]
        for sign in (-1,1):
            stations=((8.,-25.,155.5),(25.,-25.,151.5),(48.,-25.,126.),
                      (78.,-25.,83.),(88.,-25.,72.),(99.,-25.,70.),
                      (113.,-25.,67.),(123.,-24.,63.),(128.,-20.,58.))
            for z,left,right in (stations if sign>0 else stations[::-1]):
                d=max(0.,(z-100.)/24.)
                poles.append((z*sign,y-11.+2.9*d,y+25.-3.8*d,
                              .5*(right-left),x+.5*(right+left)))
        a.loft('Onboard camera',29,poles,camber,20,axis=2,steps=4)
        grid=a.pieces[-1].data[0]
        xa,ya=grid[:,:,0],grid[:,:,1]
        xa-=np.clip((y+20.-ya)/17.,0.,1.)*np.clip((xa-x-98.)/55.,0.,1.)*47.8
    else:
        deck_cover(a,c,x,y,b,roll,camber)
    for s in (-1,1):
        # Shallow parting line at the black ferrule and the colour insert.
        if fitted:
            rear=95. if s<0 else 153.35
            centre=x+(rear-25.)*.5
            chord=(rear+25.)*.5
            a.loft('Camera ferrule',0,[(s*z,y-11.35,y+25.37,chord+.27,centre)
                                       for z in (89.,92.)],.295,20,axis=2)
            bevel_case(a,x,y)
        elif c.id=='mercedes':
            a.loft('Camera ferrule',0,[(s*z,y-11.44,y+25.42,48.,x+22.5)
                                       for z in (89.,92.)],camber,20,axis=2)
        else:
            a.loft('Camera ferrule',0,[(s*z,y-21.2,y+20.7,62.4,x+3)
                                       for z in (b-43,b-40)],camber,20,axis=2)
        if s>0 or c.id not in ONE_WINDOW:
            lens_x=x+(31. if c.id=='mercedes' else 0.)
            z=(b-26)*s
            from track_hardware import turned
            height=y+roll*(b-26.)/b+(6.3 if c.id=='mercedes' else 0.)
            # A rolled rectangular recess with the front glass set below
            # the lip. End-cap poles are planar even on the swept housings.
            a.loft('Camera lens surround',6,[(lens_x+at,height-r,height+r,k*window,z)
                   for at,r,k in [(-47.,9.7,.87),(-54.,11.4,1.),(-61.,11.6,1.),
                     (-63.,10.4,.94),(-63.45,9.7,.85),(-63.1,8.65,.79),
                     (-61.,8.42,.782),(-60.,8.42,.77)]],camber*.91,16,steps=2,around=2)
            center=np.array([lens_x-63.35+stand,height,z])
            axis=np.array([-1.,0.,0.])
            turned(a,'Lens barrel rim',0,center,axis,[(-1.13,8.3),(-.14,8.75),
                   (1.07,8.31),(1.43,7.52),(1.24,6.85),(.61,6.58)],18)
            turned(a,'Lens',23,center,axis,[(-1.,6.99),(.36,7.12),
                   (.87,6.3),(1.35,4.01),(1.52,1.96)],20,steps=3,around=2)
            for near in (-1,1):
                edge=z+near*(window-3.53)
                a.rod('Camera bezel screw',7,(lens_x-60.,height,edge),(lens_x-63.72,height,edge),
                      1.7,1.36,n=10)
        for q in (f+31,t-29):
            a.rod('Transmitter cover screw',7,(q,deck+1,(w-10)*s),
                  (q,deck+10,(w-10)*s),3.42,3.09,12)
            a.rod('Transmitter drive',8,(q,deck+9,(w-10)*s),
                  (q,deck+10.38,(w-10)*s),1.65,1.4,6)
    if c.id in POSTS:
        posts(a,c,x,y,b,h,k,roll)
    elif fitted:
        pair_of_blades(a,x,y,h,k)
    else:
        # Earlier fore/aft blade arrangement for the comparison. A second,
        # smaller blade sits in the tapered rear spine of the housing.
        for j,(q,height,rise) in enumerate(((x-8,h,rake),(x+70,k,9))):
            a.loft('Telemetry antenna' if j==0 else 'Aerial lead',0,[
                (y+1,q-20,q+24,7.1),(y+12,q-19,q+21,6.7),
                (y+height*.74,q-12+rise,q+19+rise,5.7),
                (y+height-2,q-9+rise,q+17+rise,4.5),
                (y+height,q-6+rise,q+12+rise,3.8)],.71,14,axis=1,steps=4)
            a.loft('Aerial grommet',6,[(y+height0,q-16,q+23,depth0)
                   for height0,depth0 in ((10.,8.),(18.,8.5),(21.,8.12),(23.,6.37))],
                   .744,16,axis=1,steps=2,around=1)
    # Keep the spine below the new deck and clear of the rear seat.
    drop=6. if c.id in POSTS else 0.
    a.loft('Camera tail cap',0,[(x+23,y-9,y+22-drop,13),
           (x+49,y-9,y+21-drop,12),(x+78,y-8,y+16-drop*.5,10),
           (x+tail-6,y-6,y+9,6)],.63,16,steps=5)
    if drop:a.pieces[-1].packed_fan=True


def roll_hoop_cover(a):
    # Black, tapered access blister on the side of the yellow fairing.
    # Each station seats on the compound radius at the end of the duct.
    a.group=5
    for s in (-1,1):
        a.loft('Intake access bezel',0,[
            (217,912,927,8,177*s),(230,901,936,12,177*s),
            (258,897,941,16,171*s),(299,898,938,17,170*s),
            (341,906,931,14,167*s),(381,912,924,9,177*s),
            (416,916,921,7,181*s)],.814,20,steps=5)
        a.loft('Intake access window',8,[
            (222,913,926,4,183*s),(236,907,935,7,182*s),
            (269,903,937,7,181*s),(312,906,933,5,181*s),
            (350,912,926,4,179*s),(397,917,921,4,181*s)],
            .745,16,steps=4)
        for x,z in ((231,186),(318,184)):
            a.rod('Intake cover fastener',7,(x,921,(z-9)*s),(x,921,(z+1)*s),2.67,2.44,12)


def vcarb_mirror(a):
    # The lower rail rises out of the pod and supports a second, level
    # element. The slot between the two is open through to the tub.
    a.pieces[:]=[p for p in a.pieces if p.name!='Mirror stalk']
    for s in (-1,1):
        a.group=3 if s<0 else 4
        a.loft('Mirror stalk',0,[
            (-684,688,718,8,s*577),(-652,678,712,13,s*576),
            (-610,656,688,15,s*572),(-544,639,665,17,s*566),
            (-486,602,657,22,s*557),(-444,583,651,24,s*549),
            (-420,593,642,19,s*541)],.466,16,steps=5)
        a.loft('Mirror ledge',0,[
            (-678,687,695,24,s*523),(-654,681,704,45,s*512),
            (-555,666,696,61,s*496),(-441,659,693,73,s*449),
            (-378,655,692,76,s*391),(-315,635,678,63,s*342),
            (-278,597,644,45,s*315)],.481,16,steps=4)
        a.loft('Mirror cantilever',0,[
            (s*277,661,687,36,-475),(s*323,656,686,61,-487),
            (s*414,656,680,63,-496),(s*489,658,681,46,-481)],
            .544,14,axis=2,steps=5)
        a.loft('Mirror bridge',0,[
            (642,-512,-463,9,s*540),(662,-502,-466,8,s*536),
            (688,-517,-469,7,s*532),(698,-520,-466,6,s*531)],
            .51,14,axis=1)


# Pedestal bow, chord of the foot and neck, half thickness at the shoulder,
# drop and span of the lateral foil, extension of the outboard end cap.
# R26, VCARB 03 and AMR26 have additional, separate body-colour supports.
MIRRORS={
    'mercedes':     (-8,36,23, 7,14, 59,15),
    'ferrari':      ( 9,53,32,11,22, 68, 5),
    'mclaren':      (-7,39,24, 9,17, 84, 7),
    'redbull':      (-43,61,43,12,24, 92,14),
    'aston_martin': (-34,66,35,15,29,107, 8),
    'alpine':       (-27,74,29,13,21,111, 6),
    'williams':     (-32,67,36,15,23,101,17),
    'rb':           ( 0,65,33,10,21, 89,13),
    'haas':         (-13,54,37,12,27, 92, 9),
    'audi':         (16,55,21,10,22, 73,23),
    'cadillac':     (-22,64,31,13,22,103,21)
}


def mirror_case(piece,car,x):
    # Pull only the forward half of the optical housing out towards the
    # leading edge. The glass, rear lip and trim screws keep their seats.
    if car.id=='mercedes':return
    pole=piece.data[0]
    front=np.maximum(0.,x-pole[:,:,0]-3.)
    pole[:,:,0]-=MIRRORS[car.id][-1]*np.minimum(1.,front/53.)


def supports(a,car,profile,reach):
    if car.id in ('audi','rb'):return
    key=car.id
    kick,base,head,thick,drop,chord,_=MIRRORS[key]
    _,_,_,x,y=profile.cockpit
    # Recover the attachment from the actual inlet return. The upper
    # end of each stay sits in the lower skin of the optical housing.
    stems={p.group:p.data[0] for p in a.pieces if p.name=='Mirror stalk'}
    a.pieces[:]=[p for p in a.pieces if p.name!='Mirror stalk']
    for s in (-1,1):
        a.group=3 if s<0 else 4
        pole=stems[a.group]
        low=pole[0].mean(axis=0)
        high=pole[-1].mean(axis=0)
        rows=[]
        # Larger root chord on the elevated bases of the A526 and FW48.
        for h,size in ((0,.69),(.061,.97),(.192,1.),(.46,.76),(.73,.77),
                       (.927,.96),(1.,.89)):
            xx,yy,zz=low+(high-low)*h
            xx+=4.*h*(1.-h)*kick
            span=(base+(head-base)*h)*size
            rows.append((yy-4.*(1.-h),xx-span*.65,xx+span*.35,
                         thick*(1.-.2*h),zz))
        a.loft('Mirror stalk',0,rows,.584,16,axis=1,steps=4)
        if key=='mercedes':
            # W17 uses the full-width sponsor-bearing stabiliser.
            continue
        # A separate swept, horizontal aerofoil joins the inboard rail.
        # Maintain the negative space below the glass and the thin lip.
        x0=x+10
        rows=[]
        for t,low_edge,top_edge,r,q in (
                (241,18,12,.24,24),(264,20,8,.44,22),(330,18,7,.54,14),
                (420,10,4,.51,7),(508,7,0,.45,-2),
                (561,4,-1,.33,-6),(588,2,-1,.18,-9)):
            rows.append((s*(t+reach*(t-241.)/438.),
                         y-drop-low_edge,y-drop-top_edge,r*chord,x0+q))
        a.loft('Mirror underplane',0,rows,.406,16,axis=2,steps=4)
        if key in ('aston_martin','alpine','williams','redbull','cadillac'):
            crest=high[1]-12
            x1=high[0]+18.
            y1=min(crest-16.,low[1]+38.)
            z1=abs(low[2])
            a.loft('Mirror saddle',0,[
                (z1*s,y1-17,y1+2,.43*base,low[0]+kick),
                ((z1+12)*s,y1-19,y1+11,.58*base,low[0]+kick-15.),
                ((z1+34)*s,crest-45,crest-6,.72*base,x1+15.),
                ((z1+64)*s,crest-15,crest+11,.42*base,x1),
                ((z1+81)*s,crest-6,crest+13,.36*base,x1-11.)],
                .591,16,axis=2,steps=4)


# Fulcrum height at the forward shoulder, outer rib elevation, cockpit
# coaming height, rolled edge half-width and return into the head rest.
SURROUNDS={
    'mercedes':     (630,654,645,71,664),
    'ferrari':      (658,669,654,73,680),
    'mclaren':      (651,676,656,68,669),
    'redbull':      (649,658,656,67,657),
    'aston_martin': (661,671,661,74,684),
    'alpine':       (614,633,631,72,659),
    'williams':     (651,661,653,74,670),
    'rb':           (679,681,667,73,677),
    'haas':         (653,663,662,75,681),
    'audi':         (663,667,657,67,680),
    'cadillac':     (668,670,668,71,688)
}


def coaming(a,c):
    # Extend the forward shoulder inboard to meet the front of the
    # survival cell. The separate rails do not seal over the seat bay.
    front,rib,at_mirror,w,neck=SURROUNDS[c.id]
    for s in (-1,1):
        a.loft('Cockpit surround',1,[
            (-927,304,front-15,56,147*s),(-899,267,front-3,61,167*s),
            (-851,216,front+1,66,184*s),(-764,206,rib,w,191*s),
            (-641,211,at_mirror+5,w-8,211*s),
            (-533,212,at_mirror,w-14,228*s),
            (-409,213,at_mirror-8,51,241*s),
            (-186,207,neck-45,46,244*s),(37,245,neck,52,246*s),
            (216,232,717,78,217*s),(478,207,600,83,195*s)],
            .439 if c.id in ('audi','rb','cadillac','haas') else .514,
            n=24,steps=4)
