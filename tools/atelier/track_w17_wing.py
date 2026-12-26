"""Three-element W17 front module, estimated from the 2026 launch and test views.

Apply once to the circuit assembly after track_endplates.form(a, c). The datum
is the existing millimetre wing sweep. This is static display geometry. The
first flap carries the nose, the centre of the trim flap is fixed and its
outer spans have separate pivot ends. No artwork or appearance settings here.
"""
import math
import numpy as np
from geometry import Assembly,sample
from track_aero import leading


# Spanwise control heights. The continuous leading lip and the upper exit
# follow two different curves; the shoulder is wider than the central spoon.
_Z=(0,63,126,175,225,282,342,390,439,496,552,610,655)
_FLOOR=(73,74.4,77.2,79,86,95,109,120,135,151,162,163.5,154)
_EXIT=(159,160,161,163,169,182,195,205,215,225,233,235,236)
_FACT=(1.,1.,1.,.99,.975,.94,.91,.91,.92,.94,.97,.99,1.)
_STATIONS=((0.,.446),(.420,.726),(.697,1.))

# The section poles walk from the rolled leading edge over the upper surface,
# round the finite trailing edge and back along the convex underside. Heights
# in the two lower profiles are relative to the common leading-edge datum.
_BELLY=(
    (.117,26.0),(.194,28.6),(.273,28.5),(.404,25.1),
    (.590,17.8),(.755,12.3),(.89,10.1),
    (.96,9.7),(.995,9.4),(1.,8.8),(.999,8.2),(.980,7.65),(.887,5.25),
    (.728,2.4),(.517,.05),(.338,-.37),(.190,.42),(.087,1.75),
    (.030,3.08),(.008,4.6),(.001,6.22))
_FIRST=(
    (0,20.75),(.006,24.6),(.025,27.4),(.095,30.25),(.251,29.6),
    (.542,25.75),(.837,22.5),(.978,22.1),(1.,21.75),(.999,20.95),
    (.942,19.8),(.785,17.6),(.520,14.85),(.263,14.75),(.115,15.9),
    (.043,17.2),(.008,19.1))
# The upper skin opens towards the front: its clear working face is broader
# than either lower element. f, fraction of local exit rise, edge thickness.
_TRIM=(
    (0.,0.,0.),(.004,0.,2.8),(.019,.004,4.3),(.058,.015,5.1),
    (.135,.007,5.25),(.251,.061,5.54),(.397,.211,5.56),
    (.563,.402,5.0),(.708,.572,4.0),(.859,.77,2.9),
    (.963,.939,1.55),(.996,.995,.72),(1.,1.,-.10),
    (.996,.993,-1.25),(.943,.888,-2.7),(.817,.677,-4.1),
    (.647,.406,-5.35),(.449,.165,-6.1),(.257,.035,-4.95),
    (.113,.001,-3.45),(.045,-.006,-2.61),(.008,-.003,-1.95))


def _datum(c,z):
    span=abs(z)
    lead=leading(c,z,0.)[0]
    length=leading(c,z,1.)[0]-lead
    low=np.interp(span,_Z,_FLOOR)
    high=np.interp(span,_Z,_EXIT)
    factor=np.interp(span,_Z,_FACT)
    return lead,length,low,high,factor


def _root(z):
    return float(np.interp(abs(z),(0,172,310,472,560,655),(36.,36.,35.8,34.,33.5,35.)))


def _row(c,i,z):
    lead,length,low,high,factor=_datum(c,z)
    start,stop=_STATIONS[i]
    x0=lead+start*length
    chord=length*(stop-start)
    if i==0:
        # Multi-radius cap. The nose rolls onto a short curved land before
        # the crown. A wider shoulder takes up the sweep near the endplates.
        slope=1.389+.304*(1.-math.exp(-(abs(z)/212.)**1.62))
        arch=[(2.51+d,12.27+slope*d-.038*d*d) for d in (-1.90,-1.24,-.68,0.,.68,1.24,1.90)]
        a,b=arch[0][1],arch[-1][1]
        rim=[(0.,a-2.35),(.041,a-1.52),(.264,a-.74)]+arch
        rim+=[(5.0,b+.68),(6.6,b+1.97),(9.9,19.9),(14.6,22.6)]
        crown=1.+.089*math.sin(math.pi*z/655.)**2
        belly=[(x0+f*chord,low+h*factor*(crown if j<4 else 1.),z)
               for j,(f,h) in enumerate(_BELLY)]
        return [(x0+dx,low+h,z) for dx,h in rim]+belly
    if i==1:
        return [(x0+f*chord,low+h*factor,z) for f,h in _FIRST]
    root=low+_root(z)*factor
    return [(x0+f*chord,root+frac*(high-root)+dy*factor,z) for f,frac,dy in _TRIM]


def _airfoils(a,c):
    for i,name in enumerate(('Main plane','First flap')):
        a.skin(name,9,[_row(c,i,z) for z in np.linspace(-655,655,35)],3,1 if i==0 else 2)
    # A small physical break at each hinge leaves an uninterrupted lower lip.
    for lo,hi,count in ((-655,-128.4,17),(-126.6,126.6,9),(128.4,655,17)):
        a.skin('Trim flap',9,[_row(c,2,z) for z in np.linspace(lo,hi,count)],3,2)


def _seat(nose,x,z):
    # Fit against the live lower nose instead of assuming an absolute height.
    aft=nose.shape[1]//2
    r=nose[:,aft:]
    ys=[np.interp(z,ring[:,2],ring[:,1]) for ring in r]
    return float(np.interp(x,r[:,0,0],ys))


def _pylon(a,c,s,nose,*,trim=False):
    # Splayed feet seat on the fixed second plane only. The main plane can
    # run past both feet without a post through the inlet below the nose.
    z0=140.
    lead,length,low,_,f=_datum(c,z0)
    x=lead+.42*length
    root=low+22*f
    top=_seat(nose,x-20,103*s)+14.
    a.loft('Nose pylon',0,[
        (root-.8,x-1,x+45,7.0,s*z0),
        (root+.4,x-6,x+89,10.24,s*141),
        (root+3.6,x-5,x+110,10.6,s*141),
        (root+7,x-1,x+112,8.6,s*141),
        (root+18,x-7,x+102,6.5,s*136),
        (top-48,x-34,x+84,5.8,s*123),
        (top-26,x-59,x+62,6.3,s*112),
        (top-10,x-67,x+55,7.1,s*103),
        (top+1,x-63,x+52,8.6,s*99)],.625,14,axis=1,steps=3,around=2)
    if trim:
        # Front toe rises clear of the leading radius of the second plane.
        # Pull it back onto the chord while retaining the rear and upper edges.
        for row, weight in zip(a.pieces[-1].data[0],(1.,.95,.62,.23)):
            chord=row[:,0]
            chord+=4.*weight*(chord.max()-chord)/np.ptp(chord)


def _mechanism(a,c,s):
    # Narrow, chord-aligned bridges are nested into the two mating surfaces.
    # Keep them out of the driver's sightline across the printed upper face.
    for i,stations in enumerate(((199,346,495),(69,205,356,509))):
        for span in stations:
            z=s*span
            lead,length,low,_,f=_datum(c,z)
            x=lead+length*_STATIONS[i+1][0]
            if i==0 or span==69:
                # A short bridge wraps around the leading radius of the next
                # element. Its rounded top dies into the upper skin.
                y=low+(8.3 if not i else 20.9)*f
                height=(19.0 if not i else 22.2)*f
                a.loft('Slot gap separator',7,[
                    (y-.85,x-16,x+8,1.90,z),
                    (y+1.3,x-18,x+10,2.12,z),
                    (y+.35*height,x-15,x+6,1.71,z),
                    (y+.76*height,x-7,x+8,1.48,z),
                    (y+.92*height,x-4,x+12,1.53,z),
                    (y+height,x+4,x+11,1.00,z)],.68,10,axis=1,steps=2,around=1)
            else:
                # The upper blade alone has outboard hinge supports.
                y=low+21.*f
                sy=low+_root(z)*f
                a.loft('Trim flap clevis',0,[
                    (y-1.6,x+2,x+11,2.65,z),
                    (y+1.,x+2,x+12,2.81,z),
                    (sy-4*f,x-4,x+6,2.43,z),
                    (sy+2*f,x-2,x+5,2.11,z)],.60,10,axis=1,steps=2,around=1)
                a.rod('Trim clevis pin',6,(x+1,sy,z-4),(x+1,sy,z+4),2.8,n=10)
    # An axle and a narrow shoulder join each movable span to the fixed centre.
    lead,length,low,_,f=_datum(c,127.5)
    hx=lead+length*.737
    hy=low+(_root(127.5)+.38)*f
    a.rod('Upper flap pivot',6,(hx,hy,116*s),(hx,hy,140*s),3.5,n=12)
    a.rod('Upper flap bearing',0,(hx,hy,125.9*s),(hx,hy,129.2*s),5.2,n=14)
    x,y,z=leading(c,s*566,.9)
    lead,length,low,high,f=_datum(c,z)
    shoulder=low+_root(z)*f
    seat=shoulder+.50*(high-shoulder)
    a.rod('Flap actuator',6,(x,seat,z),(x+26,y+63,z),6.7,4)
    # Existing collar and upper eye remain at their original positions.
    lead,length,low,high,f=_datum(c,z+s*40)
    face=low+_root(z+s*40)*f
    a.rod('Flap actuation link',0,(x+25,y+59,z),
          (lead+.9*length,face+.50*(high-face),z+s*40),5,4,10,.63)


def _outboard(a,c,s):
    centre=c.front-812.8
    # Narrow rear lip behind the fairing, seen edge-on above the footplate.
    a.loft('Endplate trailing blade',0,[
        (656*s,285,299,28,centre+223),
        (687*s,288,300,29,centre+223),
        (748*s,294,305,26,centre+222),
        (815*s,305,314,23,centre+220),
        (852*s,307,314,19,centre+216),
        (861*s,308,313,11,centre+215)],.63,12,axis=2,steps=4,around=1)
    # A thin shoe turns through the rising outboard roll. The crest, outer
    # drop and trailing heel are carried by the same continuous carbon skin.
    rows=[]
    for z,y,w,dx,rear in (
        (647,154,192,15,647),(653,118,226,6,653),(662,88,248,0,662),
        (675,82,263,-1,675),(700,82,269,-1,720),(746,82,265,-1,795),
        (770,85,261,1,833),(785,93,257,1,852),(801,114,253,4,871),
        (816,135,250,5,887),(836,144,243,6,903),(851,145,236,8,913),
        (876,137,227,10,923),(897,114,220,12,928),(921,93,202,17,932),
        (934,91,195,17,934)):
        row=[]
        for t,h in ((-1,0),(-.99,3.4),(-.94,5.2),(-.70,5.4),(-.20,4.7),
                    (.52,4.2),(.96,3.2),(1,1),(1,-1.4),(.97,-2.6),(.53,-4.8),
                    (-.19,-5.1),(-.68,-5.0),(-.94,-4.1),(-.99,-2.7)):
            rake=min(1.,max(0.,(z-674)/35))
            tail=(t+1.)*.5
            drop=23.*tail+max(0.,y-81)*.55*tail**3.25
            drop+=6.*math.sin(math.pi*tail)**2*max(0.,min(1.,(845-z)/85.))
            roll=z+(rear-z)*tail
            row.append((centre+dx+w*t,y+h+(4.5-drop)*rake,s*roll))
        rows.append(row)
    a.skin('Outboard tunnel',0,rows,3,2)
    a.loft('Endplate shoe',0,[
        (centre-237,96,106,9,661*s),(centre-206,85,99,13,662*s),
        (centre-96,76,89,17,664*s),(centre+87,75,89,19,664*s),
        (centre+218,78,94,15,664*s),(centre+242,86,101,9,661*s)],
        .54,12,steps=3,around=1)


def form(a,c,*,datum=None):
    """Replace only W17 front wing surfaces, bridges and their local mountings."""
    if c.id!='mercedes':
        return
    nose=datum if datum is not None else sample(
        next(p for p in a.pieces if p.name=='Survival cell and nose'))[0]
    module=Assembly()
    module.group=1
    _airfoils(module,c)
    for s in (-1,1):
        _pylon(module,c,s,nose,trim=datum is not None)
        _mechanism(module,c,s)
        _outboard(module,c,s)
    replace={p.name for p in module.pieces}
    a.pieces[:]=[p for p in a.pieces if p.group!=1 or p.name not in replace]+module.pieces
