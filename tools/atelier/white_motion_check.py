"""Sweep the actual front and rear wing parts, including the export pivots.

Two-way edge tests are confined to the wing clusters and the adjoining
nose and endwalls. Pins intentionally seat in their race. Report contacts
released as the stops open and check for newly intersecting part pairs.
"""
import os
os.environ['ATELIER_SERIES']='track'
from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np
from assembly import specific
from contacts import points
from grid import GRID
from white_kinematics import Rig,BLADE,TAILPLANE,UPPER_ONLY


def pairings(v,f,ids,tags):
    from track_links_check import ray_hits
    pairs=set()
    for active in ('FL','R','K','D'):
        left=np.isin(tags,list(active))
        right=~left
        for m,n in [(left,right),(right,left)]:
            if not m.any() or not n.any():continue
            pair=f[m][:,[0,1,1,2,2,0]].reshape(-1,2)
            select=pair[:,0]<pair[:,1]
            src=np.repeat(ids[m],3)[select]
            xa,xb=v[pair[select]].transpose(1,0,2)
            d,hit=ray_hits(v,f[n],xa,xb-xa)
            ii=d<1.
            z=ids[n][hit[ii]]
            pairs.update(zip(src[ii].tolist(),z.tolist()))
    return {tuple(sorted(p)) for p in pairs}


def test(car):
    parts=[p for p in specific(car) if p.group in (1,2) or p.name=='Survival cell and nose']
    v,f,ids=points(car,parts)
    v=v[:,:3].copy()
    collected=[v[np.unique(f[ids==i])] for i,p in enumerate(parts)]
    stats=[(p.name,p.group,len(q),q.min(0),q.max(0)) for p,q in zip(parts,collected)]
    rig=Rig(car,parts,stats)
    tags=np.array(rig.group)[ids]
    names=np.array([p.name for p in parts])
    front=sorted(set(names[i] for i,g in enumerate(rig.group)
                      if g in ('L','F') and names[i] in BLADE))
    assert len(front)==(1 if car.id in UPPER_ONLY else 2)
    assert all(next(g for i,g in enumerate(rig.group) if names[i]==name)=='R'
               for name in TAILPLANE[1:])
    def label(pairs):
        return sorted({names[i]+' / '+names[j] for i,j in pairs})
    baseline=pairings(v,f,ids,tags)
    ids_front=np.unique(f[np.isin(tags,['F','L'])])
    ids_rear=np.unique(f[tags=='R'])
    forbidden=set(BLADE+TAILPLANE)
    assert not [(i,j) for i,j in baseline if names[i] in forbidden and names[j] in forbidden]
    report=[]
    peak=0.
    for t in np.linspace(0.,1.,25):
        u=t*t*(3.-2.*t)
        a,b=rig.forward*u,rig.aft*u
        poses=rig.pose(a,b)
        assert all(abs(np.linalg.det(r)-1)<1.e-9 for r,_ in poses.values())
        for pt,l,r in ((rig.rear.knee,'K','D'),(rig.rear.toe,'D','R')):
            q=np.r_[pt,0.]
            delta=np.linalg.norm(poses[l][0]@q+poses[l][1]-(poses[r][0]@q+poses[r][1]))
            peak=max(peak,float(delta))
        if len(report)==0 or round(24*t)%3==0:
            pos=rig.apply(v,f,ids,a,b)
            new=pairings(pos,f,ids,tags) if t else baseline
            def throw(ix):
                return round(float(np.linalg.norm(v[ix]-pos[ix],axis=1).max()),5)
            report.append(dict(frame=1+round(24*t),frontMaxMM=throw(ids_front),
                          rearMaxMM=throw(ids_rear),new=label(new-baseline),
                          release=label(baseline-new)))
    assert peak<1.e-6
    return dict(car=car.code.replace(' ','-'),front=front,primaryDegrees=rig.forward,
             rearDegrees=rig.aft,maxPivotDriftMM=peak,samples=report)


def run():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('out',type=Path)
    opt=ap.parse_args()
    entries=[]
    for c in GRID:
        row=test(c)
        problems=sorted({k for w in row['samples'] for k in w['new']})
        print(c.code,'new',problems,'max travel',*[row['samples'][-1][k] for k in
                ('frontMaxMM','rearMaxMM')],flush=True)
        entries.append(row)
    opt.out.write_text(json.dumps(entries,indent=2)+'\n',encoding='utf8')
    assert not any(w['new'] for e in entries for w in e['samples'])


if __name__=='__main__':
    run()
