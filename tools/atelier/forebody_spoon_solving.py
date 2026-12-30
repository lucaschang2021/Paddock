"""Reproduce the released A526 shoulder poles by constrained least squares.

Solve the height field using chordwise distance from the leading edge and
span stations, both in mm. These are bending proxies, not a certification
of surface continuity. Freeze the foot support and the whole return below.
The result is symmetric by construction, including the two centre rows.
"""
from dataclasses import replace
import numpy as np
from scipy.interpolate import CubicSpline
from geometry import axial,periodic

def polish(part,width=1.1,balance=2.24,fore=.93):
    net=part.data[0]
    # Pair support on each transverse side. Every other pole stays fixed.
    unlock=[(26+j,i)for j in range(7) for i in range(2,12 if j==0 else 10)]
    free=len(unlock)
    basis=np.zeros(net.shape[:2]+(free+1,),float)
    basis[:,:,0]=net[:,:,1]
    for col,(j,i) in enumerate(unlock):
        basis[j,i,col+1]=basis[51-j,i,col+1]=1.
    az=axial(len(net),8)[0]
    az=az[(az@net[:,0,2]>=-10.)&(az@net[:,0,2]<=200.)]
    au=periodic(28,6)[0][:78]
    q=np.einsum('yi,xj,ijc->yxc',az,au,basis,optimize=True)
    grid=az@net[:,:,0]@au.T
    x=np.arange(2.,107.,2.)
    z=az@net[:,0,2]
    ars=[]
    for u,line in zip(grid,q):
        cut=u[:8].argmin()
        h=CubicSpline(u[cut:],line[cut:])
        ars.append([h(u[cut]+x,n)for n in range(3)])
    y,dy,dx=np.stack(ars).transpose(1,0,2,3)
    def sub(t):return np.gradient(t,z,axis=0)
    xx,zz,xz=dx,sub(sub(y)),sub(dy)
    center=min(range(len(z)),key=lambda j:abs(z[j]))
    xp,zp=np.meshgrid(x,z)
    def hold(v):
        a=v.copy()
        a[...,0]=0.
        return a
    def weight(t,w):
        return (t*w[...,None]).reshape(-1,free+1)
    terms=[weight(zz,550.*width*(.92+.08*xp/120.)),
           weight(xz,320.*width*np.clip(xp/12.,.16,1.)),
           weight(xx,391.*fore*np.clip((xp-4.)/18.,0.,1.)**2),
           weight(hold(y),.53+10.*balance*np.exp(-.5*(zp/6.)**2)*np.clip((51.-xp)/18.,0.,1.)),
           weight(hold(y),np.clip((zp-123.)/60.,.0,1.)*.27),
           weight(hold(dy),np.clip((9.-xp)/7.,0.,1.)*7.5),
           np.eye(free+1)[1:]*.34]
    eq=np.vstack(terms)
    vals=np.linalg.lstsq(eq[:,1:],-eq[:,0],rcond=None)[0]
    v=net.copy()
    v[:,:,1]+=basis[:,:,1:]@vals
    def score(i):
        a=np.r_[1.,vals*i]
        mask=(xp>11.)&(zp>=0.)&(zp<100.)
        return [float(np.sqrt(np.mean((k@a)[mask]**2))*1000)for k in (xx,xz,zz)]
    return replace(part,data=(v,*part.data[1:])),np.round([score(0),score(1)],3)


def solve(plane):
    from forebody_spoon import form,spoon
    q,scores=polish(form(plane))
    assert np.allclose(q.data[0],spoon(plane).data[0],atol=6.e-9,rtol=0.)
    assert (scores[1]<scores[0]).all()
    return scores.tolist()
