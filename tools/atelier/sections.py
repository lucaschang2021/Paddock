"""Transverse cuts through the actual AP214 left sidepod solids.

Sample the resulting OCCT curves only for the browser. The figures come
from the planar face, independently of the polyline used to draw it.
"""
from argparse import ArgumentParser
import csv
import hashlib
import json
import math
from pathlib import Path

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAdaptor import GeomAdaptor_Curve
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopoDS import TopoDS

from edition import TRACK
from grid import GRID
from step import planar, shapes
from verify import open_assembly

STATIONS = list(range(25,1626,25))
PART = 'Sidepod and radiator throat 01'


def stations(car):
    if not TRACK:
        return STATIONS
    from track_sections import stations as rings
    end = float(rings(car,-1)[-1][0][0])
    return [x for x in STATIONS if x<=end]


def cut(body, x, drawing):
    # Aft of the intake the X pole coordinate is constant on each
    # transverse row. Find the exact isocurve in the imported BSpline,
    # then check *every* control point lies on the requested plane.
    _,_,lo,hi = body.Bounds()
    for _ in range(42):
        v = (lo+hi)*.5
        if body.Value(0,v).X()<x:
            lo=v
        else:
            hi=v
    section = body.VIso((lo+hi)*.5)
    residual=max(abs(section.Pole(i).X()-x) for i in range(1,section.NbPoles()+1))
    assert residual<1e-6 and section.IsClosed(), (x,residual)
    face = planar(section)
    assert BRepCheck_Analyzer(face).IsValid(), x
    bounds = Bnd_Box()
    BRepBndLib.AddOptimal_s(face,bounds,False,False)
    lo,hi = bounds.CornerMin(),bounds.CornerMax()
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face,props,.0000001)
    area = props.Mass()
    points = GCPnts_QuasiUniformDeflection(GeomAdaptor_Curve(section), .045)
    assert points.IsDone()
    path = [points.Value(i).Coord()[1:] for i in range(1,points.NbPoints()+1)]
    assert math.dist(path[0],path[-1])<1e-6
    approx = abs(sum(a*d-b*c for (a,b),(c,d) in zip(path,path[1:]))*.5)
    assert area>0 and abs(approx-area)<area*.001, (x,area,approx)
    assert 0<lo.Y()<hi.Y()<800 and 0<lo.Z()<hi.Z()<800
    # Keep the true spline in the CAD file. A clamped, closed curve does
    # not rely on a viewer inferring the repeat count at a periodic seam.
    spline = section.Copy()
    first,last = section.FirstParameter(),section.LastParameter()
    spline.Segment(first,last)
    assert not spline.IsPeriodic() and not spline.IsRational() and spline.Degree()==3
    knots = [spline.Knot(i) for i in range(1,spline.NbKnots()+1) for _ in range(spline.Multiplicity(i))]
    poles = [spline.Pole(i).Coord() for i in range(1,spline.NbPoles()+1)]
    assert len(knots)==len(poles)+4 and math.dist(poles[0],poles[-1])<1e-6
    layer = f'X_{x:04d}'
    drawing.layers.add(layer,color=4 if x%100==0 else 8)
    record = drawing.modelspace().add_open_spline(poles, degree=3, knots=knots,dxfattribs={'layer':layer})
    record.dxf.flags = 9  # closed and planar
    record.dxf.extrusion = (1,0,0)
    return dict(x=x, yz=[[round(y,2),round(z,2)] for y,z in path[:-1]],
                width=round(hi.Y()-lo.Y(),2),height=round(hi.Z()-lo.Z(),2),
                outer=round(hi.Y(),2),bottom=round(lo.Z(),2),top=round(hi.Z(),2),
                area=round(area,2))


def sample(root, car):
    import ezdxf
    path = root/'STEP'/(car.code.replace(' ','-')+'.step')
    doc,tree,_,groups,children = open_assembly(path,car)
    part = children(groups['Sidepod left'])[PART]
    body, = shapes(tree.GetShape_s(part),TopAbs_SOLID)
    faces = [BRep_Tool.Surface_s(TopoDS.Face(f)) for f in shapes(body,TopAbs_FACE)]
    skin, = [f for f in faces if f.IsUPeriodic()]
    drawing = ezdxf.new('R2010',units=4)
    rows = [cut(skin,x,drawing) for x in stations(car)]
    drawing.set_modelspace_vport(height=1920,center=(0,0))
    view = drawing.viewports.get('*Active')[0]
    view.dxf.target = (825,400,340)
    view.dxf.direction = (1.25,-.96,.61)
    dxf = root/'DXF'/(path.stem+'-left.dxf')
    dxf.parent.mkdir(parents=True,exist_ok=True)
    drawing.saveas(dxf)
    restored = ezdxf.readfile(dxf)
    audit = restored.audit()
    assert not audit.has_errors and not audit.fixes and restored.units==4
    entities = list(restored.modelspace())
    assert len(entities)==len(rows)
    error = 0.
    for row,entity in zip(rows,entities):
        x = row['x']
        assert entity.dxftype()=='SPLINE' and entity.closed and entity.dxf.layer==f'X_{x:04d}'
        curve = entity.construction_tool()
        # Use a separate implementation of spline evaluation on the
        # serialized control net, with four probes per original span.
        _,_,lo,hi = skin.Bounds()
        for _ in range(42):
            v = (lo+hi)/2
            if skin.Value(0,v).X()<x:
                lo = v
            else:
                hi = v
        start,stop = skin.Bounds()[:2]
        for i in range(97):
            u = start+(stop-start)*i/96
            error = max(error,math.dist(curve.point(u),skin.Value(u,v).Coord()))
    assert error<1.e-5, error
    print(car.code,len(rows),'planes, max DXF deviation',round(error,9),'mm',flush=True)
    return dict(id=car.id,team=car.team,code=car.code,signature=car.signature,
                step=path.relative_to(root).as_posix(),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                dxf=dxf.relative_to(root).as_posix(),dxfError=error,dxfHash=hashlib.sha256(dxf.read_bytes()).hexdigest(),
                sections=rows)


def publish(root, cars):
    assert [item['id'] for item in cars]==[car.id for car in GRID]
    # Cache and generated pages are tied to the exact physical documents.
    for item,car in zip(cars,GRID):
        assert hashlib.sha256((root/item['step']).read_bytes()).hexdigest()==item['sha256']
        assert hashlib.sha256((root/item['dxf']).read_bytes()).hexdigest()==item['dxfHash']
        assert item['dxfError']<1e-5
        assert [row['x'] for row in item['sections']]==stations(car)
    shared = stations(max(GRID,key=lambda c:len(stations(c))))
    for i,x in enumerate(shared):
        items = [c['sections'][i] for c in cars if i<len(c['sections'])]
        assert all(r['x']==x for r in items)
        assert len({tuple(map(tuple,r['yz'])) for r in items})==len(items)
    curves = sum(len(c['sections']) for c in cars)
    reports = root/'Checks'
    reports.mkdir(parents=True,exist_ok=True)
    with (reports/'Sections.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        data = csv.writer(stream)
        data.writerow(['车队','车型','STEP 实体','X mm','宽度 mm','高度 mm','外缘 Y mm',
                       '下缘 Z mm','上缘 Z mm','单侧实体截面积 mm²'])
        for item in cars:
            for row in item['sections']:
                data.writerow([item['team'],item['code'],PART]+[row[k] for k in
                              ('x','width','height','outer','bottom','top','area')])
    evidence = dict(solid=PART,units='mm',stations=shared,curves=curves,
                    samplesPerCurve=97,comparisons=curves*97,
                    models=[{k:v for k,v in car.items() if k!='sections'} for car in cars])
    for model,car in zip(evidence['models'],GRID):
        model['planes'] = len(stations(car))
        model['lastX'] = stations(car)[-1]
    (reports/'Sections.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    payload = json.dumps(cars,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    assert '</' not in payload
    page = Path(__file__).with_name('sections.html').read_text(encoding='utf-8')
    page = page.replace('__COUNT__',str(curves))
    if TRACK:
        if not (root/'Checks/Models.csv').is_file():
            page=page.replace('<a href="Checks/Models.csv" download>整车尺寸 ↓</a>','')
        # The sidepod links stay useful even on a machine with only the CAD
        # set installed. Carry the pair over to the nearest whole-car cut.
        page=page.replace('href="Index.html"','href="../Index.html"')
        page=page.replace('Index.html#collection">赛车图鉴','Alignment.html">轮廓校准')
        page=page.replace('Paddock-Atelier.html">三维展厅','Structure.html">整车截面')
        page=page.replace("image.src='Studio/'","image.src='Structure/'").replace("+'-hero.png'","+'-intake.png'")
        page=page.replace('打开三维特写','查看同位置的整车截面')
        page=page.replace("    panel.querySelector('.photo').href='Paddock-Atelier.html?team='+c.id+'&view=11';",'')
        page=page.replace(" const x=+slider.value, idx=(x-25)/25;", """ const x=+slider.value, idx=(x-25)/25;
 pair.forEach((c,i)=>{
    const cut=Math.round(x/50)*50;
    const href='Structure.html#'+new URLSearchParams({car:c.code.replaceAll(' ','-'),view:'intake',
      compare:pair[1-i].code.replaceAll(' ','-'),x:cut});
    const link=panels[i].querySelector('.photo');
    link.href=href;
    link.title='查看整车对照 · X = '+cut+' mm';
 });""")
    (root/'Sections.html').write_text(page.replace('__SECTIONS__',payload),encoding='utf-8',newline='\n')
    print('PASS',evidence['curves'],'splines,',evidence['comparisons'],'DXF probe comparisons')


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--cache',type=Path,help='Reuse cuts only if both source and DXF match')
    args = parser.parse_args()
    models = []
    for team in GRID:
        target = args.cache/(team.id+'.json') if args.cache else None
        if target and target.is_file():
            row = json.loads(target.read_text(encoding='utf-8'))
            if all((args.root/row[k]).is_file() and
                   hashlib.sha256((args.root/row[k]).read_bytes()).hexdigest()==row[digest]
                   for k,digest in [('step','sha256'),('dxf','dxfHash')]):
                models.append(row)
                continue
        row = sample(args.root,team)
        models.append(row)
        if target:
            target.parent.mkdir(exist_ok=True,parents=True)
            target.write_text(json.dumps(row,ensure_ascii=False),encoding='utf-8')
    publish(args.root,models)
