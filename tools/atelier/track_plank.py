"""Inspection plank, three metrology bores and removable skid sectors.

Dimensions follow FIA 2026 §C3.6 and Appendix C2 §11 in mm. Static ride
height, XC / XPU datums, insert outlines and the fastener details are
estimates. The team's unpublished skid drawings are not replicated.
The same OpenCascade solids drive the STEP and display tessellations.
"""
from functools import lru_cache
import math
import numpy as np
from geometry import Piece

DATUM=36.
Z0=DATUM-10.
XR=1745.
# Estimated longitudinal cockpit and power-unit datums in this study.
XC=-106.
XPU=526.


def locations(xf):
    return (xf+500.,XC-710.,XPU+557.)


def screws(i,j):
    # The first sector faces aft. The two forward pieces have a third
    # socket on the leading assembly. All the inserts are mirrored.
    r=(35.,31.,28.)[i]
    a=j*120
    for deg in ([-38,0,38] if i==0 and j!=0 else [-31,31]):
        b=math.radians(a+deg)
        yield r*math.cos(b),r*math.sin(b)


def pieces(a,c):
    a.group=7
    a.pieces.append(Piece('Skid plank',7,21,'machined',('plank',c.front)))
    for i,x in enumerate(locations(c.front)):
        for j in range(3):
            a.pieces.append(Piece('Metal skid sector',7,7,'machined',('pad',x,i,j)))
            for x0,y0 in screws(i,j):
                # Native CAD system is +Z up. Display uses +Y up, -Z left.
                a.pieces.append(Piece('M6 recessed skid screw',7,6,'machined',('bolt',x+x0,y0)))


def solid(shape):
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    it=TopExp_Explorer(shape,TopAbs_SOLID)
    assert it.More()
    value=TopoDS.Solid(it.Current())
    it.Next()
    assert not it.More()
    return value


def cylinder(x,y,z,r,h,azimuth=0.,arc=360.):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2,gp_Pnt,gp_Dir
    b=math.radians(azimuth)
    axis=gp_Ax2(gp_Pnt(x,y,z),gp_Dir(0,0,1),gp_Dir(math.cos(b),math.sin(b),0))
    if arc==360:
        return BRepPrimAPI_MakeCylinder(axis,r,h).Shape()
    return BRepPrimAPI_MakeCylinder(axis,r,h,math.radians(arc)).Shape()


def prism(points,z,h):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon,BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Pnt,gp_Vec
    poly=BRepBuilderAPI_MakePolygon()
    for x,y in points:poly.Add(gp_Pnt(x,y,z))
    poly.Close()
    return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(poly.Wire()).Face(),gp_Vec(0,0,h)).Shape()


def entities(shape,kind,cast):
    from OCP.TopExp import TopExp_Explorer
    it=TopExp_Explorer(shape,kind)
    while it.More():
        yield cast(it.Current())
        it.Next()


def plank(xf):
    from OCP.BRep import BRep_Tool
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer,BRepFilletAPI_MakeFillet
    from OCP.TopAbs import TopAbs_VERTEX,TopAbs_EDGE,TopAbs_FACE
    from OCP.TopoDS import TopoDS
    def verts(s):
        return [BRep_Tool.Pnt_s(v) for v in entities(s,TopAbs_VERTEX,TopoDS.Vertex)]
    a,b,d,e=xf+430.,xf+690.,XR-1300.,XR-350.
    border=[(a,75.),(b,125.),(d,125.),(e,50.)]
    shape=prism(border+[(x,-y) for x,y in reversed(border)],Z0,10.)
    fillet=BRepFilletAPI_MakeFillet(shape)
    for edge in entities(shape,TopAbs_EDGE,TopoDS.Edge):
        u,v=verts(edge)
        if abs(u.Z()-v.Z())<9.9 or u.X()>e-.5:continue
        fillet.Add(25. if u.X()<b-.5 else 2000.,edge)
    shape=fillet.Shape()
    bottom=next(face for face in entities(shape,TopAbs_FACE,TopoDS.Face)
                if max(v.Z() for v in verts(face))<Z0+.01)
    bevel=BRepFilletAPI_MakeChamfer(shape)
    for edge in entities(bottom,TopAbs_EDGE,TopoDS.Edge):
        u,v=verts(edge)
        if min(u.X(),v.X())>e-.01:bevel.Add(100.,6.,edge,bottom)
        if max(u.X(),v.X())<a+.01:bevel.Add(12.,6.,edge,bottom)
    shape=bevel.Shape()
    for i,x in enumerate(locations(xf)):
        shape=BRepAlgoAPI_Cut(shape,cylinder(x,0.,Z0-1,outer(i)+.22,12.)).Shape()
    return solid(shape)


def outer(i):
    return (47.,43.,38.)[i]


def pad(x,i,j):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    def cut(s,tool):
        return BRepAlgoAPI_Cut(s,tool).Shape()
    shoe=cylinder(x,0.,Z0,outer(i),10.,j*120-59.56,119.12)
    slot=cylinder(x,0.,Z0-1.,17.,12.,180.+j*120)
    shoe=cut(shoe,slot)
    for dx,dy in screws(i,j):
        shoe=cut(shoe,cylinder(x+dx,dy,Z0-1.,3.25,12.))
        shoe=cut(shoe,cylinder(x+dx,dy,Z0-1.,6.52,7.5))
    return solid(shoe)


@lru_cache(maxsize=1)
def fastener():
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse,BRepAlgoAPI_Cut
    head=cylinder(0,0,Z0+2.8,5.96,3.7)
    neck=cylinder(0,0,Z0+6.,3.,12.)
    h=5./math.sqrt(3.)
    socket=prism([(h*math.cos(j*math.pi/3),h*math.sin(j*math.pi/3)) for j in range(6)],Z0+2.,3.12)
    return solid(BRepAlgoAPI_Cut(BRepAlgoAPI_Fuse(head,neck).Shape(),socket).Shape())


@lru_cache(maxsize=72)
def machined(kind,*args):
    from OCP.gp import gp_Vec,gp_Trsf
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    if kind=='plank':return plank(*args)
    if kind=='pad':return pad(*args)
    assert kind=='bolt'
    motion=gp_Trsf()
    motion.SetTranslation(gp_Vec(*args,0.))
    return solid(BRepBuilderAPI_Transform(fastener(),motion,True).Shape())


@lru_cache(maxsize=72)
def triangles(data):
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE,TopAbs_REVERSED
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    obj=machined(*data)
    BRepMesh_IncrementalMesh(obj,.125,False,.18 if data[0]!='bolt' else .45,False)
    rows,indices=[],[]
    start=0
    for face in entities(obj,TopAbs_FACE,TopoDS.Face):
        loc=TopLoc_Location()
        tess=BRep_Tool.Triangulation_s(face,loc)
        tr=loc.Transformation()
        nodes=[tess.Node(i+1).Transformed(tr) for i in range(tess.NbNodes())]
        v=np.array([(p.X(),p.Z(),-p.Y()) for p in nodes])
        f=np.array([tess.Triangle(i+1).Get() for i in range(tess.NbTriangles())],dtype='i')-1
        if face.Orientation()==TopAbs_REVERSED:f=f[:,::-1]
        q=v[f]
        n=np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0])
        n/=np.linalg.norm(n,axis=1,keepdims=True)
        sm=np.zeros_like(v)
        for j in range(3):np.add.at(sm,f[:,j],n)
        sm/=np.linalg.norm(sm,axis=1,keepdims=True)
        rows.append(np.column_stack((v,sm)))
        indices.append(f+start)
        start+=len(v)
    return np.vstack(rows),np.vstack(indices)


def part_mesh(piece):
    v,f=triangles(piece.data)
    return np.column_stack((v,np.full(len(v),piece.group*32+piece.material))),f.copy()
