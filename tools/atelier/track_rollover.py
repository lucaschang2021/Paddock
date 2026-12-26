"""Race-specific rollover inlets and ancillary aero pieces.

The visible lip, centre dividers and end fences are read from the track
photographs. Positions below the entry and behind the dividers are inferred.
Keep the measured through-window in the rollover bridge untouched.
"""
import math
import numpy as np
from geometry import sample,section,unit
from track_hardware import turned

# Span scale, corner exponent, section taper and divider half-spacings as
# fractions of the semi-span at the bottom and top. No central dummy vane.
LIPS={
    'mercedes':(1.071,.676,.063,(.356,.135)),
    'ferrari':(.764,.678,.79,None),
    'mclaren':(.965,.79,.09,(.393,.215)),
    'redbull':(.898,.818,.255,(.491,.176)),
    'aston_martin':(.809,.692,.748,None),
    'alpine':(.989,.604,.047,(.446,.211)),
    'williams':(.94,.558,.071,(.517,.218)),
    'rb':(1.046,.412,-.045,(.421,.081)),
    'haas':(.89,.807,.387,None),
    'audi':(.897,.944,.051,(.613,.069)),
    'cadillac':(.911,.742,.197,(.641,.248)),
}


def lip(part,c):
    span,k,taper,_=LIPS[c.id]
    poles=part.data[0]
    t=np.arange(poles.shape[1])*math.tau/poles.shape[1]
    # The existing roll bridge may have compressed the lower half.
    # Work in this final local section instead of rebuilding its envelope.
    for i,row in enumerate(poles[:9]):
        blend=[.64,.81,.95,1.,1.,1.,.95,.74,.34][i]
        shape=np.sign(np.cos(t))*abs(np.cos(t))**k
        rise=np.sign(np.sin(t))*abs(np.sin(t))**k
        rise[::12]=0.
        shape[6::12]=0.
        scale=.5*np.ptp(row[:,2])/max(1.,1.+.04*c.cooling[2])
        profile=shape*(1.+taper*(.78-1.69*(.5+.5*rise)))
        # Normalise the profile at the actual widest pair, even on
        # rounded triangular horns where max beam is below the centre.
        z=scale*span*profile/abs(profile).max()
        y=row[:,1].min()+.5*np.ptp(row[:,1])*(1+rise)
        row[:,2]+=blend*(z-row[:,2])
        row[:,1]+=blend*(y-row[:,1])


def crossing(r,z,high):
    q=np.roll(r,-1,axis=0)
    select=(r[:,2]>z)!=(q[:,2]>z)
    p=r[select]
    v=q[select]-p
    roots=p+v*((z-p[:,2])/v[:,2])[:,None]
    if not len(roots):raise ValueError('Divider outside inlet')
    return roots[(np.argmax if high else np.argmin)(roots[:,1])]


def internals(a,c,p):
    layout=LIPS[c.id][-1]
    if not layout:return
    sampled=sample(p)[0]
    throat=sampled[13]
    width=np.max(abs(throat[:,2]))
    draw=8.8 if c.id=='audi' else 7.6 if c.id=='rb' else 5.6
    for sign in (-1,1):
        z0,z1=np.array(layout)*width*sign
        lower,upper=crossing(throat,z0,False),crossing(throat,z1,True)
        lower[1]-=3.15
        upper[1]+=2.7
        # The second face extends into the mouth and picks up a narrow
        # mounting land. The face on R26 gets the red circuit trim.
        def line(t,depth):
            x,y,z=lower*(1-t)+upper*t
            return (y,x-1.3,x+depth,draw*(1.0-.11*t),z)
        a.loft('Airbox splitter',18 if c.id=='audi' else 0,
               [line(t,d) for t,d in [(0.,15.),(.092,24.),(.33,38.),
               (.74,32.),(.945,22.),(1.,14.)]],.49,14,axis=1,steps=3,around=2)
        if c.id=='williams':
            x,y,z=lower*.801+upper*.199
            a.loft('Intake tie',0,[(v*sign,y-3.15,y+3.15,10.4,x+13.2)
                   for v in (-.55*width,0.,.55*width)],.52,12,axis=2,steps=3)
            break
    if c.id=='williams':
        # The other divider has the same wing section and rake.
        source=a.pieces[-2]
        reflected=source.data[0].copy()
        reflected[:,:,2]*=-1.
        a.skin('Airbox splitter',0,reflected,steps=3,around=2)


# Position on the duct measured from the lip, height below roof, reach,
# leading edge chord and change of incidence towards the tip.
WINGLETS={
    'ferrari':(85.,61.,224.,81.,-3.),
    'aston_martin':(92.,68.,192.,61.,7.),
    'williams':(85.,78.,224.,78.,-3.),
    'audi':(95.,65.,198.,71.,4.)
}


def turning_foil(a,label,s,x,y,stations):
    """Sweep a solid airfoil around the radius of the curled outer edge.

    Span station, height, section half-thickness, chord, local dihedral,
    rearward sweep and trailing-edge offset, in millimetres and degrees.
    Rotating each profile through the turn avoids a razor-thin wedge.
    """
    rings=[]
    for z,dy,t,length,angle,sweep,incidence in stations:
        theta=math.radians(angle)
        ring=section(0.,-t,t,length*.5,0.,power=.77,n=20)
        u=ring[:,2]/length
        # Round leading edge, tapered trailing edge; use section-local
        # curvature for both horizontal portions and upright fences.
        height=ring[:,1]*(1.-.51*u)+incidence*u+.24*t*(1.-4.*u*u)
        rings.append(np.stack((x+sweep+ring[:,2],y+dy+height*math.cos(theta),
                               s*(z-height*math.sin(theta))),axis=1))
    a.skin(label,0,rings,steps=4,around=2,packed_fan=True)


def auxiliary(a,c,s,x,roof):
    if c.id=='redbull':
        # The narrow upturned lip returns just past vertical. Unlike
        # the Aston Martin it has no supporting fence above the curl.
        turning_foil(a,'Airbox horn',s,x,roof,[
            (39.,-8.,6.5,74.,12.,-6.,5.),(64.,-2.,5.3,65.,11.,-3.,4.8),
            (86.,1.,4.3,55.,2.,1.,4.),(121.,1.1,3.6,48.,0.,6.,3.),
            (148.,1.1,3.1,41.,0.,9.,2.),(162.,1.35,2.6,37.,11.,10.,1.4),
            (167.,3.,2.3,35.,36.,11.,1.),(169.,7.,2.1,34.,69.,11.,.8),
            (169.5,12.,1.9,33.,94.,11.,.4),(168.,15.,1.6,31.,120.,11.,0.),
            (166.,16.,1.1,26.,129.,11.,0.)])
    elif c.id=='alpine':
        # Just above the shoulder. The leading edge drops gently onto
        # the roof and the pointed end thins in chord as well as height.
        turning_foil(a,'Airbox horn',s,x,roof,[
            (70.,-5.,6.8,88.,-3.,-8.,5.),(89.,-7.,6.7,84.,-4.,-4.,4.5),
            (112.,-8.,6.,75.,-1.,0.,3.7),(136.,-7.,5.2,68.,3.,4.,3.8),
            (149.,-6.,4.6,60.,6.,8.,3.),(159.,-5.,3.2,46.,6.,11.,2.8),
            (164.,-4.5,1.8,31.,5.,13.,1.7),(166.,-4.,1.2,13.,3.,14.,.7)])
    elif c.id=='ferrari':
        turning_foil(a,'Intake upper flick',s,x,roof,[
            (23.,-18.,6.,65.,-3.,-4.,4.),(57.,-20.,5.7,61.,-3.,-1.,3.5),
            (111.,-20.,4.9,57.,1.,4.,3.),(150.,-19.5,4.4,57.,2.,7.,2.6),
            (166.,-18.,3.9,56.,12.,9.,2.),(174.,-15.,3.7,56.,39.,10.,1.),
            (177.,-8.,3.3,57.,73.,11.,.5),(178.,2.,3.1,58.,87.,11.,.3),
            (179.,24.,2.7,60.,87.,12.,.2),(179.5,31.,2.3,61.,88.,12.,0.),
            (179.5,33.,1.6,58.,90.,12.,0.)])
    elif c.id=='williams':
        turning_foil(a,'Intake upper flick',s,x,roof,[
            (62.,-39.,6.5,66.,3.,-5.,4.),(104.,-37.,6.,62.,5.,0.,4.),
            (146.,-33.,5.5,54.,8.,7.,3.),(169.,-27.,5.,48.,16.,10.,2.8),
            (183.,-22.,4.,44.,20.,13.,2.5),(190.,-19.,2.5,37.,20.,14.,2.5),
            (192.,-18.,1.5,29.,21.,14.,1.5)])


def appendages(a,c,p):
    x0=p.data[0][5,:,0].mean()
    roof=p.data[0][5,:,1].max()
    if c.id in ('redbull','alpine'):
        x=x0+(93. if c.id=='redbull' else 79.)
        for s in (-1,1):auxiliary(a,c,s,x,roof)
        return
    if c.id not in WINGLETS:return
    reach,drop,span,chord,lift=WINGLETS[c.id]
    x=x0+reach
    h=roof-drop
    half=.5*np.ptp(p.data[0][7,:,2])
    start=half*.61
    for s in (-1,1):
        auxiliary(a,c,s,x,roof)
        thick={'ferrari':17.,'aston_martin':6.2,'williams':13.6}.get(c.id,8.)
        rows=[]
        for f,q in ((0.,1.2),(.24,1.15),(.64,.97),(.93,.85),(.99,.7),(1.,.49)):
            z=start+(span-start)*f
            centre=h+lift*f+.7*math.sin(math.pi*f)
            ring=section(s*z,centre-thick*q,centre+thick*q,chord*.5*(1.-.15*f),
                         x+f*9.,power=.71,n=16)
            ring[:,[0,2]]=ring[:,[2,0]]
            u=(ring[:,0]-x-f*9.)/chord
            ring[:,1]+=4.8*u+1.65*(1-4.*u*u)
            rows.append(ring)
        a.skin('Airbox horn',0,rows,steps=3,around=2,packed_fan=c.id in ('ferrari','williams'))
        if c.id=='aston_martin':
            # The two pronounced upturned tip fences terminate in an oval
            # cap. Keep the gap above the curved lower bezel unobstructed.
            a.loft('Intake curled fence',0,[
                (h+1.,x-16,x+23,8.,s*(span-19.)),
                (h+8.,x-26,x+39,11.,s*(span-9.)),
                (h+23.,x-25,x+35,8.5,s*(span+3.)),
                (h+47.,x-19,x+36,6.,s*(span+9.)),
                (h+72.,x-16,x+42,4.5,s*(span+14.)),
                (h+89.,x-12,x+38,4.,s*(span+16.)),
                (h+96.,x+4,x+31,2.6,s*(span+15.))],.76,16,axis=1,steps=4)
        elif c.id=='audi':
            a.loft('Intake end nib',0,[(s*z,h-2.,h+k,9.,x+24.) for z,k in
                   ((span-24.,12.),(span-17.,20.),(span-4.,15.),(span-2.,9.))],
                   .79,12,axis=2,steps=3)


def form(a,c):
    # Only replace the two generic plates. The existing bridge, end
    # bulkhead, steering support and aft hood remain the same solids.
    a.pieces=[p for p in a.pieces if p.name not in ('Airbox horn','Airbox splitter')]
    p=next(p for p in a.pieces if p.name=='Roll hoop intake')
    a.group=p.group
    lip(p,c)
    internals(a,c,p)
    appendages(a,c,p)
