"""Editable three-dimensional Suzuka pit frontage for the MCL40 road view.

Use garage(stage, pigment, packed) in place of track_weather.garage. Only
PitSigns.png is mapped. All service gear, building levels and seats are
geometry. No photographic billboards, portraits or race-car substitutes.
The underlying prop layout can be checked without importing Blender.
"""
from math import cos, sin, radians, tau, sqrt, pi
from pathlib import Path
from random import Random

# Metres in the garage's own frame. U follows the sill towards the Mercedes
# bays, V runs into the building, Z is vertical. The angle follows the two
# long edges of the photographed lintel, independent of the car heading.
YAW = radians(-14.5)
C, S = cos(YAW), sin(YAW)


def world(u, v, z):
    return C*u - S*v, 25.0 + S*u + C*v, z


def cross(a, b):
    x, y, z = a
    i, j, k = b
    return y*k - z*j, z*i - x*k, x*j - y*i


def unit(a):
    inv = 1. / sqrt(sum(x*x for x in a))
    return tuple(x*inv for x in a)


class Furniture:
    """Batch by material within each editable group, including small fittings."""
    def __init__(self, stage, materials, group):
        self.stage, self.m, self.group = stage, materials, group
        self.parts = {}

    def mesh(self, mat, vertices, faces):
        points, polygons = self.parts.setdefault(mat, ([], []))
        offset = len(points)
        points.extend(world(*pt) for pt in vertices)
        polygons.extend(tuple(offset+j for j in f) for f in faces)

    def finish(self):
        for mat, (v, f) in self.parts.items():
            self.stage.mesh(self.group + ' • ' + mat, self.m[mat], v, f)
        self.parts.clear()

    def box(self, mat, u, v, z, w, d, h):
        verts = [(u+i*w*.5, v+j*d*.5, z+k*h*.5)
                 for k in (-1, 1) for i, j in ((-1,-1),(1,-1),(1,1),(-1,1))]
        self.mesh(mat, verts, ((3,2,1,0),(4,5,6,7),(0,1,5,4),
                              (1,2,6,5),(2,3,7,6),(3,0,4,7)))

    def profile(self, mat, v, d, xy):
        # Solid cut from a plate. Accept either winding in the local U,Z plane.
        n = len(xy)
        if sum(xy[i-1][0]*q[1] - xy[i-1][1]*q[0] for i,q in enumerate(xy)) < 0:
            xy = xy[::-1]
        verts = [(x, v+side*d*.5, z) for side in (-1,1) for x,z in xy]
        faces = [tuple(range(n)), tuple(reversed(range(n,2*n)))]
        faces.extend((j,j+n,n+(j+1)%n,(j+1)%n) for j in range(n))
        self.mesh(mat, verts, faces)

    def rod(self, mat, a, b, r, n=8, end=None):
        axis = unit(tuple(y-x for x,y in zip(a,b)))
        first = unit(cross(axis, (0,0,1) if abs(axis[2]) < .93 else (1,0,0)))
        second = cross(axis, first)
        vs = []
        for center, radius in ((a,r),(b,r if end is None else end)):
            for j in range(n):
                x = radius*cos(tau*j/n)
                y = radius*sin(tau*j/n)
                vs.append(tuple(c+x*i+y*k for c,i,k in zip(center,first,second)))
        fs = [tuple(reversed(range(n))), tuple(range(n,n*2))]
        fs.extend((i,(i+1)%n,n+(i+1)%n,n+i) for i in range(n))
        self.mesh(mat, vs, fs)

    def flex(self, mat, pts, r):
        for a,b in zip(pts,pts[1:]):
            self.rod(mat,a,b,r,6)


def infrastructure(b):
    box = b.box
    box('wall', 51., 10.15, 13., 121., .56, 26.)
    box('shadow', 51., 9.66, 2.57, 121., .27, 5.14)
    box('shadow', 51., 4.94, 4.92, 121., 9.94, .20)
    box('iron', 51., .30, 5.01, 121., .56, .27)
    for left,right in ((-6.,7.),(7.,19.15),(19.15,34.1),(34.1,41.52),
                       (41.52,52.4),(52.4,70.6),(70.6,90.1),(90.1,109.)):
        mid = (left+right)*.5
        span = right-left
        box('vinyl' if 7. < mid < 41.52 else 'ink',mid,.132,6.88,span-.014,.23,3.79)
        box('iron',mid,.09,4.93,span,.23,.095)
        box('shadow',mid,.31,4.688,span,.28,.164)
        box('steel',mid,.191,4.785,span,.055,.038)
        for j in range(3):
            box('iron',mid,.191,4.54-.049*j,span,.101,.036)
        if 7. <= left < 53.:
            box('ink',mid,8.93,2.33,span-.57,.30,4.66)
            box('papaya' if left<34. else 'aluminium',mid,8.751,3.09,span-.61,.036,.108)
    # The far hall rises one additional spandrel behind the adjacent team.
    box('ink', 75.3,.128,9.375,67.58,.27,1.22)
    box('pewter', 2.91,.05,5.376,8.04,.19,1.812)
    box('wall', 2.1,.74,2.32,9.36,.43,4.64)
    for j,u in enumerate((6.79,19.15,34.1,52.4,70.6,90.1,108.9)):
        box('concrete',u,1.63,2.476,.81,2.85,4.95)
        box('highlight',u-.37,.161,2.34,.08,.105,4.66)
        box('aluminium',u+.418,.247,2.355,.105,.16,4.695)
        box('iron',u-.489,.41,2.296,.092,.16,4.572)
        box('iron',u,.104,.242,.811,.118,.477)
        if j>0:
            box('ink',u,.129,3.875,.533,.178,.707)
    # The work-light fittings belong to the roof, with the same photometric
    # material as the original set. The four area lights remain untouched.
    for u in (2.1,10.37,16.3,22.6,29.25,37.95,46.5,59.1,77.):
        for i in range(3):
            box('worklight', u, 2.1+i*2.65, 4.69, 4.8, .181, .058)
    # Recessed cabinets on the return wall and the far bay shutters.
    for i in range(13):
        u = 9.2+i*5.31
        box('case',u,7.85,1.65,4.23,.98,3.25)
        for k in range(3):
            box('ink',u+(k-1)*1.34,7.303,1.64,1.30,.112,3.09)
            box('steel',u+(k-1)*1.34+.471,7.213,1.41,.041,.049,.594)
        if i%3 != 1:
            box('papaya' if u<33 else 'pewter',u,7.232,2.774,3.97,.056,.216)
    for u in (86.1,97.3,103.8):
        for j in range(14):
            box('concrete' if j%4 else 'pewter',u,4.28,.172+j*.324,6.31,.095,.30)
    b.finish()


def cart(b, x, y, width, h, body, lip, monitor=False):
    box = b.box
    d = .965
    for side in (-1,1):
        u = x+side*(width*.5-.232)
        for v in (y-d*.35,y+d*.35):
            box('iron',u,v,.252,.216,.24,.277)
            b.rod('rubber',(u,v-.112,.155),(u,v+.112,.155),.147,12)
            b.rod('steel',(u,v-.137,.155),(u,v-.115,.155),.072)
        box('steel',u,y-.507,h-.133,.066,.11,.172)
    box(body,x,y,(h+.258)*.5,width,d,h-.258)
    box('iron',x,y,h-.033,width+.041,d+.04,.10)
    box(lip,x,y-.012,h+.046,width+.047,d+.072,.075)
    for i in range(4):
        z=.394+(h-.635)*i/4.
        box('iron',x,y-.499,z,width-.16,.046,.083)
        box('steel',x,y-.53,z+.046,width-.31,.035,.023)
    for side in (-1,1):
        box('steel',x+side*width*.47,y-.489,.79,.039,.044,.78)
    if monitor:
        box('iron',x+.053,y+.139,h+.49,.083,.14,.89)
        box('case',x,y+.09,h+.82,width*.744,.135,.673)
        box('display',x,y+.013,h+.82,width*.693,.031,.602)
        for k in range(4):
            box('blue' if k%2 else 'oxide',x-width*.167,y-.008,h+.991-k*.098,
                width*(.239-.036*k),.015,.018)


def tower(b):
    # A fluted mobile gantry with a telescopic reel, backstay, cable loops
    # and separate dark return on the left of each cooling slot.
    x,y=11.08,-2.23
    box=b.box
    box('case',x,y,.283,1.85,1.21,.325)
    box('iron',x,y,2.244,1.376,1.093,4.078)
    box('pewter',x-.119,y-.535,2.257,1.101,.124,3.891)
    box('steel',x-.59,y-.603,2.238,.064,.061,3.85)
    box('iron',x+.621,y-.562,2.257,.262,.165,3.924)
    box('steel',x,y,4.321,1.288,1.075,.099)
    b.profile('papaya',y-.604,.052,[(x-.56,.407),(x+.53,.407),(x+.53,3.98),(x+.291,1.85)])
    for j in range(38):
        z=.444+j*.101
        box('oxide',x+.54,y-.678,z,.308,.084,.061)
        box('papaya',x+.533,y-.724,z+.019,.309,.031,.023)
    for sign in (-1,1):
        for v in (y-.51,y+.49):
            u=x+sign*.758
            b.rod('rubber',(u,v-.13,.158),(u,v+.13,.158),.152,12)
            b.rod('aluminium',(u,v-.142,.158),(u,v-.133,.158),.079)
    # The two ends set the silhouette. Small fittings are modelled along it.
    box('iron',13.314,-2.316,3.985,8.608,.214,.282)
    box('aluminium',13.275,-2.444,4.022,8.381,.043,.077)
    box('case',13.48,-2.456,3.89,8.043,.034,.095)
    b.rod('steel',(7.04,-2.28,3.879),(17.644,-2.28,3.984),.038)
    b.rod('steel',(7.45,-2.26,4.235),(11.15,-2.26,4.371),.025)
    for u in (8.875,9.684,10.958,13.791,15.437,17.24):
        box('oxide',u,-2.45,3.996,.193,.245,.284)
        b.rod('aluminium',(u,-2.6,4.017),(u,-2.524,4.017),.049)
    b.rod('papaya',(17.197,-2.331,3.98),(17.962,-2.331,3.98),.176,12)
    b.rod('iron',(17.108,-2.336,4.072),(12.263,-2.7,5.417),.044)
    b.rod('aluminium',(17.102,-2.353,4.108),(12.259,-2.723,5.445),.014)
    box('steel',12.223,-2.704,5.409,.343,.307,.505)
    box('case',12.218,-2.879,5.408,.305,.062,.419)
    for u,cz in ((8.84,3.931),(9.786,4.214)):
        b.rod('case',(u,-2.316,cz),(u,-2.667,cz),.241,12)
        b.rod('papaya',(u,-2.66,cz),(u,-2.751,cz),.224,12)
        b.rod('iron',(u,-2.754,cz),(u,-2.787,cz),.084,10)
        b.flex('rubber',[(u-.113,-2.49,cz-.156),(u-.328,-2.68,3.28),
                         (u-.141,-2.701,2.98),(u+.283,-2.697,3.18),(u+.31,-2.49,cz-.193)],.043)
    for u0,u1,sag,z in ((7.06,8.85,.62,3.82),(8.91,11.21,.45,4.27),
                         (11.32,15.77,.391,4.298),(12.83,17.1,.247,4.193)):
        b.flex('case',[(u0+(u1-u0)*j/13,-2.51,z-4*sag*j*(13-j)/169) for j in range(14)],.021)
    b.flex('rubber',[(11.21,-2.331,2.89),(11.53,-2.279,2.335),(11.7,-2.32,.37),
                     (11.92,-2.33,.099),(12.233,-2.28,.076),(12.345,-2.313,.291)],.047)
    b.finish()

def equipment(b):
    box=b.box
    # Spare nose and stationary wing carriers against the pale side wall.
    u, v = 3.94, -.61
    for side in (-1,1):
        x=u+side*.67
        b.flex('steel',[(x,v,.21),(x,v,1.42),(u+side*.42,v,1.91),(u,v,1.91)],.046)
        b.rod('rubber',(x,v-.30,.142),(x,v+.014,.142),.136,12)
        for j in range(3):
            z=.264+j*.41
            b.rod('iron',(x,v-.53,z),(x,v+.64,z),.079)
            b.profile('case',v-.431,.478,[(u,z+.12),(u+side*1.311,z+.088),
                       (u+side*1.479,z+.332),(u+side*.89,z+.23),(u,z+.246)])
            b.profile('oxide',v-.684,.014,[(u+side*.11,z+.161),(u+side*.564,z+.146),
                      (u+side*.637,z+.161),(u+side*.155,z+.221)])
    b.profile('iron',v-.746,.35,[(u-.222,.333),(u-.426,1.583),(u+.426,1.583),(u+.222,.333)])
    b.profile('papaya',v-.945,.061,[(u-.227,1.198),(u-.254,1.548),(u+.251,1.548),(u+.188,1.167)])
    for j in range(3):
        box('ink',u,v-.979,1.423-j*.078,.349-.07*j,.01,.018)
    # Battery carts carry two downward high-visibility safety chevrons.
    for x in (6.81,7.83):
        box('case',x,-1.024,.984,.956,.69,1.638)
        box('iron',x,-1.041,.217,.994,.89,.161)
        b.flex('iron',[(x-.226,-.827,1.685),(x-.218,-.827,1.921),
                      (x+.217,-.827,1.921),(x+.224,-.827,1.688)],.036)
        for s in (-1,1):
            b.rod('rubber',(x+.31*s,-1.32,.137),(x+.31*s,-.874,.137),.132)
        b.profile('acid',-1.394,.024,[(x-.127,1.756),(x+.127,1.756),(x+.127,1.016),
                  (x+.328,1.016),(x,.613),(x-.332,1.016),(x-.127,1.016)])
        b.profile('ink',-1.412,.015,[(x-.114,.927),(x+.114,.927),(x,.768)])
    # Tall radio kiosk, with side returns and a separate storage bay.
    box('ink',10.63,.89,1.622,2.471,1.103,3.222)
    box('iron',10.966,.298,1.941,2.754,.117,2.839)
    box('oxide',10.926,.218,3.396,2.713,.177,.132)
    for j in range(7):
        box('pewter',10.108,.219,2.424-j*.207,1.14-.07*(j%4),.031,.088)
    # A recessed workstation with an aluminium surround, four screens,
    # wheels and a separate papaya end panel.
    box('highlight',26.72,2.265,.778,6.37,1.264,1.481)
    box('porcelain',26.72,2.375,3.492,6.51,1.476,.276)
    box('iron',26.72,1.472,1.533,6.371,1.527,.113)
    for j in (-1,1):
        box('porcelain',26.72+j*3.042,2.223,2.418,.252,1.411,2.003)
        box('steel',26.72+j*2.531,1.63,.349,.32,.341,.581)
    for j in range(4):
        x=24.578+j*1.408
        box('case',x,1.83,2.462,1.389,.304,1.65)
        box('display',x,1.66,2.538,1.23,.071,1.381)
        box('steel',x,1.587,.875,1.31,.09,.047)
        box('steel',x,1.557,.594,1.31,.12,.022)
        for k in range(4):
            box('blue' if k!=j else 'oxide',x-.24,1.614,2.987-k*.144,
                .38+.065*((k+j)%3),.022,.035)
    box('papaya',31.572,2.374,1.914,3.204,1.468,3.747)
    box('oxide',31.56,1.619,1.914,.047,.107,3.689)
    box('iron',31.46,1.613,.237,3.092,.092,.325)
    for x,y,w,h,body,lip,screen in (
            (13.93,1.822,2.17,1.288,'case','oxide',True),
            (16.88,3.627,1.921,1.683,'ink','aluminium',False),
            (18.35,.379,1.114,1.413,'case','oxide',False),
            (20.739,-1.071,1.723,1.703,'iron','papaya',True),
            (22.642,1.31,1.311,1.08,'case','steel',False),
            (29.534,.177,1.69,1.34,'porcelain','case',False),
            (33.316,-.83,2.118,1.688,'iron','papaya',False),
            (37.323,2.081,2.689,1.839,'case','pewter',True),
            (43.814,.72,2.391,1.92,'case','oxide',True),
            (49.14,2.73,2.181,2.21,'ink','steel',False),
            (60.107,1.498,2.872,1.832,'iron','aluminium',True),
            (77.984,1.211,3.414,2.749,'case','steel',False),
            (93.314,.659,3.172,2.57,'iron','pewter',False)):
        cart(b,x,y,w,h,body,lip,screen)
    for x,y in ((15.87,.187),(34.924,2.141),(40.14,.922),(55.119,2.321),
                (67.83,.874),(74.328,2.895),(82.878,3.553),(99.807,.744)):
        box('iron',x,y,.258,2.25,1.16,.348)
        for s in (-1,1):
            b.rod('steel',(x+s*.985,y,.357),(x+s*.985,y,2.76),.056)
            b.rod('case',(x+s*.72,y-.393,.133),(x+s*.72,y+.078,.133),.124)
        for row in range(2):
            z=1.032+row*1.099
            b.rod('rubber',(x-.887,y,z),(x+.887,y,z),.527,16)
            for j in range(3):
                u=x-.438+j*.448
                b.rod('iron',(u-.019,y,z),(u+.019,y,z),.533,16)
        b.rod('steel',(x-.995,y,2.681),(x+.995,y,2.681),.049)
    # The adjacent team's pale service spines and suspended pneumatic guns.
    for x,y in ((56.61,-.887),(67.396,-1.326),(83.67,-.44)):
        b.profile('highlight',y,.801,[(x-.798,.01),(x-.384,2.093),(x+2.069,4.464),
                  (x+2.78,4.428),(x+.739,1.923),(x+.938,.01)])
        box('iron',x+4.16,y,4.496,4.992,.572,.28)
        for k in range(2):
            u=x+2.189+k*2.467
            b.flex('rubber',[(u,y,4.414),(u-.407,y,3.108),(u-.166,y,1.419),
                            (u+.063,y,1.077),(u+.401,y,1.184),(u+.543,y,3.167)],.086)
            b.rod('steel',(u+.547,y,3.151),(u+.576,y,3.596),.135)
            b.rod('teal',(u+.566,y,3.34),(u+.571,y,3.51),.152)
    b.finish()


def balcony(b):
    # Open terraces use staggered seat backs, fabric covers, railings and
    # paddock gear for fine broken-up colour. There are no human likenesses.
    box = b.box
    rng = Random(13081)
    box('shadow',62.,7.08,21.72,151.,.52,31.56)
    # A deep return prevents a gap in the building at the wide-angle edge.
    box('wall',125.1,2.89,17.93,.62,11.42,35.86)
    for layer, (u0, u1, level) in enumerate(((13.,41.48,8.77),(41.48,109.,9.964),
                                             (30.,111.,14.14),(58.,115.,18.71),
                                             (69.,121.,23.24),(82.,125.,27.93))):
        length=u1-u0
        mid=(u0+u1)*.5
        box('iron',mid,3.114,level+.057,length,6.362,.23)
        box('pewter',mid,.037,level+.234,length,.111,.132)
        for z in (.34,.533,.735,1.081):
            b.rod('steel',(u0,-.151,level+z),(u1,-.151,level+z),.036 if z<1. else .057,6)
        for j in range(int(length/2.29)+1):
            u=u0+j*2.29
            box('steel',u,-.133,level+.675,.054,.085,1.201)
            if j%5==3:
                box('ink',u,4.91,level+2.31,.42,.38,4.629)
        for j in range(3):
            z=level+.281+.498*j
            v=.89+j*1.419
            box('wall',mid,v,z,length,1.39,.297)
            u=u0+.39+j*.172
            while u<u1-.49:
                w=rng.uniform(.451,.811)
                top=z+rng.uniform(.914,1.529)
                offset=rng.uniform(-.11,.11)
                colour = rng.choice(('ink','iron','shadow','ink','case','pewter',
                                     'oxide','ink','wall','blue','iron','highlight',
                                     'clay','case','stone','ink','papaya','blue'))
                # Alternating stepped and folded seat backs. The fabrics are
                # asymmetric trapezoids on the rail, with a dark gap behind.
                b.profile(colour,v,.21,[(u-w*.49,z+.23),(u+w*.51,z+.23),
                          (u+w*.48+offset,top-.072),(u-w*.4+offset,top)])
                if rng.random()<.45:
                    box('steel' if rng.random()<.41 else 'shadow',
                        u+offset,v-.136,top-.102,w*.75,.07,.082)
                if rng.random()<.29:
                    hue=rng.choice(('papaya','stone','red','blue','case','teal'))
                    b.profile(hue,v-.166,.086,[(u-.158,z+.502),(u+.121,z+.424),
                              (u+.151,top-.103),(u-.121,top-.016)])
                u+=w+rng.uniform(.046,.196)
    # Consecutive yellow boards on the underside of the upper viewing deck.
    for left,right in ((26.9,37.2),(37.2,49.3),(49.3,61.4),(61.4,77.4),
                       (77.4,93.4),(93.4,113.4)):
        box('mustard',(left+right)*.5,-.18,13.19,right-left-.053,.25,1.981)
        box('iron',(left+right)*.5,-.072,12.086,right-left,.512,.119)
        if left==49.3:
            box('red',51.13,-.323,13.16,3.477,.069,1.693)
        else:
            x=(left+right)*.5
            for j in range(3):
                z=12.894+j*.244
                b.profile('red',-.332,.024,[(x-3.482+.24*j,z),(x+2.878+.24*j,z),
                          (x+3.063+.24*j,z+.133),(x-3.238+.24*j,z+.133)])
    b.finish()

# Source rectangle x0, y0, x1, y1 in PitSigns.png (origin top left),
# horizontal limits and heights of the separate pieces of printed fascia.
# The car numbers flank the names, as viewed from pit lane in Suzuka.
PANELS = (
    ((367,291,393,306), 7.005,41.514,5.003,8.763),
    ((174,67,349,333), 7.969,8.992,5.767,7.397),       # 1
    ((434,80,1101,313), 10.327,15.799,5.609,7.264),   # Lando Norris
    ((1163,132,1381,269), 20.257,22.876,6.598,7.724), # speedmark
    ((2246,90,2508,283), 22.951,25.633,6.526,7.926),  # Mastercard
    ((1623,108,2199,312),20.103,25.923,5.217,6.323),  # team
    ((3002,79,3688,314), 30.662,37.958,5.786,7.823),  # Oscar Piastri
    ((2684,67,2960,333), 38.622,40.984,5.971,7.888),  # 81
)


def signage(stage, packed):
    import photography
    from photography import material, node, wire
    from microfinish import ramp
    from track_finish import blend
    sign_path=Path(photography.__file__).resolve().with_name('PitSigns.png')
    mat,t,b=material('Fascia • MCL40 • printed Dibond')
    tex=node(t,'TexImage',image=packed(sign_path),extension='EXTEND')
    col=tex.outputs['Color']
    value=wire(t,node(t,'RGBToBW'),0,col).outputs[0]
    # Remove only the dark atlas backgrounds. The white, orange and red
    # marks are the original print, including the small Formula 1 Team line.
    mask=ramp(t,value,.041,.132)
    colour=blend(t,mask,(.053,.055,.081,1.),col)
    wire(t,b,'Base Color',colour)
    wire(t,b,'Emission Color',colour)
    wire(t,b,'Emission Strength',.817)
    wire(t,b,'Roughness',.518)
    wire(t,b,'Specular IOR Level',.127)
    points,faces,uvs=[],[],[]
    for i,((x0,y0,x1,y1),left,right,low,high) in enumerate(PANELS):
        v=-.053 if i else -.031
        points.extend(world(u,v,z) for u,z in ((left,low),(right,low),(right,high),(left,high)))
        faces.append(tuple(range(i*4,i*4+4)))
        uvs.extend((x/4096.,1.-y/400.) for x,y in ((x0,y1),(x1,y1),(x1,y0),(x0,y0)))
    ob=stage.mesh('MCL40 • drivers',mat,points,faces)
    uv=ob.data.uv_layers.new(name='Sign')
    for loop in ob.data.loops:
        uv.data[loop.index].uv=uvs[loop.vertex_index]


def legends(stage, m):
    # Built-in vector type only. No external fonts, photographs or portraits.
    import bpy
    def label(text,colour,u,v,z,size,xscale=1.):
        data=bpy.data.curves.new('Pit • '+text,'FONT')
        data.body=text
        data.align_x='CENTER'
        data.align_y='CENTER'
        data.size=size
        data.resolution_u=4
        data.materials.append(m[colour])
        obj=bpy.data.objects.new(data.name,data)
        obj.location=world(u,v,z)
        obj.rotation_euler=(pi*.5,0.,YAW)
        obj.scale.x=xscale
        stage.group.objects.link(obj)
    for tag,u in (('6',19.15),('8',34.1),('10',52.4),('12',70.6),('14',90.1)):
        label(tag,'porcelain',u,.021,3.872,.565,.763)
    label('12','porcelain',43.34,-.017,7.88,2.056,.78)
    label('ANTONELLI','porcelain',50.787,-.019,7.241,1.429,1.51)
    label('RUSSELL','porcelain',83.722,-.019,7.219,1.68,1.71)
    label('63','porcelain',93.568,-.02,7.762,2.133,.963)
    label('2.17s','mustard',51.13,-.372,13.19,1.35,.946)
    label('FASTEST PIT STOP 2026','ink',57.312,-.339,13.089,.668,.935)


PAINT = {
    # Linear colours and separate gloss values for hard cases, rough
    # concrete, brushed metal, painted cabinets and textile upholstery.
    'wall':       ((.092,.092,.111,1.),.84,0.),
    'concrete':   ((.248,.239,.254,1.),.81,0.),
    'pewter':     ((.083,.081,.099,1.),.572,.29),
    'steel':      ((.249,.278,.317,1.),.359,.82),
    'aluminium':  ((.478,.485,.499,1.),.318,.64),
    'highlight':  ((.389,.401,.438,1.),.475,.352),
    'porcelain':  ((.642,.625,.651,1.),.49,.044),
    'shadow':     ((.0015,.0017,.0023,1.),.93,0.),
    'vinyl':      ((.047,.043,.058,1.),.73,.05),
    'ink':        ((.022,.021,.029,1.),.664,.061),
    'iron':       ((.014,.015,.022,1.),.463,.386),
    'case':       ((.005,.006,.008,1.),.59,.129),
    'rubber':     ((.006,.007,.011,1.),.591,0.),
    'oxide':      ((.625,.087,.005,1.),.439,.156),
    'papaya':     ((.963,.201,.013,1.),.361,.116),
    'blue':       ((.027,.067,.199,1.),.811,0.),
    'clay':       ((.378,.143,.081,1.),.81,0.),
    'stone':      ((.267,.229,.178,1.),.782,0.),
    'teal':       ((.01,.38,.428,1.),.437,.166),
    'red':        ((.59,.015,.039,1.),.587,.061),
    'mustard':    ((.878,.535,.047,1.),.629,.062),
    'display':    ((.009,.018,.027,1.),.296,.218),
}


def garage(stage,pigment,packed):
    from photography import fixture
    from track_weather import emitter
    # Keep the original garage slab, its four work lights and the service
    # colour/LED radiance. Nothing writes to the vehicle, lens, world, road,
    # track markings, tone mapping or scene exposure.
    white=pigment('Concrete • precast',(.406,.391,.382,1.))
    stage.slab('Garage • slab',white,0.,7.621,.005,118.,7.089,.009)
    for j in range(4):
        x=j*5.68-1.2+2.84
        fixture('Bay • work light',(x,7.11,3.19),(x,6.14,.12),
                (3.98,1.07),138.,(.92,.95,1.))
    mats={k:pigment('Garage • '+k,*args) for k,args in PAINT.items()}
    mats['acid']=emitter('High visibility • service cable',(.724,1.,.003,1.),.9)
    mats['worklight']=emitter('Canopy • work light',(.926,.982,1.,1.),8.4)
    # Continue only the concrete garage floor behind the existing edge.
    front=7.621+.5*7.089
    stage.slab('Garage • service apron',white,0.,.5*(front+35.),.005,
               118.,35.-front,.009)
    infrastructure(Furniture(stage,mats,'Pits • structure'))
    equipment(Furniture(stage,mats,'Pits • service kit'))
    tower(Furniture(stage,mats,'Pits • air gantry'))
    balcony(Furniture(stage,mats,'Pits • galleries'))
    signage(stage,packed)
    legends(stage,mats)
