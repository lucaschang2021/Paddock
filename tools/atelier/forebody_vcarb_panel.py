"""VCARB 03 right and left shoulder joints.

The outboard upper shoulder is a clamped/periodic bicubic surface. Trace
the front shut line on that surface only. The lower edge is occluded by
the sidepod in elevation. Do not project onto the sidepod at this point.
Coordinates are millimetres in the wheel survey, Y up.
"""
from hashlib import sha256
from dataclasses import replace
import numpy as np
from geometry import Assembly, unit

CODE='VCARB-03'
RAILS=(93,166)
EYE=np.array([593.9461201778435,231.01389748747619])
AXES=np.array([[593.7436177548637,231.01579791095983],[593.9435631067198,230.81027988331655],[593.9682061562013,231.007747688109]])-EYE
PHOTO='177938c739288adfb9824caffacf376b45332df2e0db9e02b68be0fef0f2528d'
# Read at 3x from the wheel-registered lateral shot. The original source
# is the second 250 px strip, not the resized image used in the desk.
TRACE=np.array([(285,155),(300,157),(312,161),(323,169),(330,178),
                (336,190),(340,205),(347,220),(355,232),(365,243),
                (379,251),(389,254)],float)
LOCKS=np.array([(325.,182.)])


def screen(xyz):
    return (xyz@AXES+EYE-[417.,39.])*3.


def evaluate(grid,uv):
    """Return the rail, both parametric derivatives and the outboard normal."""
    from scipy.interpolate import BSpline
    u,v=np.asarray(uv,dtype='d').reshape(-1,2).T
    assert np.all((u>0)&(u<14)&(v>0)&(v<9))
    axis=BSpline(np.r_[[0.]*3,np.arange(15),[14.]*3],np.eye(17),3)
    t=np.floor(v).astype(int)
    r=(v-t)[:,None]
    picks=(t[:,None]+np.arange(-1,3))%24
    shape=np.hstack([(1.-r)**3, 3*r**3-6*r**2+4, -3*r**3+3*r**2+3*r+1, r**3])/6.
    tangent=np.hstack([-(1-r)**2, 3*r**2-4*r, -3*r**2+2*r+1, r**2])/2.
    def point(w,f):
        sections=(w@grid.reshape(17,-1)).reshape(-1,24,3)
        return (sections[np.arange(len(v))[:,None],picks]*f[:,:,None]).sum(1)
    xyz=point(axis(u),shape)
    du=point(axis(u,nu=1),shape)
    dv=point(axis(u),tangent)
    normal=unit(np.cross(du,dv))
    normal*=np.sign(-normal[:,2:])
    return xyz,du,dv,normal


def register(grid,xy):
    uv=np.tile([5.9,3.72],(len(xy),1))
    for _ in range(9):
        p,du,dv,n=evaluate(grid,uv)
        grad=np.stack([du@AXES,dv@AXES],axis=2)*3.
        move=np.linalg.solve(grad,(xy-screen(p))[:,:,None])[:,:,0]
        uv+=np.clip(move,-1.1,1.1)
    p,du,dv,n=evaluate(grid,uv)
    assert np.max(abs(xy-screen(p)))<.0001
    return p,n,uv


def fit(grid, controls=15):
    from scipy.interpolate import BSpline, CubicSpline
    u=np.r_[0.,np.linalg.norm(np.diff(TRACE,axis=0),axis=1).cumsum()]
    t=np.linspace(0.,u[-1],321)
    line=CubicSpline(u,TRACE,bc_type='natural')(t)
    xyz,n,uv=register(grid,line)
    size=controls-3
    B=BSpline(np.r_[[0.]*3,np.arange(size+1),[float(size)]*3],np.eye(controls),3)
    knots=np.minimum(np.maximum(t/u[-1]*size,0.),size)
    target=xyz-n*.235
    matrix=B(knots)
    edge=target[[0,-1]]
    free=np.linalg.lstsq(matrix[:,1:-1],target-matrix[:,[0,-1]]@edge,rcond=None)[0]
    path=np.vstack([edge[0],free,edge[1]])
    diff=matrix@path-target
    assert np.linalg.norm(diff,axis=1).max()<.65
    lead,normal,_=register(grid,LOCKS)
    return path,lead[0],normal[0]

def extra(rail, mobile=False):
    # Re-solve on the original rail, never the lower radiator throat.
    assert rail.name=='Cockpit shoulder rail' and rail.group==3
    path,p,n=fit(rail.data[0])
    distance=np.linalg.norm(path-p,axis=1).min()
    assert distance>8.
    a=Assembly()
    for group,sign in ((3,1.),(4,-1.)):
        a.group=group
        mirror=np.array([1.,1.,sign])
        a.pipe('Shoulder service bead',8,path*mirror,1.29,n=8,steps=1 if mobile else 5,
               around=1 if mobile else 3)
        def pin(title,m,h,k,r1,r2,N):
            a.rod(title,m,(p+h*n)*mirror,(p+k*n)*mirror,r1,r2,n=N)
        pin('Shoulder cam seat',8,-1.50,.43,4.02,3.68,10 if mobile else 24)
        pin('Shoulder cam head',6,.43,1.,2.78,2.48,8 if mobile else 20)
        pin('Shoulder cam socket',8,.78 if mobile else .66,1.18 if mobile else .97,1.26,1.26,6)
    return a.pieces

FIRST=1124
COUNT=8


def put(car,items):
    assert car.id=='rb' and len(items)==FIRST
    a,b=(items[i] for i in RAILS)
    assert b.name==a.name=='Cockpit shoulder rail'
    # Later modules can supply the shoulder as a trimmed mesh. Solve
    # against its original B-spline net, prior to machining the Halo seat.
    from assembly import specific
    rails=specific(car)
    left,right=[rails[i] for i in RAILS]
    assert np.allclose(left.data[0]*np.array([1.,1.,-1.]),right.data[0],atol=1.e-7,rtol=0.)
    result=extra(left,True)
    assert len(result)==COUNT
    return items+result


def fingerprint(p):
    if p.kind=='skin':
        data=p.data[0]
    else:
        assert p.kind=='rod'
        a,b,r,h,n=p.data
        data=[*a,*b,r,h,n]
    return sha256(np.ascontiguousarray(data,dtype='<f8')).hexdigest()
