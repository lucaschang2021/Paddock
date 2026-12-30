"""Cut and verify the removable rear clevis in millimetres, +Z up."""
import math
import numpy as np
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Common
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder,BRepPrimAPI_MakePrism
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon,BRepBuilderAPI_MakeFace
from OCP.TopAbs import TopAbs_SOLID
from OCP.gp import gp_Ax2,gp_Dir,gp_Vec
from step import point,check,build,shapes
from geometry import sample,unit
from forebody_rear import axis,candidate
from forebody_seats import mass

def frame(v,cls=gp_Dir):
    return cls(float(v[0]),float(-v[2]),float(v[1]))

def tube(a,b,r):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(point(*a),frame(b-a)),r,float(np.linalg.norm(b-a))).Solid()

def prism(pts,v):
    wire=BRepBuilderAPI_MakePolygon()
    for p in pts:wire.Add(point(*p))
    wire.Close()
    face=BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    cast=BRepPrimAPI_MakePrism(face,frame(v,gp_Vec)).Shape()
    part,=list(shapes(cast,TopAbs_SOLID))
    return part

def saddle(q,n,u,v):
    """One tangential U slot, no ledge where the end mill leaves the slot."""
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire,BRepBuilderAPI_MakeEdge
    r=14.65
    a,b,t,c,d=[point(*(q-n*8.05+u*l+v*h))
               for l,h in ((-68.,-r),(0.,-r),(r,0.),(0.,r),(-68.,r))]
    arc=GC_MakeArcOfCircle(b,t,c)
    assert arc.IsDone()
    wire=BRepBuilderAPI_MakeWire()
    for edge in (BRepBuilderAPI_MakeEdge(a,b),BRepBuilderAPI_MakeEdge(arc.Value()),
                 BRepBuilderAPI_MakeEdge(c,d),BRepBuilderAPI_MakeEdge(d,a)):
        wire.Add(edge.Edge())
    face=BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    cast=BRepPrimAPI_MakePrism(face,frame(16.1*n,gp_Vec)).Shape()
    part,=shapes(cast,TopAbs_SOLID)
    return part

def hexagon(a,b,r):
    u=unit(b-a)
    x=unit(np.cross(u,np.array([0.,1.,0.])))
    y=np.cross(x,u)
    corners=np.array([r*(math.cos(i*math.pi/3.)*x+math.sin(i*math.pi/3.)*y) for i in range(6)])
    flat=[a+v+.062*(p-v) for i,v in enumerate(corners) for p in (corners[i-1],corners[(i+1)%6])]
    return prism(flat,b-a)

def cut(s,tool,n,tiny=0.):
    op=BRepAlgoAPI_Cut(s,tool)
    if not op.IsDone():raise ValueError((n,'cut failed'))
    parts=sorted(shapes(op.Shape(),TopAbs_SOLID),key=mass,reverse=True)
    if not parts or (len(parts)>1 and sum(map(mass,parts[1:]))>tiny):
        raise ValueError((n,'Expected one usable casting',[round(mass(x),3)for x in parts]))
    check(parts[0])
    return parts[0]

def overlap(a,b):
    q=BRepAlgoAPI_Common(a,b)
    if not q.IsDone():raise ValueError('Interference test failed')
    return sum(mass(t) for t in shapes(q.Shape(),TopAbs_SOLID))

def machined(c,sign=1):
    blank=candidate(c,sign)
    raw=[build(p,0)for p in blank]
    bodies=list(raw)
    p,q=axis(c,sign)
    u=unit(q-p)
    n=unit(np.array([abs(u[2]),0.,-sign*u[0]]))
    v=np.cross(n,u)
    bodies[3]=hexagon(q-u*44,q-u*37,13.)
    bodies[11]=hexagon(q-n*28,q-n*24,8.6)
    # Counterbored adjustment socket and journal in the small end.
    bodies[8]=cut(raw[8],hexagon(q+n*25.25,q+n*29.,4.05),'socket')
    bodies[5]=cut(raw[5],raw[9],'shank')
    bodies[9]=cut(raw[9],tube(q-n*20,q+n*20,8.1),'eye')
    bodies[10]=cut(raw[10],tube(q-n*20,q+n*20,5.8),'bushing')
    # Open slot extends towards the inboard rod along the load line.
    # A rolled bottom leaves the cheeks connected below the pin.
    side=cut(raw[6],saddle(q,n,u,v),'saddle')
    bodies[6]=cut(side,tube(q-n*40,q+n*40,5.8),'bore')
    # The main stem seats into the inboard carrier.
    bodies[0]=cut(raw[0],raw[1],'inboard end',60.)
    for a in bodies:check(a)
    return blank,bodies

def broad(s):
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box
    b=Bnd_Box()
    BRepBndLib.AddOptimal_s(s,b,False,False)
    return np.array([(p.X(),p.Y(),p.Z())for p in (b.CornerMin(),b.CornerMax())])

def pairs(bodies):
    boxes=np.asarray([broad(b) for b in bodies])
    for i,s in enumerate(bodies):
        for j in range(i):
            if np.any(boxes[i,1]<boxes[j,0]-.012) or np.any(boxes[j,1]<boxes[i,0]-.012):continue
            yield i,j

def inspect(bodies):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    contacts=[]
    collisions=[]
    for i,j in pairs(bodies):
        a,b=bodies[i],bodies[j]
        ris=BRepExtrema_DistShapeShape(a,b)
        assert ris.IsDone()
        if ris.Value()>.005:continue
        volume=overlap(a,b)
        if volume>.001:
            collisions.append((i,j,round(volume,5)))
        else:
            contacts.append((i,j))
    return contacts,collisions

if __name__=='__main__':
    import sys
    from grid import GRID
    for c in GRID:
        code=c.code.replace(' ','-')
        if code not in sys.argv[1:]:continue
        print('Machining',code,flush=True)
        labels,stock=machined(c)
        contacts,collisions=inspect(stock)
        print(code,'contact',contacts,'clash',collisions,flush=True)
