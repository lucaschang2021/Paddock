"""RB22 lower rail fitted in two projections.

Track axes in millimetres. Only the top leaf at each side is affected.
Do not rescale the entire three-piece assembly or move either stud.
The five new ordinates are an exterior estimate, not factory dimensions.
"""
from hashlib import sha256
import numpy as np

TOP=(319.,325.,335.,345.,331.)
LOCAL=(556,567)
PARENT=('77ea863498e655e99d44aea74054601acc2b02c121a73b98984ee62d21fafb90',
        '8915952b07e9f03ed6273cfbed09e909de4d218c5f1ba22314e480510240ad49')
# Side rail print centre, height above ground, width, height.
ART={'hardrock':(-636.,372.,121.,78.),
     'password':(-920.,411.,315.,61.),
     'carlyle':(-925.,523.,331.,46.)}
OLD={'hardrock':(-708.,385.,132.,83.),
     'password':(-939.,413.,281.,42.),
     'carlyle':(-936.,520.,338.,46.)}


def net(a):
    return sha256(np.ascontiguousarray(a)).hexdigest()


def stations(rows):
    assert [r[0]for r in rows]==[-980,-931,-655,-498,-422]
    assert [r[1]for r in rows]==[297,292,298,316,315]
    return tuple((x,lo,hi)for (x,lo,_),hi in zip(rows,TOP,strict=True))


def revised(c,parts):
    if c.id!='redbull':return parts
    from geometry import Assembly
    from track_boards import surfaces,panel
    lib=Assembly()
    lib.group=7
    rows=stations(surfaces(c)[2])
    updated=list(parts)
    for i,side,stock in zip(LOCAL,(-1,1),PARENT,strict=True):
        old=parts[i]
        assert (old.group,old.material,old.name)==(7,19,'Tyre wake board')
        assert old.kind=='skin'and net(old.data[0])==stock
        panel(lib,c,2,side,rows)
        p=updated[i]=lib.pieces[-1]
        a,b=old.data[0],p.data[0]
        assert a.shape==b.shape==(5,20,3)
        assert np.array_equal(a[:,:,0],b[:,:,0])
        assert np.max(abs(a[:,15]-b[:,15]))<1.e-9
    return updated


# Axial distances in the STEP frame, measured from the centre plane.
# Mounts stay on their original axes. The stepped land clears the
# sandwich inside the pocket and leaves an exposed ring on both stations.
def studs(i):
    assert i in LOCAL
    return ((i+1,-913.,308.39130434782606,841.2,816.25,844.7),
            (i+5,-520.,329.4777070063694,774.5,749.5,780.5))


def shank(p,side,index):
    from dataclasses import replace
    from scipy.interpolate import BSpline
    assert p.name=='Board hanger'and index in (1,5)
    spline=BSpline([0]*4+[1]*4,p.data[0],3)
    for u in (.25,.5,.75):spline=spline.insert_knot(u)
    points=spline.c
    assert points.shape==(7,12,3)
    # Two continuous cubic changes of section behind the lower decks.
    # The contact with the floor, height, X register and two terminal
    # tangents at the foot remain as drawn.
    bend=[10.,18.,16.,10.]if index==1 else [6.,11.,11.,6.8]
    points[3:,:,2]+=side*np.array(bend)[:,None]
    return replace(p,data=(points,6,2))
