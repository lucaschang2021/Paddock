"""R26 nose inlet, guided by the Bahrain and race close-ups.

The four surfaces in the prior issue carry stable assembly IDs. Retain their
topology and the surrounding nose. Reset their centres to two symmetric
pairs and add the fifth vane on the centre plane. The clipped heights follow
the existing rolled inlet. Dimensions inside the recess are estimates.
"""
from dataclasses import replace
import numpy as np

NAME='Nose grille blade'
LOCAL=(980,981,982,983)
# Centre to centre, mm. The fifth blade lives on the longitudinal plane.
SPACING=7.05
CENTRES=(-2*SPACING,-SPACING,SPACING,2*SPACING,0.)
ROLE=6


def blade(original,z):
    assert original.name==NAME and original.kind=='skin'and original.material==ROLE
    net,steps,around=original.data
    assert net.shape==(4,12,3) and steps==3 and around==1
    points=net.copy()
    centre=.5*(points[0].mean(axis=0)+points[-1].mean(axis=0))
    beyond=abs(z)
    half=6.79 if beyond<1. else 6.65 if beyond<10. else 5.89
    points[:,:,1]=(points[:,:,1]-centre[1])*(half/8.4)+220.326
    points[:,:,2]=(points[:,:,2]-centre[2])*.915+z
    # Sweep the leading edge towards the rounded intake and expose a
    # narrower polished land. The end planes remain planar bearing faces.
    points[:,:,0]+=np.array([-.81,-1.15,-1.04,-.87])[:,None]
    assert np.max(np.ptp(points[:,:,1],axis=1))<1.e-6
    return replace(original,data=(points,steps,around))


def assembly(stock):
    assert tuple(i for i,p in enumerate(stock)if p.name==NAME)==LOCAL
    new=[blade(stock[i],z)for i,z in zip((*LOCAL,LOCAL[1]),CENTRES,strict=True)]
    assert all(p.group==0 for p in new)
    return new


def fit(parts):
    new=assembly(parts)
    for j,p in zip(LOCAL,new[:4],strict=True):parts[j]=p
    parts.append(new[-1])
    return parts
