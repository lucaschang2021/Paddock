"""Offline Track sidepod opening checks, in millimetres.

Run with ATELIER_SERIES=track. Only the visible inner edge was traced, in
the original image coordinates. The observations describe this model and
those photographs. The heat exchanger, unseen walls and the precise section
beneath the suspension are estimates. No reference pixels are needed.

A ray to the core verifies the open entry, not through-flow behind it. Wall
probes measure separation from the outer skin, not laminate thickness.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import numpy as np
from scipy.sparse.csgraph import connected_components

from contacts import points, contacts
from edition import TRACK
from front_registration import frontal, FRONT
from geometry import Assembly, sample
from grid import GRID
from sculpt import part_mesh
import track_body
from track_projection import project, side_lens
import track_radiators
from track_sections import stations
from track_setup import PROFILES


ROOT = Path(track_body.__file__).resolve().parent
SHELL = 'Sidepod and radiator throat'
BLADES = 'Radiator lamella'
SURVEY = {r['id']:r for r in json.loads((ROOT/'oblique.json').read_bytes())}
ALTERNATE = {r['id']:r for r in json.loads((ROOT/'support_views.json').read_bytes())}
BAHRAIN = json.loads((ROOT/'bahrain.json').read_bytes())
FLANK = {r['id']:r for r in BAHRAIN['studies']}


# side, edge, x,y landmark chain
OBS={
'mercedes':[
 (-1,'roof',[(1053,597),(1140,580),(1250,557)]),
 (+1,'roof',[(1800,474),(1870,461),(1965,444),(2050,439),(2108,449)]),
 (+1,'floor',[(1941,514),(1980,527),(2060,518)])],
'ferrari':[
 (-1,'roof',[(1351,755),(1420,768),(1500,784)]),
 (+1,'roof',[(1885,802),(1950,795),(2012,798)]),
 (-1,'floor',[(1346,812),(1395,840),(1430,864)])],
'mclaren':[
 (+1,'roof',[(1885,847),(1950,846),(2010,849),(2074,855),(2102,870)]),
 (+1,'floor',[(1994,912),(2040,907),(2090,904),(2106,892)])],
'redbull':[
 (-1,'roof',[(993,833),(1090,820),(1194,813),(1245,809)]),
 (+1,'roof',[(1848,805),(1910,798),(1987,797),(2062,797)]),
 (-1,'floor',[(989,909),(1082,908),(1150,904)]),
 (+1,'floor',[(1864,936),(1927,934),(2010,921)])],
'aston_martin':[
 (-1,'roof',[(1027,853),(1053,843),(1137,834),(1256,826),(1292,828)]),
 (-1,'floor',[(1025,870),(1050,898),(1118,916),(1207,923),(1260,929)]),
 (+1,'roof',[(2062,796),(2140,790),(2206,785),(2266,781)]),
 (+1,'floor',[(2020,898),(2100,887),(2158,877),(2240,860)])],
'alpine':[
 (-1,'roof',[(1323,588),(1354,565),(1402,566),(1487,580),(1563,593)]),
 (+1,'roof',[(2301,741),(2395,754),(2481,773),(2531,777)]),
 (-1,'floor',[(1324,700),(1350,747),(1397,792)])],
'williams':[
 (-1,'roof',[(970,727),(1081,749),(1172,767),(1262,783)]),
 (+1,'roof',[(1783,872),(1874,878),(1982,879),(2055,880),(2074,888)]),
 (+1,'floor',[(1901,1001),(1996,998),(2022,992),(2057,977)])],
'rb':[
 (-1,'roof',[(529,1084),(572,1069),(675,1058),(803,1059),(870,1062)]),
 (+1,'roof',[(1371,1075),(1453,1074),(1547,1077),(1618,1080)]),
 (-1,'floor',[(579,1126),(704,1124),(820,1126)])],
'haas':[
 (-1,'roof',[(1248,1012),(1348,1015),(1424,1021)]),
 (+1,'roof',[(1945,1044),(2056,1051),(2144,1055),(2188,1066),(2199,1083)]),
 (+1,'floor',[(2126,1162),(2170,1155),(2194,1126)])],
'audi':[
 (-1,'roof',[(1380,666),(1410,665),(1431,663)])],
'cadillac':[
 (+1,'roof',[(1924,876),(2009,871),(2094,871),(2128,883)]),
 (+1,'floor',[(1971,945),(2048,940),(2108,932),(2132,924)]),
 (-1,'roof',[(1261,841),(1324,853),(1369,860)])]
}
# Tangencies of the outer turn as visible. On overhanging lips this may
# describe only the upper edge. Missing means occluded, retain prior.
TURN={
 'mercedes':None,'ferrari':(-1,1347,795),'mclaren':(1,2110,879),
 'redbull':None,'aston_martin':(-1,1021,861),'alpine':(-1,1318,638),
 'williams':(1,2079,910),'rb':None,'haas':(1,2202,1098),
 'audi':None,'cadillac':(1,2134,902)}
# Leading points in local row coordinates of the two Bahrain sheets.
# Some frontal studies conflict with this pose or use a different package.
SIDE={
 'mercedes':[(673,136),(683,154)],'ferrari':[(711,134),(676,168)],
 'mclaren':[(717,132),(705,167)],'redbull':[(670,142),(657,160)],
 'aston_martin':[(655,116),(685,124)],'alpine':[(702,113),(689,151)],
 'williams':[(717,111),(684,144)],'rb':[(737,105),(711,136)],
 'haas':[(718,103),(709,138)],'audi':[(672,110),(680,161)],
 'cadillac':[(707,113),(695,129)]}

# Additional Audi R26 (#5) study. The original oblique reference hides
# the bottom behind the front tyres. These points use a separate pose,
# fitted to tyres, mirrors, camera, rear wing and nose, in full image pixels.
AUDI_SOURCE='https://media.formula1.com/image/upload/c_fit,w_3200,h_1800/q_auto/v1740000001/trackside-images/2026/Formula_1_Testing_in_Bahrain___Day_1/2261009226.webp'
AUDI_LENS=(-4.36044248,15.2259751,-6.38307195,57.3695182,.612181869,1357.13442,908.553215)
AUDI_RIM={
    -1:[(1158,917),(1121,918),(1100,925),(1095,940),(1117,1001),(1133,1053),(1153,1067),(1178,1068)],
     1:[(1491,886),(1525,880),(1545,882),(1557,896),(1547,945),(1544,1007),(1535,1029),(1498,1038)]}

# Additional registered study in native pixels. The frame width converts
# the support_views.json camera scale back to each official photograph.
# MCL40 and VF-26 show both shoulders. W17 is partly hidden by tyre smoke,
# and the near MAC-26 shoulder blends into the black lower body.
SECOND={
  'mercedes':(2700,[
    (-1,'roof',[(772,991),(789,984),(823,987)]),
    (-1,'floor',[(781,1011),(812,1026)])]),
  'mclaren':(3200,[
    (-1,'roof',[(1046,605),(1066,590),(1130,592),(1220,603),(1317,619)]),
    (-1,'floor',[(1044,637),(1076,663),(1142,680),(1191,702),(1243,731)]),
    ( 1,'roof',[(1800,683),(1880,684),(1995,694),(2069,708),(2092,729)]),
    ( 1,'floor',[(1841,817),(1945,788),(2044,778),(2081,768)])]),
  'rb':(2701,[
    (-1,'roof',[(1079,846),(1104,844),(1165,860)]),
    (-1,'floor',[(1091,886),(1116,889),(1162,884)]),
    ( 1,'roof',[(1466,866),(1519,860),(1616,848),(1690,844),(1731,853)]),
    ( 1,'floor',[(1491,891),(1560,884),(1648,893),(1720,893),(1754,883)])]),
  'haas':(2700,[
    (-1,'roof',[(1044,806),(1055,794),(1102,804),(1145,816)]),
    (-1,'floor',[(1045,834),(1074,861),(1093,874)]),
    ( 1,'roof',[(1435,830),(1489,821),(1560,818),(1621,816),(1638,832)]),
    ( 1,'floor',[(1529,899),(1588,891),(1630,881),(1642,854)])]),
  'cadillac':(2699,[
    (-1,'roof',[(997,807),(1013,798),(1054,805),(1071,809)]),
    (-1,'floor',[(995,815),(1014,830),(1043,841)]),
    ( 1,'roof',[(1348,816),(1402,807),(1470,798)]),
    ( 1,'floor',[(1424,849),(1488,834),(1526,824)])])}

# Upper edge visible in Red Bull's high-angle GP view. The tapered carbon
# corner and the forward leg are distinct from the smaller dark throat.
RB_TOP={-1:[(1716,1117),(1746,1116),(1771,1086),(1825,1032),(1853,1004)],
         1:[(1687,505),(1717,507),(1764,551),(1832,632),(1841,648)]}


def nearest(point,curve):
    a,d = curve[:-1],np.diff(curve,axis=0)
    t = np.sum((point-a)*d,axis=1)/np.maximum(np.sum(d*d,axis=1),1.e-10)
    return np.linalg.norm(point-a-np.clip(t,0.,1.)[:,None]*d,axis=1).min()


def statistics(errors):
    return dict(count=len(errors),meanPx=round(float(np.mean(errors)),3),
                peakPx=round(float(max(errors)),3))


def fits(rings,chains,turn=None):
    errors = []
    for s,edge,marks in chains:
        pts = rings[s]
        if edge=='roof':
            curve = pts[:37]
        elif edge=='floor':
            curve = np.vstack((pts[36:],pts[:1]))
        else:
            curve = np.vstack((pts[-28:],pts[:29]))
        errors.extend(nearest(p,curve) for p in marks)
    if turn:
        s,u,v = turn
        pts = rings[s]
        errors.append(nearest([u,v],np.vstack((pts[-8:],pts[:9]))))
    return statistics(errors)


def optical(c,surfaces):
    # Distances from observations to the labelled edges. Occluded regions
    # are deliberately absent. These are projection residuals, not 3-D errors.
    key = c.id
    oblique = SURVEY[key]
    alt = ALTERNATE[key]
    def rims(camera,factor):
        return {s:project(camera,p[10])*factor for s,p in surfaces.items()}

    field = fits(rims(oblique['lens'],1/.24),OBS[key],TURN[key])
    assert field['meanPx']<20. and field['peakPx']<48.,(c.code,field)
    field['source'] = oblique['url']
    result = dict(primary=field)
    if key=='mercedes':
        rim = surfaces[1][15:21].reshape(-1,3)
        p = frontal(rim,FRONT)+[600.,0.]
        extent = np.rint(np.r_[p.min(0),p.max(0)]).astype(int)
        goal = np.array([709,275,907,321])
        assert np.max(abs(extent-goal))<=3,(c.code,extent)
        result['ownerFront'] = dict(frame=[1200,750],observed=goal.tolist(),projected=extent.tolist())
    if key in SECOND or key=='audi':
        if key=='audi':
            assert AUDI_SOURCE==alt['url']
            width = 2700
            coords = [(s,'return',pts) for s,pts in AUDI_RIM.items()]
            extra = fits(rims(AUDI_LENS,1.),coords)
            assert extra['meanPx']<6. and extra['peakPx']<12.,extra
            result['secondCameraSameFrame'] = extra
        else:
            width,coords = SECOND[key]
        check = fits(rims(alt['lens'],width/alt['frame'][0]),coords)
        assert check['meanPx']<13. and check['peakPx']<45.,(c.code,check)
        check.update(source=alt['url'],width=width)
        result['alternate'] = check
    if key=='redbull':
        # The outer corner is a rolled shelf. Trace the projected eave
        # from the lip to its blend, not the lower edge behind it.
        delta = []
        for s,marks in RB_TOP.items():
            band = surfaces[s][15:31,:31]
            uv = project(alt['lens'],band.reshape(-1,3)).reshape(band.shape[:2]+(2,))
            uv *= 3200./alt['frame'][0]
            delta.extend(min(nearest(pt,line) for line in uv) for pt in marks)
        result['overhead'] = dict(source=alt['url'],width=3200,**statistics(delta))
    side = FLANK[key]
    matrix,origin,*_ = side_lens(c,side)
    boundary = surfaces[-1][10:21]@matrix.T+origin
    top,foot = SIDE[key]
    distances = [
        min(nearest(top,q[:37]) for q in boundary),
        min(nearest(foot,np.vstack((q[36:],q[:1]))) for q in boundary)]
    result['profile'] = dict(plate=side['plate'],row=side['row'],
                             edgeDistancePx=[round(float(x),3) for x in distances])
    return result


def paths(shell):
    ring = sample(shell)[0]
    entry,core = ring[10],ring[0]
    for j in (12,18,24):
        start = (entry[j]+entry[-j])*.5
        end = (core[j]+core[-j])*.5
        yield start,end

def axial(solid,shell):
    import step
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.gp import gp_Lin,gp_Dir
    results = []
    it = IntCurvesFace_ShapeIntersector()
    it.Load(solid,1.e-6)
    for start,end in paths(shell):
        dx,dy,dz = end-start
        distance = np.linalg.norm(end-start)
        ray = gp_Lin(step.point(*start),gp_Dir(float(dx),float(-dz),float(dy)))
        it.Perform(ray,-200.,distance+5.)
        assert it.IsDone()
        hits = sorted(it.WParameter(j+1) for j in range(it.NbPnt()))
        assert len(hits)==1 and abs(distance-hits[0])<1.e-5,(shell.group,distance,hits,start,end)
        results.append(round(hits[0],3))
    return results

def cuts(solid):
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS
    import step
    faces=[BRep_Tool.Surface_s(TopoDS.Face(f)) for f in step.shapes(solid,TopAbs_FACE)]
    skin,=[f for f in faces if f.IsUPeriodic()]
    errors=[]
    _,_,_,tail = skin.Bounds()
    end = skin.Value(0.,tail).X()
    assert end>1250.,end
    # The aft stations differ by constructor. Probe every 25 mm while
    # on the actual imported skin, through the last complete interval.
    stations = list(range(25,int(end+1.e-6)+1,25))
    for x in stations:
        _,_,lo,hi=skin.Bounds()
        for _ in range(42):
            v=(lo+hi)*.5
            if skin.Value(0,v).X()<x:
                lo=v
            else:
                hi=v
        section=skin.VIso((lo+hi)*.5)
        residual=max(abs(section.Pole(i).X()-x) for i in range(1,section.NbPoles()+1))
        assert residual<1.e-6 and section.IsClosed(),(x,residual)
        errors.append(residual)
    return dict(count=len(errors),lastX=stations[-1],tailX=round(end,3),maxResidualMm=max(errors))


def projected_area(rim):
    y,z = rim[:,1:].T
    return round(float(abs(y@np.roll(z,1)-z@np.roll(y,1))*.5),2)


def passage(c,shell,p,leaves):
    """Measure the display mesh before any occluders or shutter are installed."""
    v,f = part_mesh(shell)
    xyz = v[:,:3].astype('f',order='C')
    packed = np.rint(xyz[f]*8.).astype(np.int64)
    a,b,d = packed.transpose(1,0,2)
    assert np.all(np.any(np.cross(b-a,d-a),axis=1)),(c.code,shell.group,'packed collapse')
    scene = EmbreeScene()
    geometry = TriangleMesh(scene,xyz,f.astype('i'))
    for vane in leaves:
        w,tri = part_mesh(vane)
        a = w[tri.ravel(),:3].astype('f')
        b = w[tri[:,[1,2,0]].ravel(),:3].astype('f')
        hit = scene.run(a,b-a,output=1)
        direct = (hit['primID']>=0)&(hit['tfar']<=1.)
        assert direct.any(),(c.code,'loose radiator blade')
    through = []
    for start,end in paths(shell):
        length = float(np.linalg.norm(end-start))
        direction = (end-start)/length
        hit = scene.run((start-200.*direction)[None].astype('f'),direction[None].astype('f'),output=1)
        used = int(hit['primID'][0])
        actual = float(hit['tfar'][0])-200.
        assert len(f)-140<=used<len(f)-70 and abs(actual-length)<.01,(c.code,used,actual,length)
        through.append(round(actual,3))
    # The renderer duplicates a ring at each material transition. Probe
    # from the actual liner along the inward solid normal into the shell.
    ring = np.arange(1,11)[:,None]
    i = ring.copy()
    for limit,_ in shell.lining:
        i += (ring>limit*shell.data[1])
    indices = (72*i+np.arange(72)).ravel()
    assert np.allclose(v[indices,:3],p[1:11].reshape(-1,3))
    direction = -v[indices,3:6].astype('f',order='C')
    hit = scene.run(xyz[indices]+.025*direction,direction,output=1)
    wall = hit['tfar']+.025
    assert np.all(hit['primID']>=0) and float(wall.min())>3.,(c.code,'gap',wall.min())
    mouth,core = projected_area(p[10]),projected_area(p[0])
    assert 0.<core<mouth,(c.code,mouth,core)
    return dict(lipProjectionMm2=mouth,coreProjectionMm2=core,
                lipToCoreMm=through,wallProbes=len(wall),leastSeparationMm=round(float(wall.min()),3))


def assembly(c):
    a = Assembly()
    profile = PROFILES[c.id]
    track_body.pods(a,c,profile)
    frame = Assembly()
    track_body.nose(frame,c,profile)
    track_body.canopy(frame,c,profile)
    focus = ('Survival cell and nose','Cockpit surround','Engine cowling')
    parts = a.pieces+[p for p in frame.pieces if p.name in focus]
    assert all(any(p.name==k for p in parts) for k in focus)
    v,f,idx = points(c,parts)
    graph = contacts(v,f,idx,.12)
    count,labels = connected_components(graph,directed=False)
    if count!=1:
        root = labels[next(i for i,p in enumerate(parts) if p.name==focus[0])]
        raise ValueError((c.code,'open components',[p.name for i,p in enumerate(parts) if labels[i]!=root]))
    shells,surfaces,report = {},{},[]
    for group,s in ((3,-1),(4,1)):
        k, = [j for j,p in enumerate(parts) if p.name==SHELL and p.group==group]
        shell = parts[k]
        control,steps,around = shell.data
        assert (steps,around,control.shape[1])==(5,3,24)
        assert np.array_equal(control[8:],stations(c,s)),(c.code,'station mismatch')
        mate = [j for j,p in enumerate(parts) if p.name==BLADES and p.group==group]
        assert len(mate)>=7,(c.code,'vanes',len(mate))
        assert any(graph[k,j] and p.name=='Mirror stalk' and p.group==group for j,p in enumerate(parts)),(c.code,'mirror')
        shells[s] = shell
        surfaces[s] = sample(shell)[0]
        report.append(dict(group=group,lamellae=len(mate),**passage(c,shell,surfaces[s],[parts[j] for j in mate])))
    assert np.allclose(surfaces[-1][:30]*[1.,1.,-1.],surfaces[1][:30],atol=1.e-8,rtol=0.)
    assert report[0]['lamellae']==report[1]['lamellae']
    return shells,dict(code=c.code,localParts=len(parts),components=int(count),sides=report,
                       photos=optical(c,surfaces))


def verify_step(directory,c,shells):
    import step
    import verify
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Check
    path = directory/(c.code.replace(' ','-')+'.step')
    doc,tree,colours,groups,children = verify.open_assembly(path,c)
    tested = []
    for i,key in enumerate(('Sidepod left','Sidepod right'),1):
        shell = shells[-1 if i==1 else 1]
        part = children(groups[key])[f'{SHELL} {i:02d}']
        solid, = step.shapes(tree.GetShape_s(part),TopAbs_SOLID)
        step.check(solid)
        assert BRepAlgoAPI_Check(solid).IsValid(),(c.code,key)
        tested.append(dict(side=key,lipToCoreMm=axial(solid,shell),sections=cuts(solid)))
    return dict(file=path.name,sha256=sha256(path.read_bytes()).hexdigest(),tested=tested)


def run(output,directory=None):
    if not TRACK:
        raise ValueError('Set ATELIER_SERIES=track')
    files = ['track_sections.py','track_pods.py','bodywork.py','oblique.json',
             'support_views.json','bahrain.json']
    hashes = {name:sha256((ROOT/name).read_bytes()).hexdigest() for name in files}
    hashes['track_radiators.py'] = sha256(Path(track_radiators.__file__).read_bytes()).hexdigest()
    results = []
    for c in GRID:
        shells,row = assembly(c)
        if directory is not None:
            row['step'] = verify_step(directory,c,shells)
        print(c.code,row['photos']['primary']['meanPx'],'px',
              row['sides'][0]['leastSeparationMm'],'mm',flush=True)
        results.append(row)
    data = dict(cars=results,sha256=hashes,profileSource=BAHRAIN['source'],
        limitations='Visible edges only. Distances to traced edges depend on lens, pose and occlusion. '
                    'Projected areas are polygons in the transverse plane. Core depth and hidden surfaces are estimates. '
                    'Rays stop at the core plane. Wall separation measures the exterior envelope, not composite gauge.')
    output.write_text(json.dumps(data,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--step',type=Path,help='Directory of full Track AP214 assemblies')
    args = parser.parse_args()
    run(args.output,args.step)
