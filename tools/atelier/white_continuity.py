"""Independent curvature checks on the actual delivered AP214 skins.

LocalD2 is evaluated twice at the same knot, restricted to each adjoining
polynomial span. Include the periodic wrap, which matters at the shoulder.
These checks say nothing about continuity *between* separate components.
"""
import os
os.environ['ATELIER_SERIES']='track'
import json
from pathlib import Path
from argparse import ArgumentParser
from hashlib import sha256
import numpy as np

from OCP.BRep import BRep_Tool
from OCP.TopoDS import TopoDS
from OCP.TopAbs import TopAbs_FACE
from OCP.Geom import Geom_BSplineSurface
from OCP.gp import gp_Pnt,gp_Vec

from verify import open_assembly
from step import shapes
from grid import GRID

SHELLS=('Survival cell and nose','Sidepod and radiator throat','Engine cowling',
        'Headrest cheek','Halo foot','Halo','R26 cooling gallery',
        'Airbox horn','Intake upper flick','Intake curled fence','Intake end nib')


def local(s,u,v,i,j):
    p=gp_Pnt()
    args=[gp_Vec() for k in range(5)]
    s.LocalD2(u,v,i,i+1,j,j+1,p,*args)
    return [p.Coord(),*(x.Coord() for x in args)]


def limits(s):
    a,b=s.NbUKnots(),s.NbVKnots()
    u=np.array([s.UKnot(i) for i in range(1,a+1)])
    v=np.array([s.VKnot(j) for j in range(1,b+1)])
    # Compare both limits on each individual span of the crossing direction.
    for j,y in enumerate(.5*(v[:-1]+v[1:]),1):
        for i,x in enumerate(u[1:-1],1):
            yield local(s,x,y,i,j),local(s,x,y,i+1,j)
        yield local(s,u[-1],y,a-1,j),local(s,u[0],y,1,j)
    for i,x in enumerate(.5*(u[:-1]+u[1:]),1):
        for j,y in enumerate(v[1:-1],1):
            yield local(s,x,y,i,j),local(s,x,y,i,j+1)


def norm(x):
    return np.linalg.norm(x,axis=-1)


def check(s):
    assert s.UDegree()==s.VDegree()==3
    assert s.IsCNu(2) and s.IsCNv(2)
    data=np.array(list(limits(s)))
    p,u,v,uu,vv,uv=data.transpose(2,1,0,3)
    n=np.cross(u,v)
    regular=norm(n)/(norm(u)*norm(v))
    assert np.isfinite(data).all() and regular.min()>1.e-6
    n/=norm(n)[...,None]
    # Four in-plane directions, using the second fundamental form with
    # tangent-length normalisation to avoid a parameter-speed comparison.
    curv=[]
    for du,ddu in ((u,uu),(v,vv),(u+v,uu+vv+2*uv),(u-v,uu+vv-2*uv)):
        curv.append(np.sum(ddu*n,axis=-1)/np.sum(du*du,axis=-1))
    k=np.array(curv)
    assert np.isfinite(k).all()
    return dict(comparisons=len(data),knotCounts=[s.NbUKnots(),s.NbVKnots()],
                minSine=float(regular.min()),periodic=bool(s.IsUPeriodic()),
                maxGapMM=float(norm(p[0]-p[1]).max()),
                maxNormalDeg=float(np.degrees(2*np.arcsin(.5*norm(n[0]-n[1]))).max()),
                maxNormalCurvatureJumpPerMM=float(np.abs(k[:,0]-k[:,1]).max()))


def reflected_samples(s):
    """One copy of the U wrap. Two samples per span plus both end rims in V."""
    u=np.array([s.UKnot(i) for i in range(1,s.NbUKnots()+1)])
    v=np.array([s.VKnot(i) for i in range(1,s.NbVKnots()+1)])
    p,du,dv=gp_Pnt(),gp_Vec(),gp_Vec()
    samples=[]
    for i in np.r_[u[:-1],(u[1:]+u[:-1])*.5]:
        for j in np.r_[v,(v[1:]+v[:-1])*.5]:
            s.D1(i,j,p,du,dv)
            samples.append((p.Coord(),du.Crossed(dv).Normalized().Coord()))
    return np.asarray(samples)


def reflection(skins):
    """Distances between actual STEP samples. No model or pose registration."""
    from scipy.spatial import cKDTree
    p,n=np.concatenate(skins,axis=0).transpose(1,0,2)
    mirror=np.array([1.,-1.,1.])
    d,j=cKDTree(p).query(p*mirror)
    # Either parametric direction can be reversed on the paired face.
    # Measure tangent plane alignment and keep closed-solid orientation as
    # an independent check in the Blender readback.
    a=np.linalg.norm(n*mirror-n[j],axis=1)
    b=np.linalg.norm(n*mirror+n[j],axis=1)
    gap=np.degrees(2.*np.arcsin(np.minimum(a,b)*.5))
    assert np.isfinite(d).all() and np.isfinite(gap).all()
    return dict(samples=len(p),maxReflectedMM=float(d.max()),
                maxPlaneAngleDeg=float(gap.max()))


def measure(step,car):
    doc,tree,_,groups,children=open_assembly(step,car)
    readings={}
    parts={}
    for group in groups.values():
        for key,label in children(group).items():
            if key.rsplit(' ',1)[0] not in SHELLS:continue
            surfaces=[BRep_Tool.Surface_s(TopoDS.Face(f))
                      for f in shapes(tree.GetShape_s(label),TopAbs_FACE)]
            skin,=[s for s in surfaces if isinstance(s,Geom_BSplineSurface)]
            readings[key]=check(skin)
            name=key.rsplit(' ',1)[0]
            parts.setdefault(name,[]).append(reflected_samples(skin))
    return readings,{name:reflection(rows) for name,rows in parts.items()}


def run(root):
    results=[]
    for c in GRID:
        code=c.code.replace(' ','-')
        path=root/'STEP'/(code+'.step')
        data,paired=measure(path,c)
        extra={'ferrari':4,'redbull':2,'williams':4,'alpine':2,'aston_martin':4,'audi':6}
        assert len(data)==9+extra.get(c.id,0),(code,list(data))
        assert all(k+' 01' in data for k in SHELLS[:6])
        for key,r in data.items():
            assert r['periodic'] and r['maxGapMM']<1.e-6,(key,r)
            assert r['maxNormalDeg']<1.e-6 and r['maxNormalCurvatureJumpPerMM']<1.e-6,(key,r)
        count=sum(r['comparisons'] for r in data.values())
        print(code,len(data),count,paired['Halo'],flush=True)
        results.append(dict(car=code,step=sha256(path.read_bytes()).hexdigest(),surfaces=data,bilateral=paired))
    values=[r for car in results for r in car['surfaces'].values()]
    stats={k:max(r[k] for r in values) for k in ('maxGapMM','maxNormalDeg','maxNormalCurvatureJumpPerMM')}
    stats.update(skins=len(values),comparisons=sum(r['comparisons'] for r in values))
    mirrors=[r for car in results for r in car['bilateral'].values()]
    stats.update(mirrorSamples=sum(r['samples'] for r in mirrors),
                 maxReflectedMM=max(r['maxReflectedMM'] for r in mirrors),
                 maxPlaneAngleDeg=max(r['maxPlaneAngleDeg'] for r in mirrors))
    print(stats)
    for car in results:
        for name,r in car['bilateral'].items():
            assert r['maxReflectedMM']<.001 and r['maxPlaneAngleDeg']<.001,(car['car'],name,r)
    report=dict(scope='STEP internal bicubic patches. Midspan at every adjacent knot interval in U and V and at each U wrap. Normal curvature in U, V, U+V, U-V. Not a test of interfaces between independent solids or their trim caps. Bilateral probe reflects knot and midspan samples in Y=0 on the named STEP skins only, then measures nearest paired sample and unsigned tangent plane angle.',
                stats=stats,cars=results)
    (root/'White'/'Continuity.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n',encoding='utf8')


if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('track',type=Path)
    run(parser.parse_args().track)
