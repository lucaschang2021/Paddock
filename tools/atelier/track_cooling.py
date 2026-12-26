"""Rear cooling bodies and heat-extraction slots, millimetres, +Y up.

Surface returns are continuous, clamped solids, tapered inside the outer
mould line. Black lining belongs to the internal surface only. Aft mouth
profiles for six cars are informed by the long-lens views in the first
and second Bahrain tests. The other five and all hidden dimensions are
estimates using side views and cars with similar power units.
"""
import numpy as np
from geometry import sample

# Tip x, tailpipe height, half-beam, sole height, left and right shoulder
# height, high centre, low-centre saddle, turnback, middle haunch, silhouette.
# Outlet shoulders are symmetric about the vehicle centreplane.
EXIT={
    'mercedes':     (1786,483,248,388,552,588,431,228,245,'shelf'),
    'ferrari':      (1774,491,261,396,557,621,420,206,234,'square'),
    'mclaren':      (1765,489,304,384,539,606,408,239,268,'square'),
    'redbull':      (1759,504,267,384,557,612,416,207,254,'arch'),
    'aston_martin': (1709,493,212,400,556,617,427,184,222,'slot'),
    'alpine':       (1685,513,153,402,539,609,445,158,194,'round'),
    'williams':     (1737,494,231,393,546,608,433,219,244,'shelf'),
    'rb':           (1760,505,233,387,526,602,423,182,239,'twin'),
    'haas':         (1756,491,249,390,540,608,423,223,248,'square'),
    'audi':         (1743,497,222,403,527,602,438,188,217,'slot'),
    'cadillac':     (1739,491,246,401,544,618,421,229,257,'round')
}


def outlet(spec):
    # 17 lateral and vertical controls define half of each rear opening.
    # Starting on the lower centreline preserves the index of the upper
    # crown and side seam of the original 32-control intake fairing.
    _,_,b,lo,ridge,arch,sill,_,_,kind=spec
    bottom=[(0,sill),(.17,sill-6),(.301,lo+12),(.505,lo-2),(.736,lo),
            (.925,lo+16),(.979,lo+37),(1.008,lo+63),(1.007,(lo+ridge)*.5)]
    if kind=='square':
        top=[(1.002,ridge-28),(.944,ridge-1),(.833,ridge+2),(.612,ridge),
             (.377,ridge+1),(.311,ridge+5),(.178,arch-2),(0,arch+2)]
    elif kind=='shelf':
        top=[(1,ridge-31),(.912,ridge-8),(.746,ridge),(.568,ridge-3),
             (.388,ridge-1),(.309,ridge+5),(.128,arch-1),(0,arch)]
    elif kind=='arch':
        top=[(.966,ridge-16),(.878,ridge+15),(.737,ridge+29),(.564,arch-12),
             (.406,arch-4),(.275,arch),(.114,arch+1),(0,arch+2)]
    elif kind=='twin':
        top=[(.963,ridge-27),(.86,ridge+5),(.69,ridge+12),(.535,ridge+3),
             (.37,ridge-17),(.256,ridge+5),(.189,arch+5),(0,arch+3)]
    elif kind=='slot':
        top=[(.982,ridge-38),(.849,ridge-6),(.621,ridge+12),(.497,ridge+9),
             (.392,ridge+16),(.289,ridge+37),(.17,arch-3),(0,arch)]
    else:
        top=[(.97,ridge-18),(.869,ridge+12),(.733,ridge+19),(.609,ridge+27),
             (.382,arch-12),(.232,arch-7),(.117,arch-1),(0,arch)]
    half=bottom+top
    contour=half[8:]+[(-z,y) for z,y in reversed(half[1:-1])]+half[:8]
    return np.array([(y,z*b) for z,y in contour],float)


def transition(x,y0,y1,width,flat):
    # The lower wall tightens round the gearbox while the high centre
    # blends tangentially into the spine. The top ridge has a much smaller
    # radius than the sides.
    t=np.arange(32)*np.pi/16
    u=np.sin(t)
    y=y0+.5*(y1-y0)*(1+np.sign(u)*np.abs(u)**.85)
    r=np.cos(t)
    z=width*np.sign(r)*np.abs(r)**(.92-flat*.36)
    z*=1.-.22*np.maximum(-u,0.)**2
    return np.column_stack((np.full(32,x),y,z))


def afterbody(a,c):
    # Reuse the leading rings and their already-fitted roll structure.
    p=next(u for u in a.pieces if u.name=='Engine cowling')
    old,_,around=p.data
    rows=[ring for ring in old if ring[:,0].mean()<702.]
    spec=EXIT[c.id]
    x,y,w,low,ledge,crest,sill,depth,beam,kind=spec
    surface=outlet(spec)
    centre=np.array([.5*(low+ledge),0.])
    # A narrow return at the lip increases gradually with depth into
    # the duct. Use sections that cannot fold into the surrounding body.
    def at(station,span,ys,offset=0.):
        return np.column_stack((np.full(32,station),
            (surface-centre)*[ys,span]+centre+[offset,0.]))
    flat={'shelf':.62,'square':.81,'arch':.42,'twin':.58,'slot':.77,'round':.27}[kind]
    delta=old[len(rows)-1][:,1].max()-945.
    rows.extend([
        transition(805,158,868+delta*.51,beam*1.043,flat*.25),
        transition(985,166,781+delta*.32,beam,flat*.47),
        transition(1171,185,706+delta*.15,beam*.951,flat*.7),
        transition(1309,236,663,.714*beam+w*.418,flat),
        transition(x-depth-83.,286,max(648,crest+67),max(w*1.071,beam*1.04),flat)])
    def neck(xx,bottom,high,f):
        q=transition(xx,bottom,high,w*1.06,flat)
        r=at(xx,1.06,1.19)
        return q*(1-f)+r*f
    rows.extend([neck(x-depth-17.,294.,max(643.,crest+62.),.17),
                 neck(x-depth+60.,316.,crest+42.,.43),
                 at(x-74.,1.057,1.182),at(x-24.,1.026,1.068),
                 at(x-5.,1.006,1.017),at(x-1.5,1.,1.),
                 at(x,.997,.988),at(x,.986,.961),
                 at(x-2.,.977,.947),at(x-11.,.967,.93),
                 at(x-67.,.931,.894),at(x-depth+53.,.883,.833),
                 at(x-depth+14.,.822,.792),at(x-depth,.799,.76)])
    # The clamped start and end are planar. Walking from the recessed cap
    # over the rolled rim assigns the lining independently from the paint.
    p.data=(np.asarray(rows[::-1]),4,around)
    p.lining=((4,8),(6,0))
    a.group=5
    # Heat shields and two narrow frames at the deep end of the return.
    for s in (-1,1):
        a.rod('Outlet lower stay',6,(x-depth-9,y-83,s*59),
            (x-depth+74,y-66,s*w*.732),4.2,3.45,n=12)
        a.rod('Outlet frame',0,(x-depth+18,y-136,s*w*.575),
            (x-depth+42,ledge-3,s*w*.533),7.8,5.2,n=12,squash=.61)
    # The sump narrows quickly once it clears the tank. Keep a separate
    # backbone below the open duct for the impact box and drivetrain.
    a.loft('Gearbox keel',0,[(1286,173,363,139),(1384,145,359,157),
            (1504,149,366,146),(1691,158,398,121),(1898,202,394,97),
            (2032,247,369,69)],.49,24,steps=5)
