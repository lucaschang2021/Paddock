"""A526 flared front mount and hollow foot trim, chassis axes in mm.

Extend the support aft where daylight exposes the distant wing. Preserve
its lower pickup and the wing and shell interfaces. Cut each independent
shoe around the local web in the CAD assembly.
"""
from dataclasses import replace
import numpy as np

CODE='A526'
LEGS=(978,992)
CUFFS=(1020,1033)
IDS=LEGS+CUFFS
TAIL=(0.,0.,0.,0.,49.,71.,77.,82.)
LEAD=(0.,0.,0.,6.1,7.4,-11.,-19.,-20.)


def foot(piece):
    net,n,m=piece.data
    assert net.shape==(8,14,3)
    a=net.copy();s=(a[:,:,0]-a[:,:,0].min(1)[:,None])/np.ptp(a[:,:,0],axis=1)[:,None]
    w=s*s*(3.-2.*s)
    dx=np.asarray(TAIL)[:,None]*w-np.asarray(LEAD)[:,None]*(1.-w)
    # Maintain the canted foot and blade lands as true planes.
    for i,section in enumerate(net):
        fit=np.linalg.lstsq(np.c_[section[:,[0,2]],np.ones(len(section))],section[:,1],rcond=None)[0]
        a[i,:,1]+=dx[i]*fit[0]
    a[:,:,0]+=dx
    return replace(piece,data=(a,n,m))


def collar(web,old):
    from geometry import axial
    poles=web.data[0]
    net,n,m=old.data
    assert old.name=='Pylon shoe return' and net.shape==(6,14,3)
    assert web.name=='Nose pylon'
    band=net.copy()
    tr=axial(len(poles),160)[0]
    loft=(tr@poles.reshape(len(poles),-1)).reshape(len(tr),14,3)
    targets=net[:,:,1].mean(1)
    assert np.all(np.diff(loft[:,:,1],axis=0)>0.)
    # Evaluate the same spline in the axial direction of the pylon.
    for j,lane in enumerate(loft.transpose(1,0,2)):
        for axis in (0,2):
            band[:,j,axis]=np.interp(targets,lane[:,1],lane[:,axis])
    # The return rolls off either shoulder of a shallow raised strip.
    width=np.array([.65,1.02,1.28,1.14,.94,.64])
    for axis,factor in ((0,1.45),(2,1.)):
        v=band[:,:,axis]
        v+=(v-v.mean(1,keepdims=True))*(2.*factor*width/np.ptp(v,axis=1))[:,None]
    return replace(old,data=(band,n,m))


def apply(car,parts):
    assert car.code==CODE and parts[964].name=='Main plane'
    out=parts.copy()
    for i,j in zip(LEGS,CUFFS,strict=True):
        assert parts[i].name=='Nose pylon' and parts[i].group==parts[j].group==1
        out[i]=foot(parts[i])
        assert np.array_equal(out[i].data[0][:3],parts[i].data[0][:3])
        out[j]=collar(out[i],parts[j])
    return out
