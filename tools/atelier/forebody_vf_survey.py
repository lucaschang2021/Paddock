"""Measure the rim and the two splitter centrelines against independent photographs.

All picks are native pixels. We retain the wheel camera without a refit.
We report its absolute drift as well as local errors relative to the intake.
"""
import json
from pathlib import Path
import numpy as np

from geometry import sample
from track_projection import project

HERE=Path(__file__).resolve().parent
FILES=('gp-haas-6.webp','bahrain-05-haas.webp')
# [row, left edge, right edge]. No picks behind the helmet or the halo.
PROFILE=(
    ((675,1541,1633),(684,1526,1647),(693,1515,1658),(702,1509,1666),
     (711,1499,1671),(720,1493,1675),(729,1489,1679),(738,1484,1683),(747,1480,1684)),
    ((517,1414,1514),(525,1409,1522),(533,1408,1524),(541,1407,1527),
     (549,1407,1529),(557,1406,1530),(565,1406,1531),(573,1412,1531),(581,1427,1526)))
DIVIDE=(
    ((702,1569,1609),(711,1565,1610),(720,1563,1612),(729,1558,1616),(738,1556,None)),
    ((517,1462,1482),(525,1460,1485),(533,1457,1488),(541,1454,1490),
     (549,1451,1494),(557,1447,1498),(565,1444,1501),(573,1442,1504)))
ORIGIN=((1588.,667.),(1469.,546.))


def lens(wide):
    if not wide:
        records=json.loads((HERE/'oblique.json').read_bytes())
        r,=[q for q in records if q['id']=='haas']
        pose=np.array(r['lens'],float)
        pose[4:]/=.24
    else:
        records=json.loads((HERE/'support_views.json').read_bytes())
        r,=[q for q in records if q['id']=='haas']
        assert r['file']==FILES[1]
        pose=np.array(r['lens'],float)
        pose[4:]*=2700/r['frame'][0]
    return pose


def screen(rim,wide):
    # Ring on the rounded return of the actual lip, upstream of both vanes.
    strip=sample(rim)[0]
    r=strip[np.argmin(strip[:,:,0].mean(axis=1))]
    assert r.shape==(72,3)
    uv=project(lens(wide),r)
    origin=(uv.min(0)+uv.max(0))*.5 if wide else uv[18]
    drift=origin-ORIGIN[wide]
    return uv-drift,drift


def limits(uv,level):
    u,v=uv,np.roll(uv,-1,axis=0)
    mask=(u[:,1]>level)!=(v[:,1]>level)
    a,b=u[mask],v[mask]
    assert len(a)==2
    return np.sort(a[:,0]+(level-a[:,1])*(b[:,0]-a[:,0])/(b[:,1]-a[:,1]))


def measure(old,new,vanes,wide):
    row=np.array(PROFILE[wide],float)
    targets=row[:,1:]
    report=[]
    for part in (old,new):
        p,drift=screen(part,wide)
        xs=np.array([limits(p,y)for y in row[:,0]])
        bias=xs-targets
        widths=xs[:,1]-xs[:,0]
        report.append(dict(drift=drift.round(4).tolist(),widths=widths.round(3).tolist(),
            errors=bias.round(3).tolist(),average=round(float(np.abs(bias).mean()),4),
            widthMAE=round(float(abs(widths-(targets[:,1]-targets[:,0])).mean()),4)))
    row=np.array(DIVIDE[wide],float)
    errors=[]
    absolute=[]
    for i,part in enumerate(vanes):
        axis=project(lens(wide),sample(part)[0].mean(1))[::-1]
        assert np.all(np.diff(axis[:,1])>0.)
        local=axis-drift
        for level,target in row[:,[0,i+1]]:
            if np.isnan(target):
                continue
            assert local[0,1]<=level<=local[-1,1]
            v=np.interp(level,local[:,1],local[:,0])
            errors.append(round(float(v-target),3))
            absolute.append(round(float(v+drift[0]-target),3))
    return dict(before=report[0],after=report[1],mean=round(float(np.abs(errors).mean()),4),
                splitterErrors=errors,horizontal=absolute,targets=PROFILE[wide],centres=DIVIDE[wide],
                anchor=ORIGIN[wide],file=FILES[wide],pose=lens(wide).tolist())
