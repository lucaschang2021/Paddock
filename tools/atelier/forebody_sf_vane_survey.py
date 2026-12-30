"""Measure the two outer corners of each SF-26 turning vane.

The opening supplies translation only for the two forward cameras. The
third, reverse view uses the housing contour, a coarse intake landmark,
and the near front hub and rim. Never fit a camera with the vane corners.
Soft edges at Suzuka limit the precision of the far-side observation.
"""
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull
from geometry import sample
from track_projection import project
from forebody_sf_survey import poses,CROWN,FILES
from forebody_sf_vanes import LIP,TABS
from forebody_wall_fit import digest

VIEW=(*FILES,'gp-ferrari-4.webp')
FILES_SHA=(
    'b5a99e88828a49f215f654d7921c6312ed9b40e8ea67ea5bd2dfe5f436312357',
    '51c4ce4c1d24bde82aaf41d7d9c7ab2fb9f08f33384d5fcfbbc1b91ee0809662',
    '050773c364df8c6b630413e61018ae2027426436c79290f1aefccf5a38f5fc4b',
)
PICKS=(
    ((1843.,340.75),(1875.,323.75),(2078.25,350.5),(2098.,333.25)),
    ((1729.,325.),(1740.,334.),(2064.,383.),(2075.,390.)),
    ((1039.,139.),(970.,137.)),
)
FRAMES=((1646,278,2186,494),(1581,260,2141,484),(854,0,1594,296))
HEAD=np.asarray([(1096,27),(1096,50),(1118,61),(1137,66),(1167,67),
                 (1130,14),(1156,13),(1190,13),(1310,16),(1427,18),(1451,22),
                 (1457,31),(1453,60),(1447,69),(1435,71),(1397,71),(1350,70)],float)


def reverse(parts):
    head=sample(parts[197])[0].reshape(-1,3)
    crown=sample(parts[LIP])[0][25,18]
    anchors=np.asarray([crown,[-1645.,353.,-920.],[-1645.,124.,-932.],[-1645.,582.,-908.]])
    marks=np.array([[1338.,159.],[1487.,1082.],[1464.,1412.],[1474.,758.]])
    tolerance=np.array([[7.,6.],[27.,20.],[55.,22.],[55.,22.]])
    def error(theta):
        uv=project(theta,head)
        hull=ConvexHull(uv).equations
        distances=(HEAD@hull[:,:2].T+hull[:,2]).max(1)
        delta=project(theta,anchors)-marks
        return np.r_[distances/4.5,(delta/tolerance).ravel()*2.,theta[2]/2.,(theta[3]-34)/21.,
                     (theta[1]-1.)/2.,(theta[4]-1.32)/.058]
    solution=least_squares(error,[32.,1.,.8,35.,1.32,1420.,936.],loss='soft_l1',f_scale=1.8,
                           bounds=([18,-5,-3,12,1.15,1250.,820.],[50,8,5,150.,1.58,1690.,1150.]))
    assert solution.success
    eye=solution.x
    residual=float(abs(solution.fun[:len(HEAD)]).mean()*4.5)
    assert residual<4.
    return eye,dict(headMeanPx=residual,anchors=anchors.tolist(),targets=marks.tolist(),
                    drift=(project(eye,anchors)-marks).tolist())


def tips(parts,view):
    out=[]
    for i in (TABS if view<2 else TABS[:1]):
        cap=sample(parts[i])[0][-1]
        out.extend(cap[[cap[:,0].argmin(),cap[:,0].argmax()]])
    return np.asarray(out)


def assess(old,new,work):
    axis,check=reverse(old)
    rows=[]
    for i,eye in enumerate((*poses(work),axis)):
        frame=VIEW[i]
        assert digest(work.parent/'shared'/'reference'/frame)==FILES_SHA[i]
        shift=project(eye,sample(old[LIP])[0][17])[18]-CROWN[i] if i<2 else np.zeros(2)
        row=dict(file=frame,sha256=FILES_SHA[i],rect=FRAMES[i],lens=eye.tolist(),
                 picked=PICKS[i],translation=shift.tolist())
        if i==2:row['housing']=check
        for name,parts in (('before',old),('after',new)):
            raw=project(eye,tips(parts,i))
            predicted=raw-shift
            dist=np.linalg.norm(predicted-PICKS[i],axis=1)
            row[name]=dict(raw=raw.tolist(),points=predicted.tolist(),errors=dist.tolist(),
                           meanPx=float(dist.mean()),maxPx=float(dist.max()),
                           rawMeanPx=float(np.linalg.norm(raw-PICKS[i],axis=1).mean()))
        a,b=row['before'],row['after']
        assert b['meanPx']<a['meanPx']*.62 and b['maxPx']<a['maxPx'],(a,b)
        rows.append(row)
    return rows
