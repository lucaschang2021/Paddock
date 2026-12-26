"""Offline checks of the four Track suspension corners and their photographic alignment.

No photograph is loaded. A two-point segment describes an apparent centreline,
not the location of an enclosed bearing. The frontal W17 view takes precedence
over the oblique Japan view. Rod crossings, steering clearances and inlet depth
are local triangle tests. This is not a mechanical simulation or a flow test.

Run after installation with the usual ATELIER_SERIES=track environment.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
import numpy as np
from scipy.sparse.csgraph import connected_components

from contacts import contacts, points
from edition import TRACK
from front_registration import FRONT, frontal
from geometry import Assembly, sample
from grid import GRID
from running_gear import AXLES, corners, suspension as legacy
from assembly import specific
import track_links
from track_links import SECTION, suspension
import track_projection
from track_projection import project, steered
from track_setup import PROFILES
from track_wheels import mount, seats

SOURCE = Path(track_links.__file__).resolve()
SURVEY = Path(track_projection.__file__).resolve().with_name('oblique.json')
ARMS = {'Upper wishbone','Lower wishbone','Push rod','Pull rod','Track rod','Driveshaft'}
# The upper foreleg and visible actuator on the left and right of each frame.
# For SF-26 and MCL40 only the right actuator was traced. Source URLs and
# camera parameters are the corresponding entries of oblique.json.
TRACES = {
    'mercedes':([(1108,687,1474,546),(1790,499,2208,506)],[(1130,795,1438,554),(1892,510,2215,608)]),
    'ferrari':([(1084,991,1334,994),(1572,1004,1860,1028)],[(1618,978,1824,1074)]),
    'mclaren':([(1164,907,1292,905),(1450,924,1648,969)],[(1530,954,1622,1001)]),
    'redbull':([(749,914,1228,847),(1560,846,2017,861)],[(828,1097,1190,866),(1650,868,2005,1046)]),
    'aston_martin':([(850,996,1364,929),(1665,912,2236,927)],[(952,1088,1330,935),(1772,930,2180,1050)]),
    'alpine':([(934,643,1515,681),(2110,806,2415,901)],[(913,721,1330,950),(2010,1109,2412,1020)]),
    'williams':([(1052,918,1489,922),(1777,968,2161,1087)],[(1093,1003,1400,1140),(1830,1199,2204,1137)]),
    'rb':([(458,1111,895,1082),(1279,1104,1575,1137)],[(548,1270,878,1110),(1355,1147,1532,1280)]),
    'haas':([(1289,1114,1648,1091),(1980,1101,2332,1168)],[(1289,1224,1578,1094),(2075,1132,2298,1266)]),
    'audi':([(1414,741,1780,680),(2156,649,2449,650)],[(1510,857,1745,712),(2151,673,2451,822)]),
    'cadillac':([(1343,964,1658,948),(2020,968,2370,1032)],[(1332,1049,1610,1150),(2144,1145,2342,1080)])
}

# User-provided W17 frontal view, 1200 × 750. Right side, five visible axes.
W17 = {'top':(694,296,927,321),'second':(733,325,905,324),'push':(762,311,904,381),
'low':(708,411,924,431),'tie':(694,373,924,408)}


def locations(car):
    for back,(station,z,_,y) in enumerate(AXLES):
        for side in (-1,1):
            yield station if back else car.front,y,z,-seats(back)[0],side,back


def collect(car,author):
    rows = []
    for args in locations(car):
        a = Assembly()
        author(a,car,*args)
        rows.append(a.pieces)
    return rows


def axis(rows,key,pose):
    names = {'top':('Upper wishbone',),'second':('Upper wishbone',),
             'low':('Lower wishbone',),'tie':('Track rod',),'push':('Push rod','Pull rod')}
    arm = [p for p in rows if p.name in names[key]][int(key=='second')]
    centres = sample(arm)[0].mean(axis=1)
    uv = frontal(centres,FRONT)+[600.,0.] if pose is None else project(pose['lens'],centres)/.24
    return uv[np.argsort(uv[:,0])]


def registration(car,before,after,pose=None):
    if pose is None:
        measurements = [(k,1,line) for k,line in W17.items()]
    else:
        measurements = []
        for key,lines in zip(('top','push'),TRACES[car.id]):
            for i,line in zip((0,1) if len(lines)==2 else (1,),lines):
                measurements.append((key,i,line))
    rows = []
    for key,i,(l,t,r,b) in measurements:
        curves = [axis(axles[i],key,pose) for axles in (before,after)]
        start = max([l]+[c[0,0] for c in curves])
        stop = min([r]+[c[-1,0] for c in curves])
        coverage = (stop-start)/(r-l)
        assert coverage>.58,(car.code,key,i,coverage)
        x = np.linspace(start,stop,9)
        reference = t+(x-l)*(b-t)/(r-l)
        errors = [float(np.mean(abs(np.interp(x,*c.T)-reference))) for c in curves]
        rows.append(dict(axis='actuator' if key=='push' else key,side=('left','right')[i],
            trace=[l,t,r,b],coverage=round(float(coverage),4),
            original=round(errors[0],3),revised=round(errors[1],3)))
    old,new = [round(float(np.mean([r[k] for r in rows])),3) for k in ('original','revised')]
    limit = 2. if pose is None else 43. if car.id=='mercedes' else 19.
    assert new<old and new<limit,(car.code,old,new,limit)
    return dict(source=pose['url'] if pose else 'W17 supplied front view',
                frame=[3200,1800] if pose else [1200,750],original=old,revised=new,lines=rows)


def ray_hits(xyz,faces,origin,direction):
    scene = EmbreeScene()
    xyz = np.ascontiguousarray(xyz,'f')
    faces = np.ascontiguousarray(faces,'i')
    mesh = TriangleMesh(scene,xyz,faces)
    hit = scene.run(np.ascontiguousarray(origin,'f'),np.ascontiguousarray(direction,'f'),output=1)
    return np.where(hit['primID']>=0,hit['tfar'].astype(float),np.inf),hit['primID']


def branches(xyz,query,mask):
    """Which queried triangles have an edge entering the target skin?"""
    edges = query[:,[0,1,1,2,2,0]].reshape(-1,2)
    a,b = xyz[edges].transpose(1,0,2)
    distance,_ = ray_hits(xyz,mask,a,b-a)
    return (distance<=1.).reshape(-1,3).any(axis=1)


def clear_rims(car,parts,wheel,g):
    v,f,tag = points(car,parts+wheel)
    p = v[:,:3].copy()
    fixed = f[tag<len(parts)]
    upright = next(i for i,row in enumerate(parts) if row.name=='Upright')
    brake = next(i+len(parts) for i,row in enumerate(wheel) if row.name=='Brake shroud')
    moving = f[(tag>=len(parts)) & (tag!=brake)]
    for turn in ([False,True] if g<10 else [False]):
        if turn:
            pivot,rot,_ = steered(car,-1 if g==8 else 1)
            sel = (v[:,6]//32)==g
            p[sel] = (p[sel]-pivot)@rot.T+pivot
        joint = branches(p,f[tag==upright],f[tag==brake]).any()
        if not joint:
            joint = branches(p,f[tag==brake],f[tag==upright]).any()
        assert joint,(car.code,g,'steered carrier',turn)
        assert not branches(p,fixed,moving).any(),(car.code,g,'rim contact',turn)
        assert not branches(p,moving,fixed).any(),(car.code,g,'rim contact',turn)


def duct(car,parts,args):
    """417 parallel chords in an ellipse inside the rolled lip."""
    x,y,z,d,side,back = args
    width,height,centre = (47.,91.,y+40.) if back else SECTION[car.id][3:6]
    inset = width*.5+18.
    p = np.array([x-166.,centre,side*(z-d-inset)])
    u = np.array([138.,-18.,side*(inset+10.)])
    yy,zz = np.mgrid[-15:16,-9:10]
    sel = (yy/15.)**2+(zz/9.)**2<1.
    origin = p-.24*u + np.column_stack((np.zeros(sel.sum()),yy[sel]*height*.34/15,zz[sel]*width*.31/9))
    dirs = np.broadcast_to(u,origin.shape)
    v,f,tag = points(car,parts)
    index = next(i for i,piece in enumerate(parts) if piece.name=='Brake scoop')
    assert parts[index].kind=='periodic'
    distance,_ = ray_hits(v[:,:3],f[tag==index],origin,dirs)
    assert (distance>1.30).all(),(car.code,'closed mouth')
    distance,idx = ray_hits(v[:,:3],f,origin,dirs)
    short = (distance-.24)*138.<90.
    obstacles = Counter(parts[tag[j]].name for j in idx[short])
    assert set(obstacles)<={'Brake duct splitter'} and short.mean()<.15,(car.code,obstacles)
    return dict(through=len(origin),clear90mm=int((~short).sum()),obstacles=obstacles)


def supports(car,parts,frame,front,keel=None,pylon=None):
    """Test each arm independently so a connected upright cannot mask a loose root."""
    rods = [p for p in parts if p.name in ARMS]
    v,f,tag = points(car,rods)
    for i,p in enumerate(rods):
        assert not branches(v[:,:3],f[tag!=i],f[tag==i]).any(),(car.code,p.name,'rod crossing')
    pads = [p for p in parts if p.name in ('Gearbox pickup','Rocker mounting lug',
                                           'Rocker fairing','Wishbone root fairing')]
    ends = [p for p in parts if p.name in ('Upright','Steering link','Suspension clevis',
                                           'Damper link ferrule')]
    trials = [(rods,ends)]
    if front:
        trials.extend([(rods,pads+[frame]),(pads,[frame])])
    else:
        # The closed engine cover is not a gearbox. Require a contact on
        # the correct physical mount for each inner rod end, independently
        # of the upright, the opposite arm and the painted outer shell.
        assert keel is not None and pylon is not None
        def named(pieces,name):return [p for p in pieces if p.name==name]
        top=named(rods,'Upper wishbone')
        assert len(top)==2
        lugs=named(pads,'Gearbox pickup')
        trials.extend([
            ([top[0]],lugs),
            ([top[1]],[pylon] if car.id=='aston_martin' else lugs),
            (named(rods,'Lower wishbone')+named(rods,'Driveshaft')+named(rods,'Track rod'),[keel]),
            (named(rods,'Push rod'),named(pads,'Rocker mounting lug')),
            (top,named(parts,'Pickup pin'))])
        if car.id=='aston_martin':
            trials.append(([named(parts,'Pickup pin')[-1]],[pylon]))
    for subject,targets in trials:
        assert subject and targets,(car.code,'missing mounting set')
        v,f,tag = points(car,subject+targets)
        inside = tag<len(subject)
        witnesses = branches(v[:,:3],f[inside],f[~inside])
        seen = set(tag[inside][witnesses])
        missing = [p.name for i,p in enumerate(subject) if i not in seen]
        assert not missing,(car.code,front,'unseated',missing)
    return len(rods)


def validate_step(path,car):
    """Re-import the four duct solids from a delivered whole-car AP214 file."""
    from OCP.gp import gp_Dir, gp_Lin
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.TopAbs import TopAbs_SOLID
    from verify import open_assembly
    from step import check, point, shapes
    document,tree,_,labels,children = open_assembly(path,car)
    names = children(labels['Chassis'])
    bores = []
    for n,(x,y,z,d,side,back) in enumerate(locations(car),1):
        tag = names[f'Brake scoop {n:02d}']
        solid, = shapes(tree.GetShape_s(tag),TopAbs_SOLID)
        check(solid)
        it = IntCurvesFace_ShapeIntersector()
        it.Load(solid,1.e-6)

        def cuts(p,axis):
            a,b,c = map(float,axis)
            it.Perform(gp_Lin(point(*p),gp_Dir(a,-c,b)),-255.,255.)
            assert it.IsDone()
            return sorted(it.WParameter(i+1) for i in range(it.NbPnt()))

        width,height,centre = (47.,91.,y+40.) if back else SECTION[car.id][3:6]
        inset = width*.5+18.
        p = np.array([x-166.,centre,side*(z-d-inset)])
        u = np.array([138.,-18.,side*(inset+10.)])
        for f in (-.2,0.,.2):
            assert not cuts(p+[0.,height*f,0.],u),(car.code,n,'blocked duct')
        spans = []
        for t in (.08,.5,.9):
            cross = cuts(p+t*u,[0.,0.,1.])
            assert len(cross)==4,(car.code,n,cross)
            left,opening,right = np.diff(cross)
            assert min(left,right)>1.9 and max(left,right)<8 and opening>width*.65
            spans.append([round(float(v),3) for v in (left,opening,right)])
        bores.append(dict(group=n+7,wallBoreWallMm=spans))
    return bores


def check_car(car,pose,carriers,installed,step_dir):
    before,after = collect(car,legacy),collect(car,suspension)
    updated = sum(after,[])
    assert all(p.group==0 for p in updated)
    if installed:
        assembly = Assembly()
        corners(assembly,car,circuit=True)
        assert len(assembly.pieces)==len(updated),(car.code,'installed part count')
        for actual,expected in zip(assembly.pieces,updated):
            assert (actual.name,actual.group,actual.material,actual.kind)==(
                expected.name,expected.group,expected.material,expected.kind)
            assert np.array_equal(sample(actual)[0],sample(expected)[0]),(car.code,actual.name)
    frames=specific(car)
    shell = [next(p for p in frames if p.name==title)
             for title in ('Survival cell and nose','Engine cowling')]
    keel=next(p for p in frames if p.name=='Gearbox keel')
    pylons=[p for p in frames if p.name=='Rear pylon']
    assert len(pylons)==2,car.code
    baseline = len(points(car,sum(before,[]))[1])
    raw = len(points(car,updated)[1])
    assert 0<raw-baseline<=25000,(car.code,'triangle budget',baseline,raw)
    rows = []
    for g,(parts,args) in enumerate(zip(after,locations(car)),8):
        back = args[-1]
        frame = shell[back]
        wheel = [p for p in carriers if p.group==g]
        if not back:
            # Include the constructor's brake-shroud leaves in the
            # straight and steered clearance checks at this corner.
            leaves=[p for p in frames if p.group==g and p.name.startswith(
                    ('Drum vane ','Front drum '))]
            assert len(leaves)==8, (car.code,g,'drum return')
            rim=[p for p in wheel if p.name!='Brake shroud']
            shroud=next(p for p in wheel if p.name=='Brake shroud')
            v,f,idx=points(car,rim+[shroud]+leaves)
            joints=contacts(v,f,idx,.12)
            assert not joints[:len(rim),len(rim)+1:].any(), (car.code,g,'tread at vane')
            assert connected_components(joints[len(rim):,len(rim):],directed=False,
                                        return_labels=False)==1,(car.code,g,'drum mount')
            wheel.extend(leaves)
        brake = next(p for p in wheel if p.name=='Brake shroud')
        v,f,labels = points(car,parts+[frame,brake])
        graph = contacts(v,f,labels,.12)
        n = connected_components(graph,directed=False,return_labels=False)
        upright = next(i for i,p in enumerate(parts) if p.name=='Upright')
        assert n==1 and graph[-1,upright],(car.code,g,'disconnected support',n)
        clear_rims(car,parts,wheel,g)
        pylon=next(p for p in pylons if sample(p)[0][:,:,2].mean()*args[-2]>0.)
        arms = supports(car,parts,frame,not back,keel,pylon)
        inlet = duct(car,parts,args)
        rows.append(dict(group=g,components=int(n),parts=len(parts),supportedArms=arms,
                         root=('survival cell' if not back else 'keel, lugs, pickup pins'+(', pylon' if car.id=='aston_martin' else '')),
                         clearancePoses=1 if back else 2,duct=inlet))
    report = dict(code=car.code,triangles=raw,added=raw-baseline,corners=rows,
                  oblique=registration(car,before,after,pose))
    if car.id=='mercedes':
        report['front'] = registration(car,before,after)
    if step_dir:
        path = step_dir/(car.code.replace(' ','-')+'.step')
        report['step'] = validate_step(path,car)
    print(f"{car.code}: +{raw-baseline} triangles, 4 connected corners, "
          f"oblique MAE {report['oblique']['revised']:.1f} px",flush=True)
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    parser.add_argument('--installed',action='store_true',help='Compare running_gear.corners with the authored parts')
    parser.add_argument('--step',type=Path,help='Optional folder of complete STEP assemblies')
    args = parser.parse_args()
    if not TRACK:
        raise SystemExit('Set ATELIER_SERIES=track')
    poses = {r['id']:r for r in json.loads(SURVEY.read_bytes())}
    wheel = Assembly()
    corners(wheel,circuit=True)
    carriers = mount([p for p in wheel.pieces if p.name in ('Slick','Rim barrel','Brake shroud')])
    checks = [check_car(c,poses[c.id],carriers,args.installed,args.step) for c in GRID]
    data = dict(moduleSHA256=sha256(SOURCE.read_bytes()).hexdigest(),
        installed=args.installed,checks=checks,notes=[
            'Original is the earlier suspension on the same Track mounting planes. Revised is the spline assembly.',
            'Visual reconstruction only. The hidden link dimensions, rear geometry and brake feed are estimates.',
            'MAE of nine common X stations per manually estimated segment, averaged over visible arms. Nominal oblique frame 3200 x 1800 including RB22 width 3199. Camera, angle and occlusion uncertainty remain.',
            'The supplied W17 front pose takes precedence over the oblique Japan track view.',
            '0.12 mm local contact witness tolerance. Rim and tyre tests use zero and the illustration steering angle. No articulation or wheel travel test.',
            'Duct counts are rays through a central ellipse in the individual sleeve and the same rays clear for 90 mm after installation. Not airflow measurements.',
            'Optional STEP cuts test three axial lines and wall, opening, wall at 8, 50 and 90 percent of sleeve length.'
        ])
    args.report.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':
    main()
