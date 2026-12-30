"""Check that the rear tube end disappears inside its foot.
Fixed X stations in the actual B-spline arm and the outer rebated pad.
Positive distance means the full tube section is inside the convex pad.
"""
import numpy as np
from geometry import periodic
from track_mould import basis,refine
from forebody_step_join import CARS,specific

def contours(part,x,beam):
    poles,knots=refine(part.data[0],part.seams)
    section=periodic(poles.shape[1],12)[0]
    first=np.linspace(0.,1.38 if beam else 1.,761)
    sample=basis(knots,first)[0]@poles[:,:,0]
    at=sample@section.T
    rates=np.diff(at,axis=0)*(-1 if beam else 1)
    assert np.all(rates>0.)
    rim=at[0].copy()
    if beam:at=at[::-1];first=first[::-1]
    assert np.all(x.min()>=at[0])
    points=np.array([np.interp(x,v,first)for v in at.T])
    k=np.arange(len(section))
    net=np.stack([(poles[:,:,j]@section.T).T for j in range(3)],axis=-1)
    for _ in range(3):
        a,b=basis(knots,points.ravel())
        z=a.reshape(*points.shape,-1)@net
        grad=(b.reshape(*points.shape,-1)@net)[...,0]
        points-=((z[...,0]-x)/grad).clip(-.01,.01)
        points=np.clip(points,0,knots[-1])
    return z.transpose(1,0,2),rim


def depth(parts,x):
    arm,=[p for p in parts if p.name=='Halo']
    pad,=[p for p in parts if p.name=='Halo foot' and p.data[0][:,:,2].mean()<0.]
    ring,limit=contours(arm,x,True)
    shell,_=contours(pad,x,False)
    assert np.all(ring[:,:,2]<0.)
    assert np.max(abs(shell[:,:,0]-x[:,None]))<.001
    u=shell[:,:,1:]
    edge=np.roll(u,-1,axis=1)-u
    normal=np.stack([edge[:,:,1],-edge[:,:,0]],axis=-1)
    normal*=np.sign(((u-u.mean(axis=1,keepdims=True))*normal).sum(axis=(1,2)))[:,None,None]
    normal/=np.linalg.norm(normal,axis=2,keepdims=True)
    offset=np.sum(normal*u,axis=2)
    # Check the half-planes are a valid representation of the pad at this X.
    assert np.max(u@normal.transpose(0,2,1)-offset[:,None,:])<.001
    delta=offset[:,None,:]-ring[:,:,1:]@normal.transpose(0,2,1)
    delta[x[:,None]>limit[None,:]+.000001]=np.inf
    return delta.min(axis=(1,2)),limit


def stop(parts):
    # Allow solid material aft of the collar bore (X=146), before the
    # field joint in the shroud (X=176). Maximise available cover.
    xx=np.arange(158.,172.1,.25)
    d,end=depth(parts,xx)
    assert xx[-1]<end.min()
    i=int(np.argmax(d))
    assert d[i]>.09
    return float(xx[i]),float(d[i])


def shorten(stock,x):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from forebody_arch import shapes,TopAbs_SOLID
    from step import check
    box=BRepPrimAPI_MakeBox(gp_Pnt(-2000.,-500.,350.),gp_Pnt(x,500.,1150.)).Shape()
    q=BRepAlgoAPI_Common(stock,box)
    assert q.IsDone()
    result,=shapes(q.Shape(),TopAbs_SOLID)
    check(result)
    return result


def scan(code):
    x=np.arange(74.,216.)
    parts=specific(CARS[code])
    d,last=depth(parts,x)
    a,b=stop(parts)
    print(code,'end',np.round([last.min(),last.max()],1),
          'insertion',a,'cover',round(b,4),
          'excess',round(max(0.,-float(d[x>a].min())),4),flush=True)


if __name__=='__main__':
    for k in CARS:scan(k)
