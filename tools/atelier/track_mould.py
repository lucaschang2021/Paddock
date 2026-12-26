"""Local knot insertion for real, radiused mould splits (millimetres).

Both B-rep and display use exactly the same refined control net. Unchanged
poles are never refitted. All added interior knots are simple: a cubic
skin retains C2 continuity on both lips and through the return. A split
represents the external reveal of a removable panel, not its hidden seal.
"""
from functools import lru_cache
import numpy as np

from geometry import unit


def basis(knots, t):
    """Cubic non-uniform basis and d/dv including the clamped end."""
    t=np.asarray(t,float).reshape(-1,1)
    k=np.asarray(knots,float)
    n=len(k)-4
    B=((t>=k[:-1]) & (t<k[1:])).astype(float)
    B[t[:,0]==k[-1],n-1]=1.
    for d in range(1,4):
        L=len(k)-d-1
        da=k[d:d+L]-k[:L]
        db=k[1+d:]-k[1:L+1]
        a=np.divide(B[:,:-1],da,where=da>0,out=np.zeros((len(t),L)))
        b=np.divide(B[:,1:],db,where=db>0,out=np.zeros_like(a))
        B=(t-k[:L])*a+(k[d+1:]-t)*b
    return B,3.*(a-b)


def spline(n):
    return np.r_[np.zeros(3),np.arange(n-2,dtype=float),np.full(3,float(n-3))]


def insert(p,k,t):
    # Boehm refinement. Do not introduce repeated internal knots at
    # features which happen to line up with an existing section.
    if np.min(np.abs(k-t))<1.e-7:return p,k
    j=int(np.searchsorted(k,t))-1
    if not 3<=j<len(p):raise ValueError('Reveal outside control lattice')
    q=np.empty((len(p)+1,*p.shape[1:]),float)
    q[:j-2]=p[:j-2]
    for i in range(j-2,j+1):
        a=(t-k[i])/(k[i+3]-k[i])
        q[i]=p[i-1]*(1.-a)+p[i]*a
    q[j+1:]=p[j:]
    return q,np.insert(k,j+1,t)


def parameter(p,k,target):
    """Follow the main direction, ignoring the return of a rolled lip."""
    x=p[:,:,0].mean(axis=1)
    if x[-1]<x[0]:
        x=-x
        target=-target
    uv=np.unique(k)
    stations=basis(k,uv)[0]@x
    j=np.flatnonzero((stations[:-1]<=target)&(stations[1:]>target))
    if not len(j):raise ValueError(('No station',target,stations))
    lo,hi=uv[j[0]:j[0]+2]
    for _ in range(30):
        mid=(lo+hi)*.5
        if (basis(k,[mid])[0]@x)[0]<target:lo=mid
        else:hi=mid
    return (lo+hi)*.5


def refine(p,seams,axis=0):
    if axis:p=np.roll(p,-axis,axis=2)
    k=spline(len(p))
    for x,width,depth in seams:
        t=parameter(p,k,x)
        speed=abs((basis(k,[t])[1]@p[:,:,0].mean(axis=1))[0])
        if speed<1.:raise ValueError('Ill-conditioned mould station')
        scale=.5*width/speed
        for a in (-2.7,-1.54,-1.08,-.82,-.56,0.,.56,.82,1.08,1.54,2.7):
            q=t+a*scale
            # Keep each interval wide enough to survive the 1/8 mm
            # mobile vertex grid. Avoid a near-duplicate old section.
            if np.min(abs(k-q))*speed>.26:p,k=insert(p,k,q)
        u=(k[1:-3]+k[2:-2]+k[3:-1])/3
        f=np.interp(abs(u-t)/scale,[0.,.55,.82,1.14,1.48],[1.,1.,.875,.044,0.])
        ix=np.flatnonzero(f>0.)
        q=p[ix,:,1:3]
        tan=np.roll(q,-1,axis=1)-np.roll(q,1,axis=1)
        outer=unit(np.stack((tan[:,:,1],-tan[:,:,0]),axis=2))
        sense=(outer*(q-q.mean(axis=1,keepdims=True))).sum((1,2))
        outer*=np.sign(sense)[:,None,None]
        # Only displace the support of the rebate, in normal section.
        p[ix,:,1:3]-=outer*(f[ix]*depth)[:,None,None]
    return (np.roll(p,axis,axis=2) if axis else p),k


@lru_cache(maxsize=96)
def parameters(knots,steps,axial):
    unique=np.unique(knots)
    d=np.diff(unique)
    # Retain the base tessellation and the front throat lining indices.
    samples=np.where(d>.13,steps,np.where(d>.004,3,2))
    # Resolve each lip as finely as possible without quantizing two
    # adjacent rings into one 0.125 mm phone coordinate. Parameter
    # spacing alone over-subdivides short parts such as the cheek pads.
    span=np.abs(np.diff(basis(knots,unique)[0]@np.asarray(axial)))
    limit=np.maximum(1,np.floor(span/.158).astype(int))
    samples=np.where(d<.9999,np.minimum(samples,limit),samples)
    q=np.concatenate([np.linspace(u,v,n,endpoint=False) for u,v,n in
                      zip(unique,unique[1:],samples)]+[unique[-1:]])
    return q


@lru_cache(maxsize=96)
def stations(knots,steps,axial):
    return basis(knots,parameters(knots,steps,axial))


# Signed X offset from the front axle. Inferred from the seam / sensor
# base and upper pickup in the oblique photograph. Depth is illustrative.
BULKHEAD={
    'mercedes':(-188,3.05,2.1), 'ferrari':(-216,3.15,2.3),
    'mclaren':(-157,3.3,2.4), 'redbull':(-207,3.0,2.15),
    'aston_martin':(-226,3.1,2.35), 'alpine':(-162,3.0,2.05),
    'williams':(-139,3.45,2.36), 'rb':(-171,3.32,2.45),
    'haas':(-192,3.32,2.32), 'audi':(-247,3.6,2.6),
    'cadillac':(-158,3.48,2.52),
}


# External, removable aft cover joint. Stations are layout estimates, set
# behind the airbox and clear of the return of the outlet. No change to
# the principal hoop, the silhouette, or the heat exchanger underneath.
COVER={
    'mercedes':1006.,'ferrari':891.,'mclaren':978.,'redbull':1074.,
    'aston_martin':920.,'alpine':996.,'williams':940.,'rb':1050.,
    'haas':1173.,'audi':984.,'cadillac':1085.,
}


def cover(a,c):
    for p in a.pieces:
        if p.name=='Engine cowling':
            p.seams=((COVER[c.id],2.82,1.54),)
        elif p.name=='Headrest cheek':
            p.seam_axis=1
            p.seams=((p.data[0][-1,:,1].mean()-26.,2.5,1.48),)
        elif p.name=='Halo foot':
            p.seams=((176.,2.36,1.12),)


def form(a,c):
    cover(a,c)
    body=next(p for p in a.pieces if p.name=='Survival cell and nose')
    x,w,d=BULKHEAD[c.id]
    body.seams=((c.front+x,w,d),)
    from track_hardware import front
    front(a,c,body,c.front+x)
    from track_hardware import link_fittings
    link_fittings(a)
