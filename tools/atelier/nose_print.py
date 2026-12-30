"""Top printing plates. Forward datum for each car is its own nose cap.

Distances increase aft in millimetres. Stroke heights are larger than in
the side elevations to compensate for the highly inclined nose surface.
"""
from PIL import Image
from print_frame import Board, K, W
from track_setup import PROFILES
from forebody_marks import transfer,vast


def merc(b,c):
    b.box(K,0,1300,748,3100)
    for s in (1,-1):
        b.poly(c.trim,(s*79,51),(s*116,414),(s*148,1004),(s*179,1376),
               (s*251,1782),(s*291,1974),(s*204,1884),(s*111,1465),(s*85,618))
        b.poly('efefe9',(s*76,78),(s*88,227),(s*114,681),(s*142,1261),
               (s*207,1724),(s*135,1570))
    b.box(c.base,0,206,167,403,72)
    b.poly(c.base,(-78,83),(-104,493),(-117,959),(-151,1385),(-198,1734),(-261,1926),
           (-86,1984),(86,1984),(261,1926),(198,1734),(151,1385),(117,959),(104,493),(78,83))
    b.poly('e4e4df',(-255,1968),(-80,1931),(80,1931),(255,1968),(121,1892),(-121,1892))
    b.oval('586270',0,159,126,174)
    b.art('benz',0,159,130,184,'e2e6eb',edge='252930',stroke=1.7)
    b.box('151721',0,371,29,31,3)
    b.oval('c8fa3c',0,371,22,24)
    b.oval('151721',0,371,8.6,9.2)
    b.art('sap',0,314,114,61,'050506')
    b.art('akkodis',0,414,137,40,'050506')
    b.art('pirelli',0,504,136,45,'050506')
    b.art('ineos',0,619,152,61,'050506')
    b.art('crowdword',0,727,155,24,'050506')
    b.art('falcon',0,793,79,89,'171920')
    b.art('petronas',0,1087,175,229)
    # Outline and separate dark keyline, visible on the 63 test car.
    b.text(str(c.number),0,1483,204,174,c.base,'bi',0,'162528',9)
    b.art('petronastext',0,1776,188,33,'12191d')
    b.art('syntium',0,1721,197,51,'12191d')
    b.art('benz',0,1912,70,82,K)


def ferrari(b,c):
    # Upper centreline back-projections, Bahrain car 44. The tricolour
    # rectangle has a different aspect ratio from the lateral shield.
    b.art('cavallino',0,49,33,55)
    b.art('uc',0,343,91,63,None,angle=0,edge=W,stroke=3.2)
    b.art('unicredit',0,249,182,50,K,0,W,4)
    b.art('genesys',10,438,160,36,W)
    # Three separate strokes at the head of the Genesys signature.
    for k in range(3):
        b.line(W,5.9,(-92+k*8,448-k*4),(-92+k*8,437-k*4))
    b.art('pirelli',0,533,194,52,W)
    b.art('whoop',0,622,194,43,W)
    b.art('bingx',0,707,193,54,W)
    b.art('ibm',0,804,211,81,W)
    b.art('shell',0,976,219,178,edge=W,stroke=4.6)
    if str(c.number)=='44':
        # Wedge terminals, open stems and negative counters on the 44.
        for x in (-65,65):
            def mark(col,points):
                b.poly(col,*((x+u+.254*v,1245+v)for u,v in points))
            mark(W,[(-75,-35),(-75,1),(1,91),(49,91),(49,5),
                    (70,5),(70,-35),(49,-35),(49,-89),(5,-89),(5,-35)])
            mark(c.base,[(-26,5),(5,5),(5,45)])
    else:
        b.number(c,0,1245,263,186,W,c.base,angle=0)
    b.art('zyn',0,1438,286,107,W)
    b.art('bitdefender',0,1560,306,56,W)


def mclaren(b,c):
    # Crown and side use one dart in millimetres, centred on x=-2416.
    edge=[(z,376+.104*abs(z)+.00349*z*z) for z in range(-308,309,4)]
    b.poly(K,(-308,-300),*edge,(308,-300))
    b.art('speedmark',0,68,66,52,c.base)
    b.badge('gemini',0,222,102,125)
    b.art('pirelli',0,458,139,47,K)
    b.art('dewalt',0,568,139,58,K)
    b.art('rubrik',0,707,154,58,K)
    b.art('cisco',0,842,132,116,K)
    b.art('deloitte',0,953,161,53,K)
    b.art('dell',0,1054,179,84,K)
    b.number(c,0,1302,134,179,K,c.base)
    b.art('mastercard',0,1781,223,162)
    b.art('mclaren',0,1939,274,84,K)
    b.art('speedmark',0,2127,187,86,K)


def bulls(b,c):
    from flanks import ox
    small=c.id=='rb'
    b.box('f8f7f1' if small else '111a37',0,1196,664,3100)
    # Let the sides of the sun meet the two cheek prints. The long axis
    # of the animal follows the nose, with only the shoulder on top.
    sun='ffbe12' if small else 'ffcc16'
    b.box(sun,0,218,402,580,54)
    b.oval(sun,0,506 if small else 472,219,261 if small else 240)
    if small:
        # Twin convex arcs on the carbon skin of the smaller oval inlet.
        def bow(z):
            t=max(0.,1.-.0001108*z*z)
            return 76.+104.*(1.-t)*t
        b.poly(K,(-304,-250),*((z,bow(z))for z in range(-304,305,2)),(304,-250))
        b.art('rb',0,37,39,57,W)
    for s in (-1,1):
        # Only the RB22 crosses the lower shoulder. The upright car has
        # a longer drop behind the Mobil plate than the sister livery.
        b.place(ox(small),s*(136 if small else 153),586 if small else 600,
                360 if small else 380,175 if small else 200,
                (78 if small else 81)*s,mirror=s>0)
    if small:
        b.art('fordblue',0,146,105,68)
    else:
        # The lid seal from track_access spans 143–283 mm and ±54 mm.
        # Its real adjuster is 193.25 mm aft and 17 mm off centre.
        # Ink goes on the free land behind it. No simulated second seat.
        from press import source
        mark=source('fordblue',None).copy()
        alpha=mark.getchannel('A')
        ys=[k for k in range(mark.height)if alpha.crop((0,k,mark.width,k+1)).getextrema()[1]>127]
        gap=max(zip(ys,ys[1:]),key=lambda q:q[1]-q[0])
        assert gap[1]-gap[0]>1
        cut=(gap[0]+gap[1])//2
        tail=Image.new('RGBA',(mark.width,mark.height-cut),'#bb2230')
        tail.putalpha(alpha.crop((0,cut,mark.width,mark.height)))
        mark.paste(tail,(0,cut))
        b.place(mark,0,241,88,51)
        b.oval('fff9de',0,57,72,34)
        b.oval('0b1631',0,57,69,31)
        b.art('redbull',0,62,51,12)
        b.text('RACING',0,50,42,6,W,'b')
    if small:
        # The oblique car carries the campaign version of this station.
        b.line(K,4,(-49,741),(-49,661),(49,661),(49,741),(-49,741))
        b.text('RAISE',0,719,86,29,K,'blk')
        b.text('IT UP',0,683,84,29,K,'blk')
        b.art('pirelli',0,790,152,42,K)
        b.art('octave',0,864,165,42,K)
        b.art('dynatrace',0,935,171,43,K)
        b.art('cashapp',0,1000,178,44)
        b.art('visa',0,1058,201,58,'10275c')
        b.number(c,0,1221,216,154,'112663',W)
        b.art('rb',0,1933,158,159,K)
    else:
        # No. 3, Bahrain oblique + frontal car. Use the overhead view
        # for registration. No. 6 has a different race number and stack.
        for y,key,w,h in [(624,'mobil1',136,35),(666,'pirelli',124,32),(708,'neat',116,34),
                          (744,'carlyle',121,20),(781,'mauijim',127,41),(826,'avatrade',118,42),
                          (870,'att',119,37),(911,'gate',110,35),(953,'visa',110,36)]:
            b.art(key,0,y,w,h,W)
        b.oval(W,0,1284,226,269,5.3)
        if str(c.number)=='3':
            # Squared returns on all three horizontal strokes.
            shape=[(-69,83),(69,83),(69,-83),(-69,-83),(-69,-49),
                   (25,-49),(25,-15),(-47,-15),(-47,15),(25,15),(25,49),(-69,49)]
            b.poly('df1130',*((z,1284+y)for z,y in shape),edge=W,weight=9.)
        else:b.number(c,0,1284,139,171,'ce132b',W)
        # The stored impression supplies the white border and letters.
        # Print both colour fields underneath that single keyline.
        b.box('007657',0,1670,161,62)
        b.poly('d81d30',(-80,1641),(80,1641),(80,1599),(0,1550),(-80,1599))
        b.art('tag',0,1625,167,157,W)
        b.art('oracle',0,1794,218,46,W)
        b.art('redpair',0,1973,263,195)


def aston(b,c):
    b.box(K,0,-21,655,235)
    b.art('coreweaveicon',0,34,69,49,W)
    for s in (-1,1):
        b.line(c.trim,15,(s*110,65),(s*131,418),(s*138,873),(s*173,1419),(s*260,1854))
    b.art('wings',0,133,140,44,W)
    b.art('valvoline',0,184,151,23,W)
    b.art('valvolineicon',0,248,123,62,edge=W,stroke=2.7)
    b.art('pirelli',0,359,151,38,W)
    b.art('netapp',0,440,159,39,W)
    b.art('xerox',0,526,167,52,W)
    b.art('nexgenword',0,620,168,45,W)
    b.art('nexgenlogo',0,685,44,49,W)
    b.art('honda',0,1008,144,42,W)
    b.art('hondaicon',0,1084,121,81,W)
    b.number(c,0,1228,202,124,c.trim,c.base)
    b.art('maaden',0,1420,171,38,W)
    b.art('maadenicon',0,1477,58,55,W)
    b.art('cognizant',0,1786,224,56,W)


def alpine(b,c,*,prior_lip=False):
    if prior_lip:
        # Replay the originally measured mirror and rear-endplate plates.
        b.box('1a428d',0,57,651,401)
        b.box(K,0,7,648,119)
        b.box(c.second,0,951,211,1210,92)
        b.poly(c.second,(-98,504),(-118,756),(-133,1018),(-172,1372),(-231,1659),(-308,1971),
               (-308,2672),(308,2672),(308,1971),(231,1659),(172,1372),(133,1018),(118,756),(98,504))
        b.art('alpine',0,207,109,86,W)
    else:
        # The blue pad turns into the dark nose collar on the 3D surface.
        # The pink deck has a much longer return in plan than a circular
        # corner. The two ellipses share their aft tangent with the rails.
        b.box('2873bd',0,75,650,406)
        # Fade the blue into the darker flank before drawing the keyline.
        # No crosswise seam should be visible outside the tapered pink pad.
        flank=bytes.fromhex(c.base)
        for y in range(266,515):
            u=(y-266)/248.
            t=u*u*(3.-2.*u)
            colour=tuple(round(a+(end-a)*t) for a,end in zip((40,115,189),flank,strict=True))
            b.line(colour,1.25,(-320,y),(320,y))
        b.box(K,0,7,648,119)
        b.oval('191b25',0,520,207,409)
        b.oval(c.second,0,520,196,392)
        b.poly(c.second,(-98,519),(-118,756),(-133,1018),(-172,1372),(-231,1659),(-308,1971),
               (-308,2672),(308,2672),(308,1971),(231,1659),(172,1372),(133,1018),(118,756),(98,519))
        b.art('alpine',0,199,115,82,W)
    if prior_lip:
        b.art('eni',0,441,137,79,K)
        b.art('msc',0,544,149,72,K)
        b.art('pirelli',0,651,154,48,K)
        b.art('arcticwolf',0,771,132,91,K)
        b.art('bwt',0,908,183,99,'05214d',0,W,4)
        b.art('bwtdrop',0,1026,63,111,'05214d',0,W,4)
        b.number(c,0,1479,243,254,'121747',c.second)
        b.art('eniicon',0,1746,131,137,K)
        b.art('alpineword',0,1943,271,51,K)
        return
    b.art('eni',0,439,134,72,K)
    b.art('msc',0,513,144,58,K)
    b.art('pirelli',0,583,146,41,K)
    b.art('arcticwolf',0,664,125,77,K)
    b.art('bwt',0,775,174,91,'05214d',0,W,4)
    b.art('bwtdrop',0,875,59,92,'05214d',0,W,4)
    b.number(c,0,1310,221,181,'121747',c.second)
    b.art('eniicon',0,1524,118,128,K)
    b.art('alpineword',0,1763,262,49,K)


def williams(b,c):
    from math import pi,cos,sin
    # The pinline rolls over the shoulder. The first 68 mm use a large
    # fillet tangent to the straight return along the outer edge. The
    # forward and aft tangents share the same derivative at the tangent.
    for s in (-1,1):
        for r,colour,width in ((60.9,'f7f5ee',1.95),(58.,'d32836',4.1)):
            path=[(s*(34+r*sin(pi*i/72)),70.1-r*cos(pi*i/72)) for i in range(37)]
            path.extend((s*(34+r+(.038*t*t/(90+t))),70.1+t)for t in range(10,1081,10))
            b.line(colour,width,(0,70.1-r),*path,(s*(96+r),1512))
    b.art('w',0,89,61,31,W)
    b.art('pirelli',0,214,134,36,W)
    vast(b,380)
    b.art('brillio',0,518,133,53,W)
    b.art('betway',0,676,111,31,W)
    b.art('scores',0,640,111,24,W)
    b.art('komatsu',0,798,165,51,W)
    b.art('gulf',0,938,150,167)
    b.art('bny',0,1280,191,57,W)
    b.number(c,0,1493,219,208,W,c.base)
    b.art('barclays',0,1731,246,73,W)
    b.art('atlassian',0,2001,117,130,W)


def haas(b,c):
    from math import pi,cos,sin
    b.box(K,0,-119,400,168)
    for s in (-1,1):
        curve=[(s*(38+49*sin(pi*i/32)),13-49*cos(pi*i/32)) for i in range(17)]
        b.line('be0615',17,(0,-36),*curve,(s*96,510),(s*105,992))
    for s in (-1,1):
        b.line(c.trim,15,(s*128,1052),(s*169,1438),(s*249,1816))
    # VF-26, car 31, Bahrain. The Brazilian wet frame has the same
    # light-blue and red mark under CommScope. The old red bank mark
    # and the generic red TGR panel did not belong to these two frames.
    b.art('h',0,72,47,49,c.trim)
    b.art('playngocolour',0,137,114,49)
    b.art('commscope',0,202,117,31)
    b.art('pirelli',0,250,121,32,K)
    # Socket centre is 291 mm from the nose, between these two prints.
    b.art('mphasis',0,340,127,54)
    b.art('orion',0,407,133,58)
    b.art('chicago',0,481,141,56)
    b.art('zoomex',0,552,142,39,K)
    b.art('icstack',0,642,132,86)
    b.box(c.trim,0,778,147,125)
    b.art('h',0,801,87,59,W)
    b.art('haas',0,738,125,36,W)
    # Thirteen stripes with a staggered 50-star canton. The hoist is
    # on the driver's right, on the viewer's left when facing the car.
    b.box(W,0,926,161,85)
    for i in range(0,13,2):b.box('bd1930',0,966-6.6*i,161,3.45)
    b.box('173361',-48,947,65,46)
    for j in range(9):
        for k in range(6-j%2):b.oval(W,-74.75+5.35*(2*k+j%2),965.6-4.65*j,2.2,2.4)
    b.art('tgr',0,1251,168,56)
    b.number(c,0,1490,224,181,'161923',W)
    # Viewed from above, the trim folds under the flat dark arming panel.
    # The two vertices ahead of the monocoque share the same red border.
    for pigment,w,s in ((c.trim,0,0),('191c25',-27,47)):
        lip=[(0,1619+s),(91+w*.5,1624+s),(126+w,1642+s),
             (211+w,1936+s*.35),(248+w,2172)]
        b.poly(pigment,*lip,*[(-x,y)for x,y in lip[:0:-1]])


def audi(b,c):
    # Develop the four rings over the cap. The shoulders roll away on
    # both sides of the intake. Their extra travel is significant even
    # within the width of this transfer. Work at plate resolution.
    stamp=Board(156,132,aa=b.aa)
    stamp.art('rings',0,0,143,41,c.trim,edge=c.trim,stroke=1.03)
    a=b.aa
    def developed(px):
        d=(px/a-78.)/71.5
        travel=35.45*d*d+9.5*d**4
        scale=1.+.395*d*d+.058*d**6
        centre=66.-travel
        return a*(66.-centre/scale),a*(66.+(132.-centre)/scale)
    mesh=[]
    for i in range(0,156*a,a):
        j=i+a
        lo,hi=developed(i)
        left,right=developed(j)
        mesh.append(((i,0,j,132*a),(i,lo,i,hi,j,right,j,left)))
    patch=stamp.canvas.transform(stamp.canvas.size,Image.Transform.MESH,
                                 mesh,resample=Image.Resampling.BICUBIC)
    # Reserve a plain metallic texel at the print cutline. Extending a
    # partially covered pixel here would drag a line onto the rolled lip.
    u,v=b.at(0,55.4)
    b.canvas.alpha_composite(patch,(u-78*a,v-66*a))
    b.art('revolutr',0,199,91,126,K,edge='d3d5d7',stroke=1.32)
    b.art('libertex',0,385,148,46,K)
    b.art('visit',0,724,159,128,K)
    b.art('pirelli',0,875,169,45,K)
    b.art('perk',0,1235,161,62,K)
    for s in (-1,1):
        b.art('elevenlabs',s*128,922,366,36,W,-90*s)
    b.number(c,0,1037,192,159,c.trim,c.base)
    b.art('adidas',0,1413,132,77,'171b23')
    b.art('rings',0,1916,156,79,K)


def cadillac(b,c):
    b.box(c.second,0,1340,634,3000)
    b.box(c.base,0,724,209,1454,77)
    b.poly(c.base,(-101,227),(-119,624),(-143,1132),(-203,1664),(68,1457),
           (114,789),(104,424),(101,227))
    # The white spine rolls through a long smoked fade into graphite.
    # The Tommy patch stays legible over the transition on both cars.
    for j in range(680,1721):
        t=min(1.,(j-680)/629.)
        v=t*t*(3.-2.*t)
        col=tuple(round(a+(d-a)*v)for a,d in zip(bytes.fromhex(c.base),(24,28,37)))
        port=116.+(j-680)*.096
        starboard=116.+(j-680)*.036
        b.line(col,1.45,(-port,j),(starboard,j))
    b.art('cadillac',0,83,118,60,K)
    b.art('tenneco',0,188,127,39,K)
    b.place(transfer('gainbridge','16151b'),0,319,149,31)
    b.art('pirelli',0,423,143,45,K)
    b.art('twg',0,542,160,62)
    b.art('tommy',0,1042,184,118)
    b.number(c,0,1498,211,211,W,K)
    b.art('cadillac',0,1971,152,92,W)


def nose(c,*,prior_lip=False):
    datum=PROFILES[c.id].nose[0]-c.front
    b=Board(608,2560,c.base,ox=304,oy=datum-420,aa=3)
    paint={'mercedes':merc,'ferrari':ferrari,'mclaren':mclaren,'redbull':bulls,
     'aston_martin':aston,'alpine':alpine,'williams':williams,'rb':bulls,
     'haas':haas,'audi':audi,'cadillac':cadillac}[c.id]
    if prior_lip:
        if c.id!='alpine':
            raise ValueError('Lip revision applies only to A526')
        paint(b,c,prior_lip=True)
    else:
        paint(b,c)
    return b.finish().transpose(Image.Transpose.ROTATE_270)
