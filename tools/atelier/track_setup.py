"""Authored station choices for the Bahrain-inspired bodywork.

All values are estimated millimetres in model space. Near/far wheels fix a view,
never stretch the two axles to force the body to match the lens. Corrections for
foreshortening depend on each feature's own lateral offset from the centre plane.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    # Front overhang to nose end, end centre, shoulder heights 818 and
    # 547 mm forward of axle, over the axle and in front of the cockpit.
    nose: tuple[int,int,int,int,int,int]
    # Halo mount, front bow, centre height. Mirror centre x and y.
    cockpit: tuple[int,int,int,int,int]
    # Roll hoop inlet, crown, action camera x, shoulder and spine stations.
    intake: tuple[int,int,int]
    fin: tuple[int,int,int,int,int]
    # Rear leading corner, swept tail, hanger, upper edge, lower edge and taper.
    wing: tuple[int,int,int,int,int,int]


PROFILES={
    'mercedes': Profile((1241,200,357,445,548,646),(-914,-555,841,-577,709),
            (134,976,276),(972,897,842,1552,826),(1847,2433,2258,911,286,97)),
    'ferrari': Profile((1214,195,372,462,547,666),(-911,-557,842,-572,726),
            (132,979,281),(987,918,865,1586,833),(1822,2438,2217,919,328,4)),
    'mclaren': Profile((1247,212,466,530,604,666),(-881,-565,846,-527,736),
            (168,994,302),(1005,939,881,1572,864),(1925,2431,2210,937,327,24)),
    'redbull': Profile((1197,207,367,461,578,658),(-966,-624,851,-632,720),
            (53,986,213),(993,939,892,1578,856),(1824,2421,2214,928,352,74)),
    'aston_martin': Profile((1244,218,397,495,587,659),(-986,-674,865,-632,745),
            (43,1007,187),(1014,942,901,1509,889),(1909,2360,2157,953,354,37)),
    'alpine': Profile((1241,169,327,394,509,620),(-917,-583,834,-573,708),
            (129,969,254),(961,883,836,1559,819),(1857,2425,2236,897,277,44)),
    'williams': Profile((1209,199,365,449,565,656),(-937,-618,849,-554,737),
            (70,989,213),(992,922,883,1497,874),(1908,2320,2158,943,366,20)),
    'rb': Profile((1198,204,376,465,567,677),(-930,-591,854,-637,727),
            (100,1001,241),(1000,936,880,1593,851),(1835,2437,2216,933,339,62)),
    'haas': Profile((1245,218,384,466,562,664),(-919,-585,844,-597,710),
            (106,978,254),(976,897,849,1561,830),(1850,2443,2212,904,320,10)),
    'audi': Profile((1246,212,387,493,584,670),(-955,-636,862,-615,736),
            (86,992,219),(995,925,873,1539,861),(1865,2430,2216,926,336,99)),
    'cadillac': Profile((1244,214,394,491,571,668),(-894,-521,853,-510,725),
            (163,988,303),(998,932,888,1594,853),(1927,2442,2219,925,291,18))
}


# Additional mirror span relative to the structural root of the stalk.
# The width of the reflecting glass is constant. Station offsets give a
# different gap to the tyre and different rail lengths in each assembly.
MIRROR_REACH={
    'mercedes': 30, 'ferrari': 54, 'mclaren': 53, 'redbull': 52,
    'aston_martin': 49, 'alpine': 42, 'williams': 49, 'rb': 44,
    'haas': 54, 'audi': 50, 'cadillac': 45
}


# Inlet stations from the additional front, three-quarter and overhead views.
# Opposite sides of a single car share the same cooling hardware.
DUCTS={
    'mercedes':     (-568,233,666,488,611,94),
    'ferrari':      (-549,250,663,396,628,-52),
    'mclaren':      (-458,267,609,451,628,-59),
    'redbull':      (-456,255,635,439,596,75),
    'aston_martin': (-599,268,643,457,616,126),
    'alpine':       (-596,264,667,422,592,12),
    'williams':     (-558,242,682,396,646,61),
    'rb':           (-536,258,648,433,621,21),
    'haas':         (-555,268,651,432,602,-6),
    'audi':         (-570,265,438,276,622,-48),
    'cadillac':     (-570,242,673,457,601,34)
}

# The launch/test livery family. A number selects a single entry from the
# pair of cars; the photograph may show the other driver or a test roundel.
COLOURS={
    'mercedes':     ('c6c7c8','0c0c0f','00d1ba',2,81),
    'ferrari':      ('df0a16','faf8f5','ffcb1f',2,77),
    'mclaren':      ('ff6600','131316','f7f7f8',1,61),
    'redbull':      ('122e7e','0c1536','e80635',2,82),
    'aston_martin': ('005950','03272b','c9f325',2,78),
    'alpine':       ('0c429a','ef7db2','eeeeff',2,76),
    'williams':     ('1645d9','0b1730','29adf6',2,77),
    'rb':           ('f3f3f1','1f36ad','ee1839',3,72),
    'haas':         ('f2f2f1','191b21','cf0128',3,72),
    'audi':         ('b2b3b6','121217','fa101c',2,78),
    'cadillac':     ('edece9','111115','a1a2a5',3,76)
}


# Race numbers are tied to a selected entry; the comparison pages also
# include photographs of the second car. The launch and test liveries changed.
LIVERIES={
    'mercedes':     ('63','银箭 · 曜黑银翼'),
    'ferrari':      ('44','跃马 · 猩红白肩'),
    'mclaren':      ('1','木瓜橙 · 虹彩轮圈'),
    'redbull':      ('3','跃牛 · 电光蓝'),
    'aston_martin': ('14','英伦绿 · 荧光黄'),
    'alpine':       ('43','阿尔卑斯蓝 · 冰粉'),
    'williams':     ('55','钴蓝 · 铜色进气口'),
    'rb':           ('41','瓷白 · 靛蓝侧箱'),
    'haas':         ('31','竞速白 · 红黑斜纹'),
    'audi':         ('27','钛银 · 熔岩红'),
    'cadillac':     ('11','曜石黑 · 珍珠白')
}


def circuit(car):
    from dataclasses import replace
    base,second,accent,finish,gloss=COLOURS[car.id]
    shoulders=list(car.shoulders)
    if car.id=='mercedes':
        shoulders[:3]=[(708,294,618,127,13),(711,141,626,147,21),(656,132,557,128,29)]
    elif car.id=='alpine':
        shoulders[:3]=[(716,219,595,98,32),(732,103,593,96,58),(710,92,532,78,67)]
    elif car.id=='haas':
        shoulders[:4]=[(678,201,626,73,21),(705,104,591,80,46),
                       (687,96,497,108,43),(589,81,423,69,53)]
    elif car.id=='rb':
        shoulders[:3]=[(694,237,631,107,21),(677,132,591,108,46),(602,104,487,98,38)]
    elif car.id=='redbull':
        shoulders[:3]=[(667,282,646,114,27),(645,131,631,122,48),(551,100,564,96,54)]
    elif car.id=='cadillac':
        shoulders[:3]=[(709,211,631,102,4),(714,113,599,83,11),(655,92,471,117,16)]
    elif car.id=='williams':
        shoulders[:3]=[(709,212,653,81,12),(707,105,650,89,24),(692,87,589,79,21)]
    elif car.id=='mclaren':
        shoulders[:2]=[(674,267,656,123,28),(687,119,634,114,33)]
    elif car.id=='aston_martin':
        shoulders[0]=(681,315,647,151,15)
    elif car.id=='audi':
        shoulders[0]=(545,151,647,85,11)
    number,special=LIVERIES[car.id]
    return replace(car,number=number,special=special,inlet=DUCTS[car.id],shoulders=tuple(shoulders),
                   base=base,second=second,trim=accent,finish=finish,gloss=gloss)
