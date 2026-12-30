"""Export coloured, named STEP assemblies from the original control nets.

This is an exterior study. Components meet and overlap at attachment surfaces.
The livery, metallic BRDF and printed markings live in the real-time viewer.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import numpy as np

from OCP.BRep import BRep_Tool, BRep_Builder
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Sewing)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepLib import BRepLib
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeRevol
from OCP.GProp import GProp_GProps
from OCP.Geom import Geom_BSplineCurve, Geom_BSplineSurface
from OCP.IFSelect import IFSelect_RetDone
from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_SHELL, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Shell
from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_DocumentTool
from OCP.collections import Array1_double, Array1_gp_Pnt, Array1_int, Array2_gp_Pnt
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt

from assembly import GROUPS, offset, shared, specific
from grid import GRID
from edition import TRACK
from geometry import turn_hub


def array(cls, values):
    result = cls(1,len(values))
    for i,x in enumerate(values):
        result.SetValue(i+1,x)
    return result


def knots(n,degree,periodic=False):
    count = n if periodic else n-degree
    multiplicity = [1]*(count+1)
    if not periodic:
        multiplicity[0] = multiplicity[-1] = degree+1
    return array(Array1_double,range(count+1)),array(Array1_int,multiplicity)


def planar(edge):
    wire = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(edge).Edge()).Wire()
    return BRepBuilderAPI_MakeFace(wire,True).Face()


def point(x,y,z):
    # Convert from Y-up rendering space to +Z-up engineering coordinates.
    return gp_Pnt(float(x),float(-z),float(y))


def skin_surface(rows,shift,closed=False,custom_knots=None):
    nv,nu = rows.shape[:2]
    degree = min(nv-1,3)
    poles = Array2_gp_Pnt(1,nu,1,nv)
    for j,ring in enumerate(rows,1):
        for i,(x,y,z) in enumerate(ring,1):
            poles.SetValue(i,j,point(x+shift,y,z))
    uk,um = knots(nu,3,True)
    if custom_knots is not None:
        distinct,multiplicity=np.unique(custom_knots,return_counts=True)
        vk=array(Array1_double,distinct.tolist())
        vm=array(Array1_int,multiplicity.tolist())
    else:
        vk,vm = knots(nv,degree,closed)
    return Geom_BSplineSurface(poles,uk,vk,um,vm,3,degree,True,closed)


def shapes(shape,kind):
    walk = TopExp_Explorer(shape,kind)
    while walk.More():
        yield walk.Current()
        walk.Next()


def build(piece,shift):
    if piece.kind=='machined':
        from track_plank import machined
        assert not shift
        return machined(*piece.data)
    if piece.kind in ('tyre','periodic'):
        surface=skin_surface(piece.data[0],shift,closed=True)
        face=BRepBuilderAPI_MakeFace(surface,1e-7).Face()
        shell=TopoDS_Shell()
        builder=BRep_Builder()
        builder.MakeShell(shell)
        builder.Add(shell,face)
        if not BRep_Tool.IsClosed_s(shell):
            raise ValueError('Open periodic skin')
        shell.Closed(True)
        solid=BRepBuilderAPI_MakeSolid(shell).Solid()
        if not BRepLib.OrientClosedSolid_s(solid):
            raise ValueError('Cannot orient periodic skin')
        return solid
    if piece.kind=='skin':
        poles,custom_knots=piece.data[0],None
        if piece.seams:
            from track_mould import refine
            poles,custom_knots=refine(poles,piece.seams,piece.seam_axis)
        s = skin_surface(poles,shift,custom_knots=custom_knots)
        sew = BRepBuilderAPI_Sewing(1e-5)
        sew.Add(BRepBuilderAPI_MakeFace(s,1e-7).Face())
        for end in s.Bounds()[2:]:
            sew.Add(planar(s.VIso(end)))
        sew.Perform()
        shells = list(shapes(sew.SewedShape(),TopAbs_SHELL))
        if len(shells)!=1 or not BRep_Tool.IsClosed_s(shells[0]):
            raise ValueError(f'Open surface, {sew.NbFreeEdges()} free edges')
        solid = BRepBuilderAPI_MakeSolid(TopoDS.Shell(shells[0])).Solid()
        if not BRepLib.OrientClosedSolid_s(solid):
            raise ValueError('Cannot orient closed solid')
        return solid
    if piece.kind=='rod':
        a,b,r0,r1,_ = piece.data
        x,y,z = b-a
        axis = gp_Ax2(point(a[0]+shift,a[1],a[2]),gp_Dir(x,-z,y))
        length = np.linalg.norm(b-a)
        if r0==r1:
            return BRepPrimAPI_MakeCylinder(axis,r0,length).Solid()
        return BRepPrimAPI_MakeCone(axis,r0,r1,length).Solid()
    x,y,z,sign,profile,_,smooth = piece.data
    x += shift
    outline = [point(*turn_hub((x+r,y,z+sign*depth),y,z,piece.camber))
               if piece.camber else point(x+r,y,z+sign*depth) for r,depth in profile]
    if smooth:
        spline = Geom_BSplineCurve(array(Array1_gp_Pnt,outline),*knots(len(outline),3,True),3,True)
        face = planar(spline)
    else:
        poly = BRepBuilderAPI_MakePolygon()
        for p in outline:
            poly.Add(p)
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire(),True).Face()
    axis = gp_Ax1(point(x,y,z),gp_Dir(0,-np.cos(piece.camber),-np.sin(piece.camber)))
    return BRepPrimAPI_MakeRevol(face,axis).Shape()


def check(solid):
    if solid.ShapeType()!=TopAbs_SOLID or not BRepCheck_Analyzer(solid).IsValid():
        raise ValueError('Invalid solid')
    if not all(BRep_Tool.IsClosed_s(shell) for shell in shapes(solid,TopAbs_SHELL)):
        raise ValueError('Open shell')
    volume = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid,volume)
    if not volume.Mass()>.001:
        raise ValueError('Non-positive volume')
    return volume.Mass()


def name(label,text):
    TDataStd_Name.Set_s(label,TCollection_ExtendedString(text))
    return label


def colour(car,m,part=None):
    rgb = {
        0:'282a2f',1:car.base,2:car.base,3:car.second,4:car.trim,5:'17171a',6:'373943',
        7:'c4c4be',8:'0c0c0f',9:car.second,10:car.second,11:car.second,12:'ff190b',
        13:car.second,15:car.base,17:car.base,18:car.trim,19:'27292e',20:'c7e914',21:'927059',
        23:'70868e',24:'6d6b68',25:'885d46',26:'313135',27:'152224',28:'918479',
        29:'def323' if car.id in ('ferrari','mclaren','aston_martin','alpine','williams') else '121315',
        30:car.second if car.id in ('mercedes','mclaren','redbull','audi','cadillac') else car.base
    }[m]
    if TRACK and part is not None:
        # Native STEP has part colours. Full printed film and lacquer
        # belong to the GLB and the shader, including multicolour rims.
        if part.group>=8 and m==4:
            rgb={'Drive lobe':'941619','Rim bright lip':'494c52',
                 'Centre lock':'81141c','Centre colour ring':'26282c',
                 'Lock witness':'78be49','Outboard disc':'17181c'}.get(part.name,'16181b')
            if car.id=='cadillac' and part.name=='Outboard disc':rgb='e4e3df'
            if car.id=='rb' and part.name=='Outboard disc':rgb='dadee7'
            if car.id in ('mclaren','redbull') and part.name=='Centre colour ring':rgb='cbee08'
        if part.name=='Cockpit shoulder rail':
            rgb=car.second if car.id in ('mercedes','cadillac') else car.base
        if car.id=='audi' and part.name in ('Outlet blade','R26 cooling gallery'):rgb='e42216'
    return Quantity_Color(*(x/255 for x in bytes.fromhex(rgb)),Quantity_TOC_sRGB)


def export(car,directory,*,inserts=None):
    document = TDocStd_Document(TCollection_ExtendedString('XmlXCAF'))
    tool = XCAFDoc_DocumentTool.ShapeTool_s(document.Main())
    colours = XCAFDoc_DocumentTool.ColorTool_s(document.Main())
    root = name(tool.NewShape(),f'Paddock - {car.team} {car.code} - exterior study')
    parts = shared()+specific(car)
    subassemblies = []
    origin = TopLoc_Location()
    for title in GROUPS:
        module = name(tool.NewShape(),title)
        name(tool.AddComponent(root,module,origin),title)
        subassemblies.append(module)
    numbers = Counter()
    # Optional local seating operations are keyed by the physical assembly
    # part index. The standard export retains its original construction.
    inserts = {} if inserts is None else inserts
    assert set(inserts) <= set(range(len(parts)))
    for index,p in enumerate(parts):
        try:
            solid = inserts[index] if index in inserts else build(p,offset(car,p.group))
            check(solid)
        except Exception as exc:
            raise ValueError(f'{car.code} {index} {GROUPS[p.group]} / {p.name}') from exc
        numbers[p.name] += 1
        title = f'{p.name} {numbers[p.name]:02d}'
        label = name(tool.AddShape(solid,False),title)
        colours.SetColor(label,colour(car,p.material,p),XCAFDoc_ColorGen)
        name(tool.AddComponent(subassemblies[p.group],label,origin),title)
    tool.UpdateAssemblies()
    path = directory/f'{car.code.replace(" ","-")}.step'
    writer = STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    if not writer.Transfer(document) or writer.Write(str(path))!=IFSelect_RetDone:
        raise ValueError(f'Cannot write {path}')
    # Validate the file that is actually delivered, not just the source shapes.
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path))!=IFSelect_RetDone or reader.TransferRoots()!=1:
        raise ValueError(f'Cannot transfer {path}')
    solids = list(shapes(reader.OneShape(),TopAbs_SOLID))
    if len(solids)!=len(parts):
        raise ValueError(f'{len(solids)} solids read, expected {len(parts)}')
    for i,solid in enumerate(solids):
        try:
            check(solid)
        except Exception as exc:
            raise ValueError(f'{car.code} failed STEP re-import at solid {i}') from exc
    print(f'{car.code}: {len(solids)} valid solids, {path.stat().st_size:,} bytes',flush=True)
    return dict(team=car.team,model=car.code,file=path.name,unit='mm',wheelbase=car.wheelbase,
                groups={k:sum(p.group==i for p in parts) for i,k in enumerate(GROUPS)},
                reimportedSolids=len(solids),parts=numbers)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--team',choices=[c.id for c in GRID])
    args = parser.parse_args()
    args.directory.mkdir(exist_ok=True,parents=True)
    reports = [export(c,args.directory) for c in GRID if not args.team or c.id==args.team]
    (args.directory/((args.team or 'Grid')+'.json')).write_text(json.dumps(reports,indent=2),encoding='utf-8')
