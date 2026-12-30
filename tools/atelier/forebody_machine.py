"""Fit the alternative rear set to the static assembly without mutating it."""
import json,os,sys
from pathlib import Path
from hashlib import sha256
import numpy as np
from grid import GRID
from geometry import Assembly, sample, unit
from assembly import shared, specific
from forebody_mould import use
from forebody_checks import static_pairs
from forebody_rear import axis,fit,SEATS
from forebody_clevis import machined,check,build,broad,cut,overlap,inspect,prism,tube
from OCP.BRepExtrema import BRepExtrema_DistShapeShape

CARS={c.code.replace(' ','-'):c for c in GRID}

def overlap_box(a,b):
    u,v=broad(a),broad(b)
    return (u[0]<=v[1]+.02).all()and(u[1]>=v[0]-.02).all()

def mill_fence(wall,sign):
    # Open saddle in the inboard carbon fence. Round corners terminate
    # on the two lower cheek fillets. The duct itself is left intact.
    z=sign*469.
    a=Assembly()
    a.loft('Cutter',0,[(z,272.,387.,40.,1661.),(sign*528,272.,387.,40.,1661.)],.40,32,axis=2,steps=2)
    return cut(wall,build(a.pieces[0],0),'clearance notch')

def make(code,debug=False):
    c=CARS[code]
    with use('equipped'):
        orig=specific(c)
        parts,links=fit(c,orig)
        watch=set(links[1]+links[-1])
        hits,count=static_pairs(c,parts,watch)
    print(code,'possible pairs',count,flush=True)
    import re
    def external(ids):
        pairs=set()
        for line in hits:
            a,b=(int(chunk.split(' ',1)[0])for chunk in line.split(' / '))
            if a in ids and b not in watch:pairs.add((a,b))
            if b in ids and a not in watch:pairs.add((b,a))
        return pairs
    cache={}
    def reference(i):
        if i not in cache:
            assert i<len(orig)and orig[i].group<8,(code,i)
            cache[i]=build(orig[i],0)
        return cache[i]
    work={}
    modes={}
    bonds={}
    entry={}
    keepers=set()
    for sign in (1,-1):
        p,q=axis(c,sign)
        u=unit(q-p)
        ids=links[sign]
        pieces,unit_parts=machined(c,sign)
        for idx,body,piece in zip(ids,unit_parts,pieces,strict=True):
            assert parts[idx].name==piece.name
            work[idx]=body
        visible=external(ids)
        bytype={}
        for new,old in sorted(visible):
            if orig[old].name in ('Engine cowling','AMR26 raised shoulder','Cockpit shoulder rail'):
                entry.setdefault(old,set()).add(sign)
                continue
            assert orig[old].name in ('Gearbox pickup','Upright','Brake duct fence'),(code,orig[old].name,parts[new].name)
            bytype[orig[old].name]=old
        pivot,post,guard=(bytype[key] for key in ('Gearbox pickup','Upright','Brake duct fence'))
        keepers.update((pivot,post))
        seat=reference(pivot)
        work[ids[0]]=cut(work[ids[0]],seat,'rocker seat',2.)
        work[ids[6]]=cut(work[ids[6]],reference(post),'upright seat',2.)
        work[guard]=mill_fence(reference(guard),sign)
        for num,idx in enumerate(ids):modes[idx]=[sign,num]
        modes[guard]=[sign,12]
        bonds[sign]=[pivot,post,guard]
        if debug:print('end',sign,'interfacing',[(i,orig[i].name)for i in bytype.values()],flush=True)
    for i,sides in entry.items():
        shell=reference(i)
        if debug:print('pocket',i,orig[i].name,sorted(sides),flush=True)
        for sign in sorted(sides):
            p,q=axis(c,sign)
            u=unit(q-p)
            # Clearance tunnels around the rocker and carbon-profiled
            # shaft. A shaft pocket must also clear the broad leading edge.
            seat=np.array([1491.,417.,sign*78.])
            shell=cut(shell,tube(seat+unit(seat-p)*15.,p+unit(p-seat)*23.,23.2),'link pocket')
            shell=cut(shell,tube(p-u*19.,p+u*330.,24.0),'shaft pocket')
        work[i]=shell
        modes[i]=[0,13]
    for i,v in work.items():check(v)
    print(code,'cut',len(work),'components',flush=True)
    # Include contact with the unmodified upright, pickup, shell and wall.
    for sign in (1,-1):
        ids=links[sign]
        bodies=[work[j]for j in ids]
        mechanical,interference=inspect(bodies)
        if interference:raise ValueError(('member pairs',code,sign,interference))
        linked={0}
        for _ in ids:
            for a,b in mechanical:
                if a in linked or b in linked:linked.update((a,b))
        assert linked==set(range(len(ids))),('disconnected',code,sign,mechanical)
        print(code,'rod',sign,'connected',len(linked),flush=True)
    common={}
    pairs=[]
    for sign in (1,-1):
        for i in links[sign]:
            for j in sorted(set(keepers)|set(entry)|{bonds[sign][2]}):
                if j not in work:other=reference(j)
                else:other=work[j]
                if not overlap_box(work[i],other):continue
                v=overlap(work[i],other)
                if v>.001:raise ValueError((code,'overlap',i,j,parts[i].name,orig[j].name,v))
                pairs.append([i,j,v])
        for i,j in zip((links[sign][0],links[sign][6]),bonds[sign][:2]):
            dist=BRepExtrema_DistShapeShape(work[i],reference(j))
            assert dist.IsDone()and dist.Value()<.01,('seat clearance',code,i,j,dist.Value())
            common[i]=dist.Value()
    print(code,'finished',len(pairs),'external pairs',len(common),'seats',flush=True)
    return dict(work=work,parts=parts,original=len(orig),modes=modes,checks=pairs,bonds=bonds,seats=common,
                sourcePairs=count,links=links)

if __name__=='__main__':
    for key in sys.argv[1:]or SEATS:make(key,True)
