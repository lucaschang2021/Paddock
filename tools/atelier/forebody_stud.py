"""A526 external quick-release heads and matching blind lands, in mm.

The external diameters and locations are estimated from photographs. Shaft,
thread and internal latch geometry are deliberately absent. Depth is for
separation and display only. Axes X, Y, Z are STEP longitudinal, lateral, up.
"""
import numpy as np
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.gp import gp_Pnt,gp_Dir,gp_Lin
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.TopAbs import TopAbs_REVERSED
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from forebody_arch import trim
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder,BRepPrimAPI_MakeRevol
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon,BRepBuilderAPI_MakeFace
from OCP.gp import gp_Ax1,gp_Ax2
from OCP.TopAbs import TopAbs_SOLID
from step import shapes,check


CODE='A526'
FIRST=1831
COUNT=6
TITLE='Quick release head'
LOCAL=tuple(range(FIRST-683,FIRST-683+COUNT))
PILOT=np.array([[50.6,195.2],[145.9,228.3],[338.4,283.1]])
RADIUS=10.80
DEPTH=3.6
HEAD_RADIUS=10.51


def cutter(p,v):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*(p-DEPTH*v)),gp_Dir(*v)),RADIUS,DEPTH+6.).Solid()


def head(p,v,i):
    # Each rim follows a local turned crown. The small centre well is
    # deliberately blind. No screw thread or inferred internal hardware.
    fall=(.89,.23,.19)[i%3]
    poly=[
        (0.,-DEPTH),(10.18,-DEPTH),(HEAD_RADIUS,-DEPTH+.32),
        (HEAD_RADIUS,-.71),(10.48,-.55),(10.39,-.4),(10.22,-.28),
        (10.04,-.24),(9.53,-.24),(9.27,-.32),(8.97,-.51),
        (8.63,-.53),(8.39,-.43),(8.16,-.19),(7.85,-.08),
        (4.40,-.07),(4.04,-.18),(3.58,-.48),(3.46,-.71),
        (3.46,-1.41),(3.24,-1.63),(0.,-1.63)]
    u,w=axes(v)
    m=BRepBuilderAPI_MakePolygon()
    for radius,level in poly:
        if level>-2.7:
            level-=fall*(radius/HEAD_RADIUS)**2
        m.Add(gp_Pnt(*(p+level*v+radius*u)))
    m.Close()
    assert m.IsDone()
    profile=BRepBuilderAPI_MakeFace(m.Wire(),True)
    assert profile.IsDone()
    rev=BRepPrimAPI_MakeRevol(profile.Face(),gp_Ax1(gp_Pnt(*p),gp_Dir(*v)),True)
    assert rev.IsDone()
    item,=shapes(rev.Shape(),TopAbs_SOLID)
    check(item)
    return item


def machine(base,centres):
    buttons=[head(p,v,j)for j,(p,v)in enumerate(centres)]
    tools=[cutter(p,v)for p,v in centres]
    skin=trim(base,tools)
    return skin,buttons


def field(body):
    cast=IntCurvesFace_ShapeIntersector()
    cast.Load(body,1.e-7)
    def emit(center,axis,end):
                cast.Perform(gp_Lin(gp_Pnt(*center),gp_Dir(*axis)),0.,float(end))
                assert cast.IsDone() and cast.NbPnt()
                f=cast.Face(1)
                frame=BRepLProp_SLProps(BRepAdaptor_Surface(f),cast.UParameter(1),cast.VParameter(1),2,1.e-7)
                v=np.array(frame.Normal().Coord())
                if f.Orientation()==TopAbs_REVERSED:v*=-1.
                return np.array(cast.Pnt(1).Coord()),v
    return emit


def axes(n):
    u=np.cross([0.,0.,1.],n)
    u/=np.linalg.norm(u)
    return u,np.cross(n,u)

def layout(base):
    ray=field(base)
    return [ray([s-2910.5,170.*sign,y],[0.,-sign,0.],130.)
            for sign in (-1.,1.)for s,y in PILOT]


def rate(body,tol):
    props=GProp_GProps()
    BRepGProp.VolumePropertiesGK_s(body,props,tol,True,True,False,False,False)
    return props.Mass()


def common(a,b):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    op=BRepAlgoAPI_Common(BRepBuilderAPI_Copy(a).Shape(),BRepBuilderAPI_Copy(b).Shape())
    assert op.IsDone()
    part,=shapes(op.Shape(),TopAbs_SOLID)
    check(part)
    return part

def equilibrate(body,base,centres,*,detail=False):
    """Integrate each local removal along the spot-facing spindle.

    A small difference of two whole-body volume estimates is ill-conditioned
    on this periodic loft. Use each tool intersection and a second estimate
    from annular quadrature on independent, bounded projection rays.
    """
    old,new=field(base),field(body)
    samples,weights=np.polynomial.legendre.leggauss(5)
    radii=(samples+1.)*.5*RADIUS
    n=16
    theta=(np.arange(n)+.5)*(2*np.pi/n)
    results=[]
    for j,(p,v)in enumerate(centres):
        u,w=axes(v)
        radials=np.cos(theta)[:,None]*u+np.sin(theta)[:,None]*w
        gap,stock,depths,lands=[],0.,[],[]
        for rad,wt in zip(radii,weights,strict=True):
            removed=[]
            for direction in radials:
                h=p+rad*direction+v*6.
                a,_=old(h,-v,16.)
                b,k=new(h,-v,16.)
                assert k@v>.999999,(j,k,v)
                depths.append(float((p-b)@v))
                removed.append(float((a-b)@v))
            stock+=wt*rad*np.pi*RADIUS*np.mean(removed)
        for direction in radials:
            h=p+(RADIUS+.035)*direction+v*6.
            a,_=old(h,-v,16.)
            b,_=new(h,-v,16.)
            gap.append(float(np.linalg.norm(a-b)))
            q,_=new(h-.07*direction,-v,16.)
            lands.append(float((b-q)@v))
        assert max(gap)<.00001 and min(lands)>1.62
        assert np.max(np.abs(np.array(depths)-DEPTH))<.000001
        rec=dict(index=j,volumeByRays=float(stock),rays=len(depths),depth=max(depths),installedLand=min(lands),
                 preserved=max(gap))
        if detail:
            exact=rate(common(base,cutter(p,v)),1.e-9)
            rec.update(volumeByIntersection=exact,delta=abs(stock-exact))
            assert rec['delta']<.025,rec
        print('Bore',j,round(stock,5),rec.get('delta'),min(lands),flush=True)
        results.append(rec)
    return results
