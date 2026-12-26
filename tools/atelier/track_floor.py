"""Race floor, bib, leading-edge devices, tyre slots and diffuser in mm.

The floor has its own lower mould line. At the centre it meets the plank.
The outboard shoulder steps up and sheds its separate curled foot behind
the front tyre. Only the short aft fences project below the diffuser.
The lip sweeps and hidden attachment sections are exterior estimates.
"""
import numpy as np

from geometry import section
from track_plank import pieces as plank, DATUM


# Number / sweep of leading-edge vanes, throat lip height, channel crown,
# tyre cut (slots, shape), inner strake, outer strake, upturn, tail treatment.
# L = two-leg, D = diagonal, B = bracketed slot with turned corner.
SCHEDULE={
    'mercedes':     (4,16,156,121,2,'L',105,227,236,'split'),
    'ferrari':      (4,19,149,116,3,'B',127,268,221,'double'),
    'mclaren':      (4,23,176,125,2,'D',114,246,243,'fin'),
    'redbull':      (4,14,153,130,3,'D',113,244,234,'horn'),
    'aston_martin': (3,22,143,105,2,'B',89,231,254,'fin'),
    'alpine':       (4,18,159,118,3,'B',118,251,239,'flat'),
    'williams':     (3,25,165,120,2,'D',121,255,229,'split'),
    'rb':           (4,20,158,116,2,'L',97,213,238,'short'),
    'haas':         (4,15,164,121,2,'B',122,243,240,'flat'),
    'audi':         (5,24,145,111,3,'D',104,228,241,'short'),
    'cadillac':     (4,17,158,117,2,'L',119,253,239,'slat'),
}


# Profiles of the splitter connection, seen between the vertical turning
# vanes and the inside of the steered brake shroud. Distances from axle
# centre. A short support, a deeply boxed web and a slender tie produce
# markedly different open areas even with the same floor thickness.
# First X, span, skirt height at first and second quarters, peak,
# semi-width, foot and top of tie and its radius. No tie on a filled web.
BIB={
    'mercedes':    (657,249,103,208,269,35,479,505,4.9),
    'ferrari':     (478,414,292,327,324,61,  0,  0,0.),
    'mclaren':     (737,186, 86,145,214,38,478,458,3.9),
    'redbull':     (607,299,163,258,288,53,466,483,3.7),
    'aston_martin':(760,162, 91,139,196,31,451,455,6.3),
    'alpine':      (492,403,174,317,311,59,  0,  0,0.),
    'williams':    (496,380,171,286,304,48,  0,  0,0.),
    'haas':        (467,442,291,315,292,65,  0,  0,0.),
    'audi':        (478,398,262,322,311,54,  0,  0,0.),
    'cadillac':    (484,412,187,263,311,42,  0,  0,0.)
}


def bib_web(a,c):
    start,span,lo,mid,peak,w,foot,top,r=BIB[c.id]
    x=c.front
    if foot:
        # Upper and lower sleeves stand proud of the carbon rod. Their
        # centres follow the actual tie angle, including the reverse rake.
        def point(y):
            return (x+foot+(top-foot)*(y-52.)/293.,y,0.)
        a.rod('Front floor tie',0,point(48),point(346),r,r*1.07,n=14)
        a.rod('Front floor tie foot',0,point(47),point(77),r*2.65,r*1.7,n=16)
        a.rod('Tie fork',0,point(271),point(335),r*1.09,r*3.76,n=16)
        for at in (75,274):
            a.rod('Tie swage',7,point(at),point(at+8),r+1.6,r+1.4,n=14)
    # Keep both root edges inside the sloping bib at all intermediate
    # stations, with a short radius into the spindle-like front corner.
    lead=x+start
    inset=11 if foot else 3
    opening=lo-21 if not foot else 78
    peak_x=lead+span*.52
    net=[(lead,56,opening,10),(lead+inset,53,lo,16),
         (lead+.096*span,56,mid-8,w*.601),
         (lead+.243*span,60,mid+3,w*.823),
         (peak_x,61,peak,w),(lead+.747*span,62,peak-39,w+17),
         (lead+.914*span,64,159,w+27),(lead+span,68,113,w+35)]
    a.loft('Bib root',0,net,.41,20,steps=5)
    if not foot:
        # Returned carbon foot where the removable vertical panel meets
        # the central splitter. It stays inboard of the separate fences.
        a.loft('Bib mounting flange',0,[
            (lead-5,45,61,27),(lead+7,44,76,39),
            (lead+31,47,84,w+19),(lead+133,57,83,w+34),
            (lead+226,65,87,w+37)],.43,16,steps=4)
        for side in (-1,1):
            a.rod('Bib mounting pin',7,(lead+34,68,(w+3)*side),
                  (lead+34,80,(w+3)*side),5.2,4.9,10)


def pan(a,c):
    xf=c.front
    _,_,lip,roof,_,_,_,_,out,_=SCHEDULE[c.id]
    # Centre keel flows into a single uninterrupted, stepped main moulding.
    # Each pair gives lateral distance and height. End rings are planar.
    def ring(x,r,b,top,ledge,floor,thickness):
        # The outer rail and its rolled skin are independent mouldings.
        # Keep the base pan at 1450 mm including the cubic edge radius.
        r=min(724.8,r)
        j=min(247.,r*.67)
        width=r-j
        h=floor
        t=thickness
        # Half section from bottom centre around the edge to top centre
        u=[(0,b),(j*.34,b),(j*.71,b),(j-15,b),(j-4,b+.15),(j+1,b+.92),
           (j+width*.067,b+(h-b)*.19),(j+width*.105,b+(h-b)*.84),
           (j+width*.157,h-1.2),(j+width*.24,h),(j+width*.44,h+.34),
           (j+width*.73,h+.47),(r-13,h+.97),(r-3,h+1.4),(r,h+2.57),
           (r+.4,h+t*.51),(r,h+t-1.9),(r-2.6,h+t-.21),(r-11,h+t+.33),
           (j+width*.74,h+t+1.3),(j+width*.47,ledge),
           (j+width*.25,(ledge+top)*.5),(j,top-2.7),
           (j*.84,top-.7),(j*.51,top-.19),(0,top)]
        return [(x,y,z) for z,y in u]+[(x,y,-z) for z,y in reversed(u[1:-1])]
    lip2=lip-16.
    net=[
        ring(xf+1104,736,DATUM,83,110,93,9),
        ring(xf+1109,747,DATUM,97,lip2,87,12),
        ring(xf+1127,756,DATUM,122,lip,86,17),
        ring(xf+1216,760,DATUM,127,lip+9,86,21),
        ring(xf+1357,754,DATUM,116,lip-7,86,20),
        ring(-92,749,DATUM,105,roof+4,86,18),
        ring(409,735,DATUM,104,roof-13,86,15),
        ring(821,719,DATUM,108,roof-13,86,16),
        ring(985,711,DATUM,112,roof-8,86,17),
        ring(1073,708,DATUM,114,roof,86,20),
        ring(1106,704,DATUM,117,roof+4,86,20),
        ring(1112,587,DATUM,122,roof+8,87,18),
        ring(1127,583,DATUM,133,143,87,24),
        ring(1215,545,DATUM,153,162,89,42),
        ring(1328,478,DATUM,174,184,99,69),
        ring(1381,425,DATUM,187,191,110,75),
        ring(1395,402,DATUM,194,196,119,73),
        ring(1432,373,41,194,195,123,72),
        ring(1498,366,56,180,183,131,52),
        ring(1661,357,102,188,194,153,41),
        ring(1887,357,out-69,out-23,out-25,out-56,28),
        ring(1996,357,out-23,out+5,out+8,out-19,24),
        ring(2040,355,out-7,out+8,out+11,out-6,15),
        ring(2045,355,out-5,out+3,out+6,out-4,8)]
    a.skin('Carbon floor',0,net,steps=5,around=2)
    # The front plank fasteners finish inside a flared under-nose bib.
    # Closely spaced corners give a genuine flat seat, even at the first hole.
    def lower(x,r,high):
        u=[(0,36),(r*.78,36.001),(r-9,36.007),(r-2,36.08),(r,37.6),(r+.2,41),
           (r,high-3),(r-4,high),(r*.59,high+.7),(0,high+.9)]
        return [(x,y,z) for z,y in u]+[(x,y,-z) for z,y in reversed(u[1:-1])]
    a.skin('Split bib',0,[lower(xf+425,92,48),lower(xf+431,98,55),lower(xf+477,112,64),
        lower(xf+631,158,76),lower(xf+931,248,84),lower(xf+1098,289,82),
        lower(xf+1112,297,81)],steps=6,around=2)
    if c.id=='rb':
        # Two separate black vanes below the tub, open all the way down
        # to the broad front edge of the bib in the Bahrain elevation.
        # Each is attached both to the bib and to the lower monocoque.
        a.loft('Front floor tie',0,[
            (49,-1166,-1129,16),(59,-1169,-1125,17),
            (76,-1161,-1135,9),(126,-1156,-1138,7),
            (253,-1157,-1135,8),(303,-1160,-1130,11),
            (327,-1166,-1127,14)],.514,16,axis=1,steps=5)
        a.loft('Front floor tie foot',0,[(49,-1172,-1121,21),
            (58,-1171,-1118,22),(76,-1163,-1131,13)],.56,16,axis=1)
        a.loft('Bib root',0,[
            (62,-1055,-933,36),(73,-1051,-938,35),
            (84,-1044,-949,31),(109,-1040,-957,30),
            (194,-1042,-958,30),(247,-1047,-946,37),
            (319,-1053,-924,51)],.352,16,axis=1,steps=5)
        a.loft('Bib trailing fillet',0,[(-964,62,96,38),
            (-886,64,144,62),(-804,67,153,85),(-724,68,117,96)],
            .568,16,steps=4)
        for x in (-1149,-1028):
            a.rod('Bib fastening',7,(x,58,0),(x,77,0),9,7,14)
        return
    bib_web(a,c)


def foot(a,c,s):
    xf=c.front
    # Foot stays clear of the bib when seen from below.
    a.loft('Floor foot',0,[(xf+650,91,101,85,s*761),
        (xf+659,87,111,114,s*764),(xf+745,86,101,119,s*765),
        (xf+855,86,106,117,s*754),(xf+1099,86,106,97,s*721),
        (xf+1281,87,103,78,s*696),(xf+1348,93,102,47,s*701)],
        .245,24,steps=6)
    a.loft('Rolled foot edge',0,[(xf+662,91,110,4,s*849),
        (xf+741,89,124,5,s*877),(xf+821,88,123,6,s*878),
        (xf+993,89,116,5,s*837),(xf+1130,90,112,5,s*804),
        (xf+1271,91,112,5,s*770)],.36,12,steps=6)
    # The short blades live above and immediately in front of the shoulder.
    count,sweep,lip,*_=SCHEDULE[c.id]
    for j in range(count):
        t=j/(count-1)
        k=xf+1075.+6.*t
        z=321.+t*242.
        roof=lip+18.-31.*t
        a.loft('Floor leading edge vane',0,[(k,99,118,2.9,z*s),
            (k+4,97,roof-6,4.1,(z+1)*s),(k+28,96,roof,4.8,(z+6)*s),
            (k+96,99,roof-24,4.1,(z+sweep)*s),
            (k+141,102,121,3.2,(z+sweep+6)*s)],.305,12,steps=5)
    if c.id in ('ferrari','redbull'):
        # Short bridging blades on the Ferrari, false leading shelf on RB22.
        if c.id=='ferrari':
            for j in range(count-1):
                z=328+j*242/(count-1)
                a.loft('Floor interplane',0,[(z*s,128,134,31,xf+1118),
                       ((z+47)*s,131,138,39,xf+1121),((z+84)*s,129,135,28,xf+1122)],
                       .36,12,axis=2,steps=5)
        else:
            a.loft('False leading shelf',0,[(xf+1077,109,115,112,s*450),
                (xf+1084,105,117,142,s*450),(xf+1108,104,116,144,s*450),
                (xf+1142,112,118,141,s*450)],.27,16,steps=5)
    # Narrow rolled lip at the outer edge. The panel takes a local step
    # inboard under the R26 radiator to expose the leading edge devices.
    d=29 if c.id=='audi' else 7 if c.id=='mclaren' else 0
    rows=[(xf+1190,96,112,4,s*753),
          (xf+1284,94,128,6,s*(750-d)),(-99,93,116,6,s*(741-d)),
          (525,90,112,6,s*725),(957,92,114,5,s*710),
          (1094,91,124,5,s*698)]
    a.loft('Floor edge',0,rows,.34,12,steps=6)
    # A thin, rolled section at the lower edge preserves the raised
    # silhouette. The flange runs into the pan at each end. There is a
    # real longitudinal opening through the centre, interrupted by ties.
    edge_skin=[]
    for i,(x,h,roof,r,z) in enumerate(rows):
        root=abs(z)-(35.,15.,11.,10.,18.,28.)[i]
        tip=abs(z)+r*.82
        span=tip-root
        profile=[(0,1.),(.055,-1.7),(.19,-3.55),(.44,-4.26),(.68,-4.1),
                 (.94,-2.8),(1.,-.43),(.96,2.84),(.71,5.82),(.49,5.74),
                 (.28,3.57),(.09,3.13),(.024,2.8)]
        edge_skin.append([(x,h+k,s*(root+t*span)) for t,k in profile])
    a.skin('Floor edge return',0,edge_skin,steps=6,around=2)
    clips={
        'mercedes':(-221,346,784), 'ferrari':(-257,218,714),
        'mclaren':(-131,331,783), 'redbull':(-272,35,389,792),
        'aston_martin':(-243,271,689), 'alpine':(-312,189,553,841),
        'williams':(-248,211,732), 'rb':(-155,295,649),
        'haas':(-241,237,776), 'audi':(-202,67,487,849),
        'cadillac':(-235,211,724),
    }[c.id]
    from geometry import sample
    import numpy as np
    edge=sample(a.pieces[-2])[0].mean(axis=1)
    for x in clips:
        z=abs(np.interp(x,edge[:,0],edge[:,2]))
        y=np.interp(x,edge[:,0],edge[:,1])
        # Separate titanium clips with a folded heel and a countersunk pin.
        # Keep each foot clear of the downwash lip above the flat floor.
        foot=min(694.,z-31.)
        a.loft('Floor rail clip',6,[(s*foot,95,106,7,x-6),
               (s*(foot+6),98,108,9,x-5),(s*(foot+12),104,112,8,x-3),
               (s*(z-12),108,y+13,6,x),(s*(z-4),y+3,y+11,6,x+3),
               (s*z,y-3,y+6,7,x+4)],.45,12,axis=2,steps=3,around=1)
        a.rod('Rail clip pin',7,(x-4,96,s*(foot+7)),(x-4,109,s*(foot+7)),4.05,3.47,n=12)
        a.rod('Rail clip recess',8,(x-4,108,s*(foot+7)),(x-4,109.45,s*(foot+7)),1.88,n=6)


def corner(a,c,s):
    _,_,_,_,count,shape,_,_,_,_=SCHEDULE[c.id]
    # Stepped laminate interrupted by actual through slots before the tyre.
    # Multiple leaves extend outside the cut-back main floor. Each narrow
    # root runs into the inboard web. Tabs only bridge the outboard ends.
    dog=shape=='B'
    diagonal=shape=='D'
    if shape=='L':
        a.loft('Tyre slot spine',0,[(1061,90,115,4,575*s),(1135,93,149,5,570*s),
            (1213,97,151,5,548*s),(1323,109,167,5,476*s)],.29,12,steps=6)
    for i in range(count):
        x=1110+186.*i/count
        length=186./count
        diag=41 if diagonal else -8 if dog else 8
        z=566-i*39
        h=96+i*7
        limit=702.-i*2.4
        a.loft('Tyre slot leaf',0,[(s*(z-24),h-4,h+7,length*.61,x+length*.35),
           (s*(z+16),h-3,h+8,length*.53,x+length*.4),
           (s*(limit-32),h,h+12,length*.46,x+length*.50+diag),
           (s*limit,h+8,h+18,length*.414,x+length*.55+diag)],.32,16,axis=2,steps=5)
        if shape=='L':
            a.loft('Slot upstand',0,[(h+1,x,x+length*.82,4.3,(z+31)*s),
                 (h+11,x+8,x+length*.84,3.8,(z+20)*s),
                 (h+29,x+11,x+length*.95,3.4,(z-4)*s),
                 (h+32,x+14,x+length*.92,2.8,(z-19)*s)],.28,12,axis=1,steps=5)
        if i:
            b=x+diag
            a.rod('Slot bridge',6,(b-18,h+2,674*s),(b+18,h+9,674*s),3.6,n=10)
            for d in (-14.,14.):
                a.rod('Slot rivet',7,(b+d,h-3,674*s),(b+d,h+9,674*s),3.28,n=10)
    # Split rear lip wraps around the crown of the corner.
    corner=36 if dog else 54 if diagonal else 25
    a.loft('Floor upturn',0,[(1275,98,113,83,575*s),(1299,99,124,104,582*s),
           (1353,113,142+corner*.55,134,564*s),(1391,146,156+corner,139,550*s),
           (1404,154+corner,167+corner,106,548*s)],.29,20,steps=5)
    if diagonal:
        a.loft('Corner swage',0,[(1235,100,109,4,614*s),(1328,105,151,6,580*s),
               (1381,122,185,5,549*s),(1397,168,212,3.5,544*s)],.4,12,steps=6)
    else:
        a.loft('Corner winglet',0,[(1301,132,142,47,545*s),(1326,146,161,118,563*s),
            (1369,173+corner,187+corner,131,568*s),(1391,191+corner,201+corner,114,569*s)],
            .28,16,steps=5)
        if dog:
            a.loft('Corner ear',0,[(1336,144,168,4,673*s),(1360,157,206,5,692*s),
                (1378,177,229,5,694*s),(1388,202,230,3.6,676*s)],.31,14,steps=10,around=3)

def _soffit(a):
    from geometry import sample
    pan=next(p for p in a.pieces if p.name=='Carbon floor')
    p=sample(pan)[0]
    # The first branch runs from the centre underneath the floor to
    # the outside curl. There are two y values at each (x,z).
    branch=p[:,:14*pan.data[2]]
    xs=p[:,0,0]
    def height(x,z):
        i=max(0,min(len(xs)-2,np.searchsorted(xs,x)-1))
        t=(x-xs[i])/(xs[i+1]-xs[i])
        contour=(1.-t)*branch[i]+t*branch[i+1]
        return np.interp(abs(z),contour[:,2],contour[:,1])
    return height


def _fence(a,roof,i,z,s):
    # Continuous radiused carbon flange, trimmed against the lower
    # surface of this car's diffuser. Especially important where the
    # Ferrari outer strake lands high on the step of the tunnel exit.
    rows=[]
    bent=12.+i*6.
    for x,low,width,k in ((1602,83,2.70,1.),(1628,77,3.62,.98),
            (1673,71,4.25,.924),(1726,69,4.43,.72),(1788,68,4.34,.53),
            (1856,68,4.17,.33),(1923,69,4.,.15),(1977,71,3.97,.048),
            (2004,72,3.91,.018),(2028,73,3.5,.004),(2044,74,2.75,0.)):
        centre=z-bent*k
        # The leading wall is shallow. Both toe radii and the upper
        # return contract there instead of folding over one another.
        clear=min(roof(x,centre+side*width*1.95) for side in (-1,0,1))
        low=min(low,clear-8.4)
        reach=min(1.,(clear-low)/25.)
        row=[]
        for side in (1.,-1.):
            pts=[]
            for u,k in ((.54,0.),(.91,.44),(.99,1.30),(1.,3.10)):
                pts.append((x,low+reach*k,s*(centre+width*side*u)))
            pts.append((x,low+(clear-low)*.455,s*(centre+width*side*1.012)))
            for u,d in ((1.035,-8.),(1.077,-4.57),(1.22,-2.54),
                        (1.57,-1.12),(1.88,-.15),(1.94,1.33),
                        (1.84,2.09),(1.26,2.34),(.74,2.48)):
                lateral=centre+width*side*u
                y=roof(x,lateral)+d*(reach if d<0. else 1.)
                pts.append((x,y,s*lateral))
            row+=pts if side>0 else pts[::-1]
        rows.append(row)
    a.skin('Diffuser fence',0,rows,steps=3,around=2)


def diffuser(a,c,s):
    *_,inner,outer,height,finish=SCHEDULE[c.id]
    # Aft wall and fences terminate at the same X station as the roof.
    # Light can reach the rising lower mould line between the fences.
    a.loft('Diffuser sidewall',0,[(1399,89,140,7,381*s),
           (1482,76,178,9,359*s),(1591,75,164,8,353*s),
           (1795,72,186,8,353*s),(1941,71,height-24,8,353*s),
           (2045,73,height+4,7,353*s)],.23,16,steps=6)
    roof=_soffit(a)
    for i,z in enumerate((inner,outer)):
        _fence(a,roof,i,z,s)
    k=352.
    if finish=='horn':
        a.pipe('Diffuser horn',0,[(1895,157,k*s),(1908,218,358*s),
               (1910,267,371*s),(1941,273,416*s),(1976,269,441*s),(1986,243,451*s)],
               8.,.69,n=12,steps=6)
    # Curled outboard scroll, distinct from the two inner strakes.
    a.loft('Floor winglet',0,[(1852,106,119,19,352*s),(1888,126,145,47,383*s),
           (1926,141,169,64,407*s),(1986,171,205,78,421*s),
           (2041,206,241,80,430*s),(2059,237,251,56,414*s)],.33,16,steps=5)
    a.loft('Diffuser return',0,[(1930,136,163,5,426*s),(1980,119,217,6,462*s),
           (2032,124,252,6,480*s),(2057,167,255,4,466*s)],.26,14,steps=10,around=3)
    if finish=='horn':
        for j in range(6):
            z=371.+j*18.
            a.loft('Serration',0,[(2034,221,237,9,z*s),(2054,230,249,11,z*s),
                (2073,248,253,1.41,z*s)],.37,10,steps=4)
    if finish in ('split','short','double'):
        reach=91 if finish=='short' else 144
        a.loft('Diffuser extension',0,[(2018,height-14,height-3,59,119*s),
               (2040,height-6,height+6,59,118*s),(2040+reach*.69,height+25,height+38,50,103*s),
               (2040+reach,height+50,height+58,38,101*s)],.36,16,steps=5)
    if finish in ('double','fin','horn'):
        for i in range(2 if finish=='double' else 1):
            y=284.+i*26.
            a.loft('Crash structure winglet',0,[(47*s,y-13,y+5,47,2116),
                   (76*s,y-8,y+7,64,2123),(165*s,y+5,y+18,44,2119),
                   (204*s,y+28,y+36,26,2128)],.29,14,axis=2,steps=10,around=3)
    if finish=='slat':
        a.loft('Deck tab',0,[(1968,181,199,26,340*s),(1994,209,227,59,379*s),
            (2043,249,265,63,379*s)],.31,14,steps=6)


def floor(a,c):
    a.group=7
    pan(a,c)
    plank(a,c)
    for sign in (-1,1):
        foot(a,c,sign)
        corner(a,c,sign)
        diffuser(a,c,sign)
