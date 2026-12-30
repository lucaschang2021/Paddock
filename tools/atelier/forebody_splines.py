"""Independent installed STEP checks. Always reopen the complete file,
read the actual named surface and invert the physical X position. Never
accept a successful export as a replacement for a readback.
"""
from pathlib import Path
from argparse import ArgumentParser
import os
os.environ.setdefault('ATELIER_SERIES','track')
import numpy as np
from forebody_release import GRID,code,read,save,hashfile
from verify import open_assembly
from step import shapes,check
from OCP.BRep import BRep_Tool
from OCP.TopAbs import TopAbs_SOLID,TopAbs_FACE
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from OCP.Geom import Geom_BSplineSurface

ISLANDS=('Survival cell and nose','Halo','Halo post','Halo fairing')

def points(s,v,n):
    lo,hi,_,_=s.Bounds()
    return np.array([s.Value(float(u),v).Coord()for u in np.linspace(lo,hi,n,endpoint=False)])

def surface_grade(s):
    tag=str(s.Continuity()).split('_')[-1]
    u,U,v,V=s.Bounds()
    samples=[v+(V-v)*f for f in (0.,.125,.33,.5,.66,.875,1.)]
    diff=max(s.Value(u,w).Distance(s.Value(U,w))for w in samples)
    return dict(degree=[s.UDegree(),s.VDegree()],poles=[s.NbUPoles(),s.NbVPoles()],
                continuity=tag,periodic=s.IsUPeriodic(),closure=diff,
                multiplicity=[max((s.UMultiplicity(i)for i in range(2,s.NbUKnots())),default=0),
                              max((s.VMultiplicity(i)for i in range(2,s.NbVKnots())),default=0)])

def area(yz):
    y,z=yz.T
    return abs(np.dot(y,np.roll(z,-1))-np.dot(z,np.roll(y,-1)))*.5

def detail(shapes_by_name,bank):
    s=shapes_by_name[ISLANDS[0]]
    u,U,v,V=s.Bounds()
    # Exterior branch only. Some of the shells curl into the nose inlet.
    t=np.linspace(v,V,2049)
    xx=np.array([s.Value(u,float(j)).X()for j in t])
    start=int(xx.argmin())
    a=xx[start:]
    assert min(np.diff(a))>0
    cuts={}
    for tag,ring in bank['new']['sections'].items():
        x=ring['x']
        n=start+int(np.searchsorted(a,x))
        assert start<n<len(t)
        lo,hi=t[n-1:n+1]
        for _ in range(42):
            mid=(lo+hi)*.5
            if s.Value(u,mid).X()<x:lo=mid
            else:hi=mid
        iso=s.VIso(float(mid))
        line=points(s,float(mid),1024)
        assert np.max(abs(line[:,0]-x))<.0001
        yz=line[:,1:]
        source=np.asarray(ring['edge'])
        # The rendering engine and STEP have opposite lateral axes.
        targets=[gp_Pnt(x,-y,z) for y,z in source]
        distances=[]
        for target in targets:
            query=GeomAPI_ProjectPointOnCurve(target,iso)
            assert query.NbPoints()>=1
            distances.append(query.LowerDistance())
        width,height=np.ptp(yz,axis=0)
        true_area=area(yz)
        first=np.asarray(bank['old']['sections'][tag]['edge'])
        A,B=area(first),area(source)
        err=max(distances)
        assert min(A,B,true_area)>100. and np.isfinite(err)
        cuts[tag]=dict(x=x,area=round(true_area,3),height=round(height,4),
                       width=round(width,4),minZ=round(yz[:,1].min(),4),
                       maxZ=round(yz[:,1].max(),4),controlArea=[round(A,3),round(B,3)],
                       samples=len(targets),worstMM=round(err,7),
                       p95MM=round(float(np.percentile(distances,95)),7),
                       extremumMM=round(max(abs(width-ring['w']),abs(height-ring['h'])),6))
    return cuts

def audit(c,root):
    key=code(c)
    path=root/(key+'.step')
    asset=hashfile(path)
    assert read(root/'Dimensions.json')[key]['sha256']==asset
    doc,t,_,groups,children=open_assembly(path,c)
    parts={}
    for group in groups.values():
        for title,label in children(group).items():
            name=title.rsplit(' ',1)[0]
            if name not in ISLANDS:continue
            assert name not in parts,title
            obj,=shapes(t.GetShape_s(label),TopAbs_SOLID)
            check(obj)
            faces=[BRep_Tool.Surface_s(TopoDS.Face(f))for f in shapes(obj,TopAbs_FACE)]
            active=[s for s in faces if isinstance(s,Geom_BSplineSurface)]
            s,=active
            parts[name]=s
    assert set(parts)==set(ISLANDS)
    grade={k:surface_grade(s)for k,s in parts.items()}
    cuts=detail(parts,read(root/'Sections.json')[key])
    assert len(cuts)==14 and asset==hashfile(path)
    maximum=max(q['worstMM']for q in cuts.values())
    print(key,'step',maximum,'limits',max(q['extremumMM']for q in cuts.values()),'continuity',
          [(n['continuity'],n['periodic'],round(n['closure'],7))for n in grade.values()],flush=True)
    return dict(sha256=asset,skins=grade,cuts=cuts)

def run(folder,subset):
    bank={code(c):audit(c,folder)for c in GRID if not subset or code(c)in subset}
    if not subset:
        assert len(bank)==11
        for key,car in bank.items():
            assert all(cut['worstMM']<.02 for cut in car['cuts'].values()),key
            assert all(s['periodic'] and s['closure']<1.e-5 for s in car['skins'].values())
        save(folder/'Checks'/'Splines.json',bank)
    else:
        for key,obj in bank.items():
            print(key,[(k,q['worstMM'])for k,q in obj['cuts'].items()])

if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('codes',nargs='*')
    o=p.parse_args()
    assert __debug__ and set(o.codes)<={code(c)for c in GRID}
    run(o.root,o.codes)
