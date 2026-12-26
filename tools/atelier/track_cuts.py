"""Transverse sections of the AP214 assemblies, in STEP millimetres.

Read named solids and their colours from the supplied STEP. Each plane
intersects the analytic OCCT boundary. A monotone transverse skin may use
a closed VIso only after verifying every pole is in the plane. Other parts
use an OCCT section operation. Closed curves are sampled for the viewer.

A separate optional fallback intersects triangles tessellated directly from
the same AP214 solid. It is marked 'mesh' on every resulting loop. Any open
chains, unresolved sections and zero-area tangencies are reported. Keep all
loops of each solid together with even-odd fill to preserve holes.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from time import perf_counter

os.environ.setdefault('ATELIER_SERIES','track')
for env in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','TBB_NUM_THREADS'):
    os.environ.setdefault(env,'1')

import numpy as np
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.Geom import Geom_BSplineSurface
from OCP.GeomAdaptor import GeomAdaptor_Curve
from OCP.gp import gp_Dir,gp_Pln,gp_Pnt
from OCP.Quantity import Quantity_Color,Quantity_TOC_sRGB
from OCP.TopAbs import TopAbs_SOLID,TopAbs_FACE,TopAbs_EDGE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ColorSurf
from assembly import GROUPS
from edition import TRACK
from grid import GRID
from step import shapes
from verify import open_assembly

JOIN = .002
PLANE = .002
EPS = .00001
FORMAT = 1


class SectionError(ValueError):
    pass


def digest(path):
    with path.open('rb') as stream:
        h = sha256()
        for block in iter(lambda:stream.read(1024*1024),b''):
            h.update(block)
    return h.hexdigest()


def rgb(colours,label):
    c = Quantity_Color()
    if not colours.GetColor_s(label,XCAFDoc_ColorSurf,c):
        raise ValueError('Uncoloured solid in the STEP assembly')
    return '#'+''.join(f'{round(x*255):02x}' for x in c.Values(Quantity_TOC_sRGB))


def bounds(body):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(body,box,False,False)
    return box.CornerMin().X(),box.CornerMax().X()


class TransverseSkin:
    """Recognise an open longitudinal B-spline skin with two plane ends."""
    def __init__(self,surface):
        self.skin = surface
        self.v0,self.v1 = surface.Bounds()[2:]
        p = np.array([[surface.Pole(i+1,j+1).X() for i in range(surface.NbUPoles())]
                      for j in range(surface.NbVPoles())])
        self.lo,self.hi = p.min(axis=1),p.max(axis=1)

    @classmethod
    def detect(cls,body):
        faces = list(shapes(body,TopAbs_FACE))
        if len(faces)!=3:
            return None
        surfaces = [BRep_Tool.Surface_s(TopoDS.Face(f)) for f in faces]
        splines = [s for s in surfaces if isinstance(s,Geom_BSplineSurface)
                   and s.IsUPeriodic() and not s.IsVPeriodic()]
        if len(splines)!=1 or sum(s.DynamicType().Name()=='Geom_Plane' for s in surfaces)!=2:
            return None
        return cls(splines[0])

    def curve(self,x):
        if not (self.hi[0]<x-EPS and self.lo[-1]>x+EPS):
            return None
        # Every longitudinal row lies to one side of the plane. A single
        # sign change guarantees at most one root on each axial meridian.
        k = int(np.argmax(self.hi>x+1.e-8))
        if self.lo[k:].min()<x-1.e-8:
            return None
        a,b = self.v0,self.v1
        for _ in range(44):
            m = (a+b)*.5
            if self.skin.Value(0.,m).X()<x:
                a = m
            else:
                b = m
        curve = self.skin.VIso((a+b)*.5)
        if not curve.IsClosed() or any(abs(curve.Pole(i+1).X()-x)>1.e-6 for i in range(curve.NbPoles())):
            return None
        return GeomAdaptor_Curve(curve)


def chord_error(q,a,b):
    u,v = b[1]-a[1],b[2]-a[2]
    dy,dz = q[1]-a[1],q[2]-a[2]
    t = min(1.,max(0.,(dy*u+dz*v)/max(1.e-20,u*u+v*v)))
    return math.hypot(dy-u*t,dz-v*t)


def sample_curve(curve,x,chord):
    samples = GCPnts_QuasiUniformDeflection(curve,chord*.76)
    if not samples.IsDone() or samples.NbPoints()<2:
        raise SectionError('curve-sampling')
    out = []
    off,max_error = 0.,0.
    def add(lo,a,hi,b,depth=0):
        nonlocal off,max_error
        middle = (lo+hi)*.5
        m = curve.Value(middle).Coord()
        probes = (curve.Value((lo+middle)*.5).Coord(),m,curve.Value((hi+middle)*.5).Coord())
        off = max(off,abs(a[0]-x),abs(b[0]-x),*(abs(p[0]-x) for p in probes))
        err = max(chord_error(q,a,b) for q in probes)
        if err>chord:
            if depth>=15:
                raise SectionError('chord-tolerance')
            add(lo,a,middle,m,depth+1)
            add(middle,m,hi,b,depth+1)
        else:
            max_error = max(max_error,err)
            out.append(b[1:])
    a,lo = samples.Value(1).Coord(),samples.Parameter(1)
    out.append(a[1:])
    for j in range(2,samples.NbPoints()+1):
        b,hi = samples.Value(j).Coord(),samples.Parameter(j)
        add(lo,a,hi,b)
        a,lo = b,hi
    if off>PLANE:
        raise SectionError('plane-residual')
    return out,off,max_error


def boundary(body,skin,x,chord,approximation=True):
    curves = []
    operation = 'section'
    if skin is not None:
        iso = skin.curve(x)
        if iso is not None:
            curves.append(iso)
            operation = 'isocurve'
    if not curves:
        plane = gp_Pln(gp_Pnt(float(x),0.,0.),gp_Dir(1.,0.,0.))
        cut = BRepAlgoAPI_Section(body,plane,False)
        cut.SetRunParallel(False)
        cut.SetToFillHistory(False)
        cut.Approximation(approximation)
        cut.Build()
        if not cut.IsDone():
            raise SectionError('occt-section')
        for edge in shapes(cut.Shape(),TopAbs_EDGE):
            edge = TopoDS.Edge(edge)
            if not BRep_Tool.Degenerated_s(edge):
                curves.append(BRepAdaptor_Curve(edge))
    paths = []
    error,offset = 0.,0.
    for curve in curves:
        path,delta,err = sample_curve(curve,x,chord)
        paths.append(path)
        error,offset = max(error,err),max(offset,delta)
    return paths,operation,error,offset


def triangulate(body,chord):
    mesh = BRepMesh_IncrementalMesh(body,chord*.55,False,.14,False)
    if not mesh.IsDone():
        raise SectionError('occt-triangulation')
    faces = []
    for f in shapes(body,TopAbs_FACE):
        location = TopLoc_Location()
        patch = BRep_Tool.Triangulation_s(TopoDS.Face(f),location)
        if patch is None:
            raise SectionError('missing-tessellation')
        transform = location.Transformation()
        pts = np.array([patch.Node(i+1).Transformed(transform).Coord() for i in range(patch.NbNodes())])
        tri = np.array([patch.Triangle(i+1).Get() for i in range(patch.NbTriangles())],int)
        if tri.size:
            faces.append(pts[tri-1])
    if not faces:
        raise SectionError('empty-tessellation')
    return np.concatenate(faces)


def mesh_slice(tri,x):
    left = tri[:,:,0]<x
    use = left.any(axis=1)&~left.all(axis=1)
    a = tri[use]
    b = np.roll(a,1,axis=1)
    crossing = (a[:,:,0]<x)!=(b[:,:,0]<x)
    p,q = a[crossing],b[crossing]
    t = (x-p[:,0])/(q[:,0]-p[:,0])
    v = (p[:,1:]+t[:,None]*(q[:,1:]-p[:,1:])).reshape(-1,2,2)
    return [[tuple(a),tuple(b)] for a,b in v if math.dist(a,b)>1.e-8]


def closed_points(chain):
    points = []
    for y,z in chain[:-1]:
        if not math.isfinite(y+z):
            raise SectionError('non-finite')
        pt = [round(float(y),3),round(float(z),3)]
        if not points or pt!=points[-1]:
            points.append(pt)
    if len(points)>1 and points[0]==points[-1]:
        points.pop()
    area2 = sum(a*d-b*c for (a,b),(c,d) in zip(points,points[1:]+points[:1]))
    if len(points)<3 or abs(area2)<1.e-6:
        return None
    if area2<0:
        points.reverse()
    start = min(range(len(points)),key=points.__getitem__)
    return points[start:]+points[:start]


def stitch(paths):
    """Follow unordered edges, joining only endpoints within two micrometres."""
    active = {}
    bins = {}
    def key(p):
        return math.floor(p[0]/JOIN),math.floor(p[1]/JOIN)
    for i,path in enumerate(paths):
        if len(path)<2 or max(math.dist(p,path[0]) for p in path)<1.e-8:
            continue
        active[i] = path
        for j in (0,-1):
            bins.setdefault(key(path[j]),[]).append((i,j))
    loops = []
    largest = 0.
    while active:
        _,path = active.popitem()
        chain = list(path)
        while math.dist(chain[-1],chain[0])>JOIN:
            q = chain[-1]
            a,b = key(q)
            candidates = []
            for u in (a-1,a,a+1):
                for v in (b-1,b,b+1):
                    for i,j in bins.get((u,v),()):
                        if i in active:
                            d = math.dist(active[i][j],q)
                            if d<=JOIN:
                                candidates.append((d,i,j))
            if not candidates:
                raise SectionError('open-chain')
            gap,i,j = min(candidates)
            largest = max(largest,gap)
            path = active.pop(i)
            chain.extend(path[1:] if j==0 else path[-2::-1])
        largest = max(largest,math.dist(chain[0],chain[-1]))
        loop = closed_points(chain)
        if loop is not None:
            loops.append(loop)
    loops.sort(key=lambda p:(p[0][0],p[0][1],len(p)))
    return loops,largest


def issue(section,index,kind,detail):
    section['issues'].append(dict(part=index,kind=kind,detail=detail))


def reason(error):
    return str(error) if isinstance(error,SectionError) else type(error).__name__


def slice_part(body,index,lo,hi,sections,chord,stats,fallback):
    skin = TransverseSkin.detect(body) if len(sections)>1 else None
    tri = None
    for section in sections:
        x = section['x']
        tip = min(abs(x-lo),abs(x-hi))<=EPS
        method = 'brep'
        try:
            try:
                paths,operation,err,offset = boundary(body,skin,x,chord)
                loops,gap = stitch(paths)
                if not loops:
                    raise SectionError('empty-section')
            except Exception:
                if tip:
                    raise
                # On a tangent to a fillet the approximated intersection
                # can stop short of a trim edge. Ask OCCT a second time
                # without fitting a B-spline. Keep the SAME cutting plane
                # and the original join tolerance throughout.
                paths,operation,err,offset = boundary(body,None,x,chord,False)
                loops,gap = stitch(paths)
                if not loops:
                    raise SectionError('empty-section')
                stats['recovered'] += 1
            stats['operations'][operation] += 1
            stats['maxProbeErrorMm'] = max(stats['maxProbeErrorMm'],err)
            stats['maxPlaneResidualMm'] = max(stats['maxPlaneResidualMm'],offset)
        except Exception as exc:
            problem = reason(exc)
            if tip:
                issue(section,index,'tangent',problem)
                stats['tangencies'] += 1
                continue
            if not fallback:
                issue(section,index,'unresolved',problem)
                stats['unresolved'] += 1
                continue
            try:
                if tri is None:
                    tri = triangulate(body,chord)
                loops,gap = stitch(mesh_slice(tri,x))
                if not loops:
                    raise SectionError('empty-slice')
                method = 'mesh'
                issue(section,index,'fallback',problem)
                stats['fallbacks'] += 1
            except Exception as failure:
                issue(section,index,'unresolved',problem+' / '+reason(failure))
                stats['unresolved'] += 1
                continue
        stats['maxJoinGapMm'] = max(stats['maxJoinGapMm'],gap)
        for points in loops:
            section['loops'].append(dict(part=index,method=method,closed=True,points=points))
            stats['methods'][method] += 1
            stats['points'] += len(points)
    if tri is not None:
        BRepTools.Clean_s(body)


def extract(path,car,pitch=50,chord=.08,fallback=True,only=None):
    if not TRACK:
        raise ValueError('Set ATELIER_SERIES=track')
    if pitch<=0 or not .005<=chord<=.1:
        raise ValueError('Use positive pitch and a chord tolerance between 0.005 and 0.1 mm')
    start = perf_counter()
    h = digest(path)
    doc,tree,colours,labels,children = open_assembly(path,car)
    pieces,parts = [],[]
    for group,key in enumerate(GROUPS):
        for name,label in sorted(children(labels[key]).items()):
            body, = shapes(tree.GetShape_s(label),TopAbs_SOLID)
            lo,hi = bounds(body)
            pieces.append((body,lo,hi))
            parts.append(dict(group=group,name=name,rgb=rgb(colours,label)))
    x0 = min(a for _,a,_ in pieces)
    x1 = max(b for _,_,b in pieces)
    stations = list(range(math.ceil((x0-EPS)/pitch)*pitch,math.floor((x1+EPS)/pitch)*pitch+1,pitch))
    if only is not None:
        stations = sorted(set(only))
        if not stations or stations[0]<x0-EPS or stations[-1]>x1+EPS:
            raise ValueError('Selected station outside the assembly')
    sections = [dict(x=x,loops=[],issues=[]) for x in stations]
    stats = dict(parts=len(parts),stations=len(stations),recovered=0,methods=dict(brep=0,mesh=0),
                 operations=dict(section=0,isocurve=0),points=0,fallbacks=0,unresolved=0,
                 tangencies=0,maxJoinGapMm=0.,maxPlaneResidualMm=0.,maxProbeErrorMm=0.)
    last = -1
    for i,(body,lo,hi) in enumerate(pieces):
        if parts[i]['group']!=last:
            last = parts[i]['group']
            print(car.code,GROUPS[last],i,'/',len(parts),round(perf_counter()-start,1),'s',flush=True)
        active = [row for row in sections if lo-EPS<=row['x']<=hi+EPS]
        if active:
            slice_part(body,i,lo,hi,active,chord,stats,fallback)
    stats['loops'] = sum(stats['methods'].values())
    stats['issues'] = sum(len(row['issues']) for row in sections)
    for key in ('maxJoinGapMm','maxPlaneResidualMm','maxProbeErrorMm'):
        stats[key] = round(stats[key],8)
    if digest(path)!=h:
        raise ValueError('STEP changed while being sectioned')
    return dict(version=FORMAT,id=car.id,code=car.code,team=car.team,unit='mm',axis='X',
                stepSHA256=h,pitch=pitch,deflectionMm=chord,joinToleranceMm=JOIN,
                fallbackEnabled=fallback,selected=only is not None,
                xRange=[round(x0,4),round(x1,4)],groups=list(GROUPS),parts=parts,
                sections=sections,stats=stats)


# A classic external script works offline without an HTTP server.
# Each car has only one on-disk set of curves. Do not emit a second JSON
# beside the script. Validation reads the payload without executing JS.
CALLBACK = 'window.PaddockSections('


def read_file(path):
    raw = path.read_text(encoding='utf8').strip()
    if path.suffix=='.js':
        if not raw.startswith(CALLBACK) or not raw.endswith(');'):
            raise ValueError('Unexpected structure data in '+str(path))
        raw = raw[len(CALLBACK):-2]
    return json.loads(raw)


def generate(source,output,car,pitch=50,chord=.08,resume=False,fallback=True,browser=False):
    stem = car.code.replace(' ','-')
    path = source/(stem+'.step')
    target = output/(stem+('.js' if browser else '.json'))
    script = digest(Path(__file__))
    if resume and target.is_file():
        try:
            data = read_file(target)
            if (data['code']==car.code and data['version']==FORMAT and data['stepSHA256']==digest(path)
                and data['toolSHA256']==script and data['pitch']==pitch and data['deflectionMm']==chord
                and data['fallbackEnabled']==fallback and not data['selected'] and not data['stats']['unresolved']
                and len(data['sections'])==data['stats']['stations']):
                print(car.code,'verified existing sections',flush=True)
                return data['stats']
        except (ValueError,KeyError,TypeError):
            pass
    started = perf_counter()
    data = extract(path,car,pitch,chord,fallback)
    data['toolSHA256'] = script
    output.mkdir(parents=True,exist_ok=True)
    temporary = target.with_suffix(target.suffix+'.tmp')
    with temporary.open('w',encoding='utf8',newline='\n') as stream:
        if browser:stream.write(CALLBACK)
        json.dump(data,stream,ensure_ascii=False,separators=(',',':'),allow_nan=False)
        if browser:stream.write(');')
        stream.write('\n')
    temporary.replace(target)
    print(car.code,data['stats'],target.stat().st_size,'bytes',round(perf_counter()-started,2),'s',flush=True)
    return data['stats']


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path,help='Directory containing full Track STEP assemblies')
    parser.add_argument('output',type=Path)
    parser.add_argument('--pitch',type=int,default=50)
    parser.add_argument('--chord',type=float,default=.08)
    parser.add_argument('--cars',nargs='+',help='Team keys or hyphenated model codes')
    parser.add_argument('--resume',action='store_true',help='Skip complete cars with matching source, script and settings')
    parser.add_argument('--browser',action='store_true',help='Write one local script per car for the offline structure viewer')
    parser.add_argument('--strict',action='store_true',help='Disable triangulation fallback')
    args = parser.parse_args()
    selected = set(args.cars or [])
    unknown = selected-{key for c in GRID for key in (c.id,c.code,c.code.replace(' ','-'))}
    if unknown:
        parser.error('Unknown selections '+str(sorted(unknown)))
    errors = 0
    for c in GRID:
        if selected and not selected.intersection((c.id,c.code,c.code.replace(' ','-'))):
            continue
        stats = generate(args.source,args.output,c,args.pitch,args.chord,args.resume,not args.strict,args.browser)
        errors += stats['unresolved']
    if errors:
        raise SystemExit(f'{errors} unresolved part sections')


if __name__=='__main__':
    main()
