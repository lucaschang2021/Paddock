"""Top printing plates. Forward datum for each car is its own nose cap.

Distances increase aft in millimetres. Stroke heights are larger than in
the side elevations to compensate for the highly inclined nose surface.
"""
from PIL import Image
from print_frame import Board, K, W
from track_setup import PROFILES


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
    b.art('benz',0,153,131,185,'17191c',edge='f3f3f2',stroke=1.65)
    b.art('sap',0,342,114,73,'050506')
    b.art('akkodis',0,459,137,44,'050506')
    b.art('pirelli',0,565,134,49,'050506')
    b.art('ineos',0,686,148,53,'050506')
    b.art('crowdstrike',0,864,155,82,'050506')
    b.art('petronas',0,1467,177,269)
    b.number(c,0,1737,190,209,'055147',c.base,angle=0)
    b.art('benz',0,1912,70,82,K)


def ferrari(b,c):
    red=c.base
    for s in (-1,1):
        b.line(W,4,(s*72,94),(s*113,672),(s*132,1218),(s*198,1673))
        b.line('039358',4,(s*76,94),(s*117,672),(s*136,1218),(s*201,1673))
    b.art('shield',0,101,38,73)
    b.art('uc',0,435,65,87,None,angle=0,edge=W,stroke=3)
    b.art('unicredit',0,339,146,54,K,0,W,3)
    b.art('genesys',0,608,146,41,W)
    b.art('pirelli',0,729,158,49,W)
    b.art('whoop',0,846,173,51,W)
    b.art('bingx',0,948,142,66,W)
    b.art('ibm',0,1058,169,75,W)
    b.art('shell',0,1248,204,246)
    b.number(c,0,1533,244,263,W,red,angle=0)
    b.art('zyn',0,1758,201,94,W)
    b.art('bitdefender',0,1913,286,54,W)
    b.art('puma',0,2053,125,105,W)


def mclaren(b,c):
    b.box(K,0,141,620,449)
    b.poly(K,(-194,711),(-89,399),(86,399),(194,703),(193,274),(-193,274))
    b.art('speedmark',0,106,85,84,c.base)
    b.badge('gemini',0,297,98,144)
    b.art('pirelli',0,494,139,49,K)
    b.art('dewalt',0,663,129,62,K)
    b.art('rubrik',0,785,151,61,K)
    b.art('cisco',0,912,116,116,K)
    b.art('deloitte',0,1061,153,57,K)
    b.art('dell',0,1240,177,96,K)
    b.number(c,0,1507,144,286,K,c.base)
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
    b.oval(sun,0,506 if small else 532,219,261)
    if small:
        b.box(K,0,39,597,164)
        b.art('rb',0,83,27,43,W)
    for s in (-1,1):
        b.place(ox(small),s*(136 if small else 125),586 if small else 627,
                360 if small else 395,175 if small else 168,
                (78 if small else 81)*s,mirror=s>0)
    b.art('fordblue',0,175 if small else 236,88,67 if small else 55)
    if not small:
        # RB22 Bahrain and the top photograph agree on the oval, the
        # white keyline and two ink colours. The small type is inferred.
        b.oval('fff9de',0,80,77,37)
        b.oval('0b1631',0,80,72,33)
        b.art('redbull',0,85,47,12)
        b.text('RACING',0,74,42,6,W,'b')
    if small:
        # The oblique car carries the campaign version of this station.
        b.line(K,4,(-49,785),(-49,695),(49,695),(49,785),(-49,785))
        b.text('RAISE',0,759,86,31,K,'blk')
        b.text('IT UP',0,720,84,31,K,'blk')
        b.art('pirelli',0,859,159,54,K)
        b.art('octave',0,966,172,55,K)
        b.art('dynatrace',0,1086,177,57,K)
        b.art('cashapp',0,1216,188,69)
        b.art('visa',0,1379,219,107,'10275c')
        b.number(c,0,1626,224,261,'112663',W)
        b.art('rb',0,1933,158,159,K)
    else:
        for x,key,w,h in [(761,'mobil1',145,48),(854,'pirelli',131,46),(945,'password',145,47),
                          (1049,'att',133,57),(1166,'gate',125,57),(1277,'oracle',192,46)]:
            b.art(key,0,x,w,h,W)
        b.number(c,0,1537,180,260,'ce132b',W)
        b.art('redpair',0,1873,249,199)


def aston(b,c):
    b.box(K,0,-21,655,235)
    b.art('coreweaveicon',0,34,69,49,W)
    for s in (-1,1):
        b.line(c.trim,15,(s*110,65),(s*131,418),(s*138,873),(s*173,1419),(s*260,1854))
    b.art('wings',0,201,149,98,W)
    b.art('valvoline',0,354,157,33,W)
    b.art('valvolineicon',0,461,135,108)
    b.art('pirelli',0,600,145,51,W)
    b.art('netapp',0,716,163,54,W)
    b.art('xerox',0,829,161,58,W)
    b.art('nexgenword',0,976,163,43,W)
    b.art('nexgenlogo',0,1084,68,110,W)
    b.art('honda',0,1241,174,42,W)
    b.art('hondaicon',0,1347,113,79,W)
    b.number(c,0,1570,241,224,c.trim,c.base)
    b.art('aston',0,1913,297,53,W)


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
        b.art('alpine',0,216,120,87,W)
    b.art('eni',0,441,137,79,K)
    b.art('msc',0,544,149,72,K)
    b.art('pirelli',0,651,154,48,K)
    b.art('arcticwolf',0,771,132,91,K)
    b.art('bwt',0,908,183,99,'05214d',0,W,4)
    b.art('bwtdrop',0,1026,63,111,'05214d',0,W,4)
    b.number(c,0,1479,243,254,'121747',c.second)
    b.art('eniicon',0,1746,131,137,K)
    b.art('alpineword',0,1943,271,51,K)


def williams(b,c):
    for s in (-1,1):
        b.line(c.trim,9,(s*86,54),(s*105,416),(s*118,733),(s*128,1138),(s*174,1512),(s*226,1835))
        b.line('ed5526',8,(0,23),(s*57,24),(s*82,55),(s*106,453))
    b.art('w',0,95,53,72,W)
    b.art('pirelli',0,264,128,48,W)
    b.art('vast',0,472,148,102,W)
    b.art('brillio',0,649,132,57,W)
    b.art('wilkinson',0,795,131,98,W)
    b.art('komatsu',0,978,172,53,W)
    b.art('gulf',0,1197,151,206)
    b.art('bny',0,1398,193,65,W)
    b.number(c,0,1596,231,213,W,c.base)
    b.art('barclays',0,1814,241,73,W)
    b.art('atlassian',0,2001,117,130,W)


def haas(b,c):
    b.box(c.trim,0,-23,400,123)
    for s in (-1,1):
        b.line(c.trim,15,(s*128,1052),(s*169,1438),(s*249,1816))
    b.art('h',0,115,61,67,c.trim)
    b.art('bradesco',0,264,125,59,c.trim)
    b.art('pirelli',0,415,126,44,K)
    b.art('zoomex',0,523,139,45,K)
    b.art('orion',0,644,125,69)
    b.art('playngocolour',0,795,141,61)
    b.art('tgr',0,924,161,59)
    b.box(c.trim,0,1158,142,281)
    b.art('h',0,1082,79,91,W)
    b.art('haas',0,1218,122,61,W)
    b.number(c,0,1544,215,225,K,W)
    b.art('haas',0,1836,231,91,c.trim)


def audi(b,c):
    b.art('rings',0,112,136,56,c.trim)
    b.art('revolutr',0,304,88,142,K,edge=W,stroke=3)
    b.art('libertex',0,538,144,49,K)
    b.art('visit',0,776,151,146,K)
    b.art('pirelli',0,989,172,47,K)
    b.art('perk',0,1192,142,94,K)
    for s in (-1,1):
        b.art('elevenlabs',s*128,922,366,36,W,-90*s)
    b.number(c,0,1594,214,212,c.trim,c.base)
    b.art('rings',0,1916,156,79,K)


def cadillac(b,c):
    b.box(c.second,0,1340,634,3000)
    b.box(c.base,0,724,209,1454,77)
    b.poly(c.base,(-101,227),(-119,624),(-143,1132),(-203,1664),(68,1457),
           (114,789),(104,424),(101,227))
    b.art('cadillac',0,124,135,71,K)
    b.art('tenneco',0,338,133,46,K)
    b.art('core',0,521,157,39,K)
    b.art('pirelli',0,717,153,53,K)
    b.art('twg',0,902,168,67)
    b.art('tommy',0,1329,176,103)
    b.number(c,0,1707,198,215,W,K)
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
