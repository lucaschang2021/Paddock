"""Fit the RB22 wake hardware on both the CAD and native 1/8 mm lattices."""
from dataclasses import replace
from functools import lru_cache
import math
import numpy as np

from forebody_wake import LOCAL,studs,shank,revised
from forebody_axle import raw,inflate,rebalance
from forebody_live_mesh import body,wrap
from forebody_live_seats import fit_lattice,alternate
from sculpt import part_mesh


def lathe(x,y,sign,profile,n=24):
    """True recess (hexagonal near the floor) and a bevel on each metal rim."""
    angle=np.arange(n)*math.tau/n
    verts=[];faces=[];last=None
    for z,r in profile:
        start=len(verts)
        if not r:
            ring=[start]*n
            verts.append([x,y,z*sign])
        else:
            # Negative radii denote a regular six-sided opening. Both the
            # bottom plate and the straight sides retain the same phase.
            radius=r if r>0. else -r*math.cos(math.pi/6)/np.cos(angle%(math.pi/3)-math.pi/6)
            ring=list(range(start,start+n))
            verts.extend(np.column_stack((x+radius*np.cos(angle+math.pi/6),
                        y+sign*radius*np.sin(angle+math.pi/6),np.full(n,sign*z))))
        if last is not None:
            for a in range(n):
                b=(a+1)%n
                if last[b]!=last[a]:faces.append([last[a],last[b],ring[b]])
                if ring[b]!=ring[a]:faces.append([ring[b],ring[a],last[a]])
        last=ring
    obj=raw(verts,faces)
    assert obj.volume()>0
    return obj


def retainer(x,y,sign,d,start,face):
    # Offset only in the bores, so quantisation cannot weld through a web.
    inside=lathe(x,y,sign,[(start,0),(start,2.87),(start+.25,3.12),
           (d+.125,3.12),(d+.125,4.96),(d+.375,5.13),(face-.25,5.11),
           (face,4.86),(face,4.),(face-.2,3.86),(face-.71,3.86),(face-.71,0)])
    cap=lathe(x,y,sign,[(face-.58,0),(face-.58,3.65),(face+.9,3.65),
           (face+1.16,3.43),(face+1.16,2.31),(face+.78,2.04),
           (face+.78,-1.86),(face-.36,-1.86),(face-.36,0)])
    plug=lathe(x,y,sign,[(face-.25,0),(face-.25,-1.72),(face,-1.72),(face,0)],6)
    return inside,cap,plug


def cutters(x,y,sign,d,start,face,n=20):
    # A single stepped cutter avoids a second sliver at the spotface.
    return lathe(x,y,sign,[(start-18,0),(start-18,3.31),(d,3.31),
                            (d,5.48),(face+8.,5.48),(face+8.,0)],n)


def packed_part(item,shape,tol=0.,crease=42.):
    if tol:
        simpler=shape.simplify(tol)
        assert abs(simpler.volume()/shape.volume()-1)<.004,'surface'
        shape=simpler
    assert len(shape.decompose())==1 and shape.volume()>0.,item.name
    mesh=shape.calculate_normals(crease).to_mesh64()
    pts=mesh.vert_properties
    vertices=np.column_stack((pts,np.full(len(pts),item.group*32+item.material)))
    v,f=rebalance(vertices,mesh.tri_verts.astype('i'))
    v,f=fit_lattice(v,f)
    x,y,z=v[f,:3].transpose(1,0,2)
    signs=np.einsum('ij,ij->i',np.cross(y-x,z-x),v[f,3:6].sum(1))
    assert np.min(signs)>0.,'normal'
    for mode in (0,1):
        copy=alternate((v,f),mode)
        assert len(copy.decompose())==1 and copy.volume()>0.,(mode,'open')
    return wrap(item,(v,f))


class Setup:
    def __init__(self,car,stock,i):
        self.i=i
        self.sign=1. if i==556 else -1.
        self.parts=stock
        self.panel=revised(car,stock)[i]
        self.foot=464 if i==556 else 509
        self.rings=(426,self.foot,i-2,i-1)
        self.stockmesh=lru_cache(None)(lambda k:part_mesh(stock[k]))

    def upper(self,steps=11):
        a,_,n=self.panel.data
        return part_mesh(replace(self.panel,data=(a,steps,n)))

    def board(self,steps,n):
        q=body(self.upper(steps))
        for j,x,y,d,start,face in studs(self.i):
            q=q-cutters(x,y,-self.sign,d,start,face,n)
        return q

    def stem(self,index,margin,steps,n,rate=6):
        j,x,y,d,start,face=studs(self.i)[index]
        shim=shank(self.parts[j],self.sign,j-self.i)
        a,_,r=shim.data
        p=body(part_mesh(replace(shim,data=(a,rate,r))))
        for v in [self.stockmesh(k)for k in self.rings]+[self.upper(steps)]:
            p=p-body(inflate(v,margin))
        p=p-cutters(x,y,-self.sign,d,start,face,n)
        return p


# On the thin internal web only. Both surface and packed meshes are tested
# against all three decks and the original two mounting lands.
RELIEF={557:(.17,.123),561:(.22,.18),568:(.19,.18),572:(.22,.18)}


def installed(car,items):
    if car.id!='redbull':return items
    fixed=items.copy()
    for i in LOCAL:
        tool=Setup(car,items,i)
        fixed[i]=packed_part(items[i],tool.board(11,20),.085)
        for rank,(j,x,y,d,start,face)in enumerate(studs(i)):
            space,tol=RELIEF[j]
            fixed[j]=packed_part(items[j],tool.stem(rank,space,11,20),tol)
            for k,t in enumerate(retainer(x,y,-tool.sign,d,start,face),j+1):
                fixed[k]=packed_part(items[k],t)
    return fixed


def verify(root,items):
    from itertools import combinations
    from hashlib import sha256
    import json
    manifest=(root/'Checks/RB22-Wake.json').read_bytes()
    proof=json.loads(manifest)
    assert sha256((root/proof['file']).read_bytes()).hexdigest()==proof['sha256']
    target={q['local']:q['volume']for q in proof['items']}
    assert len(target)==18 and proof['contacts']['maxOverlap']<.001
    table=[]
    for mode in (0,1):
        maximum={}
        count=0
        overlap=0.
        for i in LOCAL:
            ids=[426,464 if i==556 else 509,i-2,i-1,*range(i,i+9)]
            test={j:alternate(part_mesh(items[j]),mode)for j in ids}
            for j,obj in test.items():
                if j<i:continue
                assert items[j].kind=='installed'and len(obj.decompose())==1
                delta=abs(float(obj.volume()/target[j])-1.)
                assert delta<(.005 if j==i else .025),(mode,j,delta)
                maximum[j]=delta
            for a,b in combinations(test,2):
                if b<i:continue
                v=float((test[a]^test[b]).volume())
                assert v<.00001,('Wake interference',mode,a,b,v)
                overlap=max(v,overlap)
                count+=1
        table.append(dict(mode=mode,relative=maximum,tests=count,overlap=overlap))
    return sha256(manifest).hexdigest(),table
