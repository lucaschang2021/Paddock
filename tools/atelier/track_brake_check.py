"""Check the stationary caliper against the nominal rotating envelope."""
from collections import Counter

import numpy as np
from scipy.sparse.csgraph import connected_components
from assembly import shared,specific
from contacts import contacts,points
from grid import GRID
from running_gear import AXLES
from track_links_check import branches,clear_rims
from geometry import sample,turn_hub


def equipment(p):
    return p.name.startswith(('Brake caliper','Caliper','Piston','Bleed','Brake crossover'))


def rotating(p):
    return p.name.startswith(('Rotor ','Brake rotor bell','Rim barrel','Hub'))


def wheel(car,rows,group,check_solids=True):
    from step import check,build
    selected=[p for p in rows if p.group==group]
    v,f,b=points(car,selected)
    indices=lambda predicate: np.array([predicate(p) for p in selected])[b]
    rotor=indices(rotating)
    fixed=indices(equipment)
    hits=0
    for A,B in ((fixed,rotor),(rotor,fixed)):
        hits+=int(branches(v[:,:3],f[A],f[B]).sum())
    assert hits==0,(group,'disc/caliper contact',hits)
    # Check the whole swept annulus independently of the angular position
    # of the disc, with the actual wheel camber undone in the hub frame.
    _,z,w,y=AXLES[(group-8)//2]
    rear=group>=10
    x=1745 if rear else -1645
    sign=1 if group%2 else -1
    angle=np.radians(1.35 if rear else 2.85)*sign
    origin=z*sign
    q=turn_hub(v[np.unique(f[fixed]),:3],y,origin,angle)
    r=np.linalg.norm(q[:,:2]-[x,y],axis=1)
    d=q[:,2]*sign-z-w/2
    annulus=(r<164.001)&(r>64.999)
    gap=float(np.abs(d[annulus]+83.).min()-21.)
    assert gap>.60,(group,gap)
    n,labels=connected_components(contacts(v,f,b,.12),directed=False)
    assert n==1,(group,[p.name for p,k in zip(selected,labels) if k!=labels[0]])
    assert sum(p.name=='Caliper piston housing' for p in selected)==6
    stamps=[p for p in selected if p.name.startswith('Tyre size stamp')]
    assert len(stamps)==10
    if check_solids:
        for p in selected:
            if equipment(p) or p.name.startswith('Tyre size stamp'):check(build(p,0))
    return dict(group=group,intersections=hits,annulusGapMM=round(gap,4),connected=n==1,
                pistons=6,sizeGlyphs=len(stamps))


def check_forks(car,common,individual):
    rows=[]
    for group in range(8,12):
        sign=1 if group%2 else -1
        front=group<10
        def select(p):
            if p.name not in ('Upright','Upright fork cheek','Rod boot retaining band',
                             'Suspension clevis','Rod end boot'):return False
            m=sample(p)[0].mean(axis=(0,1))
            return (m[0]<0)==front and sign*m[2]>0
        hardware=[p for p in individual if select(p)]
        moving=[p for p in common if p.name in ('Slick','Rim barrel','Brake shroud') and p.group==group]
        counts=Counter(p.name for p in hardware)
        assert counts['Upright fork cheek']==8 and counts['Rod boot retaining band']==1
        clear_rims(car,hardware,moving,group)
        v,f,b=points(car,hardware)
        joints=contacts(v,f,b,.12)
        for i,p in enumerate(hardware):
            if p.name in ('Upright fork cheek','Rod boot retaining band'):
                assert joints[i].any(),(car.code,group,p.name)
        rows.append(dict(group=group,forks=8,rimClearancePoses=2 if front else 1))
    return rows


def run():
    import json,sys
    from pathlib import Path
    common=shared()
    wheels=[wheel(GRID[0],common,g) for g in range(8,12)]
    rows=[]
    for c in GRID:
        forks=check_forks(c,common,specific(c))
        rows.append(dict(code=c.code,corners=forks))
        print(c.code,'OK',flush=True)
    Path(sys.argv[1]).write_text(json.dumps(dict(common=wheels,checks=rows),indent=2)+'\n')


if __name__=='__main__':
    run()
