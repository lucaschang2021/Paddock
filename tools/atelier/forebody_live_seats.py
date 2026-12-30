"""Cell, Halo and shoulder junctions in the mobile meshes.

Intersections are relieved in millimetres before the normal/material splits
are welded for packing. Keep original property channels on the untouched
faces. Reorient the underside of each cutter towards the recess. The
STEP model has fitted, internal bores. The visible joint is cut to the
outside of the shared mobile insert to allow one pooled draw.
"""
import json
from pathlib import Path
from functools import lru_cache
import numpy as np
from geometry import unit
from forebody_axle import inflate,hole,raw,rebalance,cylinder
from forebody_live_mesh import wrap
from compact_faces import display_faces,face_signs
from sculpt import part_mesh


def alternate(q,mode):
    """0 — original points, 1 — exactly what reaches the Metal decoder."""
    v,f=q
    if not mode:return raw(v[:,:3],f)
    src=v.astype('f')
    d=np.rint(np.c_[src[:,:3]*8,src[:,3:6]*32767,src[:,6]]).astype('<i2')
    f=display_faces(d,f,src)
    assert abs(src[:,:3]-d[:,:3]/8).max()<=.062501,'round'
    assert face_signs(d,f)[0].min()>0,'orientation'
    return raw(d[:,:3]/8,f)


def edit(p,source,tools,tol):
    v,f=hole(source,tools,p.group*32+p.material,p.name)
    shell=raw(v,f)
    trim=shell.simplify(tol)
    assert abs(trim.volume()/shell.volume()-1)<.004,'drift'
    mesh=trim.to_mesh64()
    v=np.array(mesh.vert_properties)
    f=mesh.tri_verts.astype('i')
    v[:,3:6]=unit(v[:,3:6])
    v[:,6]=np.rint(v[:,6])
    assert np.ptp(v[f,6],axis=1).max()==0,'material'
    v,f=rebalance(v,f)
    x,y,z=v[f,:3].transpose(1,0,2)
    signs=np.einsum('ij,ij->i',np.cross(y-x,z-x),v[f,3:6].sum(1))
    assert signs.min()>0.,'normal'
    return fit_lattice(v,f)


def fit_lattice(v,f):
    """Avoid slivers at cut locations very close to a rounding boundary.

    A split edge may select the adjacent eighth on the GPU. Instead of
    editing the native bytes, ease coincident vertices on the new seam
    just into that cell. Same choice on normal, material and cap splits.
    Native nearest-grid error remains <=62.5 micrometres.
    """
    src=v.astype('f')
    d=np.rint(np.c_[src[:,:3]*8,src[:,3:6]*32767,src[:,6]]).astype('<i2')
    rounded=d[:,:3].copy()
    display_faces(d,f,src)
    sel=rounded!=d[:,:3]
    if np.any(sel):
        roots=v[:,:3].copy()
        edges=roots[sel]
        v[:,:3][sel]=d[:,:3][sel]/8+np.clip(edges-d[:,:3][sel]/8,-.0622,.0622)
        assert abs(roots-v[:,:3]).max()<.023
        assert np.array_equal(np.rint(v[:,:3].astype('f')*8).astype('i'),d[:,:3])
        r,s,t=v[f,:3].transpose(1,0,2)
        assert np.einsum('ij,ij->i',np.cross(s-r,t-r),v[f,3:6].sum(1)).min()>0,'adjust'
    return v,f


class Bench:
    def __init__(self,stock,pads):
        self.stock=stock
        self.pads=pads
        self.mesh=lru_cache(None)(lambda i:part_mesh(stock[i]))
        self.body=lru_cache(None)(lambda i,mode:alternate(self.mesh(i),mode))
        self.blank=lru_cache(90)(self.knife)

    def knife(self,i,margin):
        p=self.stock[i]
        if p.name=='Halo'and i in self.pads:
            # Use the stock rail as the recess tool. Feeding both cut
            # faces back into a second Boolean leaves an artificial lip
            # exactly at the boundary of the socket.
            v,f=inflate(part_mesh(self.pads[i]),margin)
            station=self.mesh(i)[0][:,0].max()+margin
            arch=raw(v[:,:3],f).trim_by_plane((-1.,0.,0.),-station)
            result=arch.calculate_normals(41.).to_mesh64()
            q=result.vert_properties
            return np.c_[q,np.full(len(q),p.group*32+p.material)],result.tri_verts.astype('i')
        if p.name=='Halo foot':
            stock=part_mesh(self.pads[i])
            if margin>0.:return inflate(stock,margin)
            # Keep a planar cutter at the last knot on SF-26. The round
            # offset meets three narrow return triangles at that corner.
            q,f=inflate(stock,-margin)
            u=stock[0][:,0]
            q[u>u.max()-1.e-5,0]=u.max()-margin
            q[u<u.min()+1.e-5,0]=u.min()+margin
            return q,f
        if p.name in ('Halo retention collar','Halo retention pin'):
            v=self.mesh(i)[0]
            side=1 if v[:,2].mean()>0 else -1
            return cylinder((132.,703.,side*243.),(132.,731.2+margin,side*243.),14.32+margin,32)
        return inflate(self.mesh(i),margin)

    def machine(self,i,ids,margin,tol):
        cutters=[self.blank(j,margin)for j in ids]
        return edit(self.stock[i],self.mesh(i),cutters,tol)

PLAN={name:{int(i):q for i,q in table.items()}
      for name,table in json.loads(Path(__file__).with_name('forebody_seats.json').read_bytes()).items()}
ALTERNATE='AMR26-service'
SERVICE=('AMR26 raised shoulder','Sidepod and radiator throat')
_VARIANTS={}


def refine(v,f,limits):
    """Insert needed samples into wide, well-conditioned triangles.

    The two AMR26 vent positions have *different* machined recesses. Keep
    vertex count and material address stable for the kit switch by sampling
    both to the finer density in each band. Subdivide at facet centroids,
    without crossing a groove or changing the pre-quantisation surface.
    """
    tags=v[:,6].astype(int)
    body,triangles=[v],[]
    keep=np.ones(len(f),bool)
    start=len(v)
    for zone,limit in sorted(limits.items()):
        n=limit-np.count_nonzero(tags==zone)
        if n==0:continue
        assert n>0
        ids=np.flatnonzero(tags[f[:,0]]==zone)
        sample=f[ids]
        a,b,c=v[sample,:3].transpose(1,0,2)
        normals=np.cross(b-a,c-a)
        area=np.linalg.norm(normals,axis=1)
        perimeter=np.linalg.norm(b-a,axis=1)+np.linalg.norm(c-b,axis=1)+np.linalg.norm(a-c,axis=1)
        height=area/perimeter
        chosen=ids[np.argsort(-height,kind='stable')[:n]]
        assert len(chosen)==n and np.all(height[np.argsort(-height,kind='stable')[:n]]>.25)
        a,b,c=f[chosen].T
        mean=v[f[chosen]].mean(axis=1)
        mean[:,3:6]=unit(mean[:,3:6])
        assert np.all(mean[:,6]==zone)
        body.append(mean)
        keep[chosen]=False
        centre=np.arange(start,start+n)
        triangles.extend((np.c_[a,b,centre],np.c_[b,c,centre],np.c_[c,a,centre]))
        start+=n
    q=(np.vstack(body),np.vstack([f[keep]]+triangles).astype('i'))
    for mode in (False,True):alternate(q,mode)
    return q


def pair(first,second):
    from collections import Counter
    from scipy.spatial.distance import cdist
    from scipy.optimize import linear_sum_assignment
    left,right=(Counter(v[:,6].astype(int).tolist())for v,f in (first,second))
    assert left.keys()==right.keys()
    limits=left|right
    a,f=refine(*first,limits)
    b,g=refine(*second,limits)
    assert len(a)==len(b)
    # Cohesive deltas improve compression. First match identical vertices,
    # then assign the changed band in local order, never across materials.
    p=np.full(len(a),-1,dtype='i')
    def assign(ia,ib):
        assert len(ia)==len(ib)
        # Spatial partitions avoid an N-squared temporary for the main
        # shoulder. Refine correspondence independently in each leaf.
        if len(ia)>224:
            axis=np.argmax(np.ptp(np.r_[a[ia,:3],b[ib,:3]],axis=0))
            left=ia[np.argsort(a[ia,axis],kind='stable')]
            right=ib[np.argsort(b[ib,axis],kind='stable')]
            mid=len(ia)//2
            assign(left[:mid],right[:mid])
            assign(left[mid:],right[mid:])
        else:
            u,v=linear_sum_assignment(cdist(a[ia,:6],b[ib,:6],metric='sqeuclidean'))
            p[ia[u]]=ib[v]
    for key in sorted(limits):
        assign(np.flatnonzero(a[:,6]==key),np.flatnonzero(b[:,6]==key))
    assert np.array_equal(np.sort(p),np.arange(len(a))) and np.array_equal(a[:,6],b[p,6])
    inv=np.empty_like(p)
    inv[p]=np.arange(len(p))
    assert np.array_equal(b[p][inv[g]],b[g])
    return (a,f),(b[p],inv[g])

def datum(bench,i,recipe):
    ids,d,t=recipe
    if d<0:assert bench.stock[i].name=='Sidepod and radiator throat' and len(ids)==1
    return bench.machine(i,ids,d,t)


def liners(items,inventory):
    if not items:return []
    prefix=len(items)
    row=PLAN['W17']
    picks=sorted(i for i in row if i<0)
    assert picks==[-74,-64]
    # Both liners seat in the same pair of pads in all constructors.
    pads={-1:None,1:None}
    for p in inventory:
        if p.name=='Halo foot':
            sign=int(np.sign(part_mesh(p)[0][:,2].mean()))
            pads[sign]=p
    rooted={i:items[prefix+i]for i in picks}
    for i in picks:
        assert rooted[i].name=='Cockpit liner'
        sign=int(np.sign(part_mesh(rooted[i])[0][:,2].mean()))
        j,=row[i][0]
        assert all(r[i][1:]==row[i][1:] and len(r[i][0])==1 for k,r in PLAN.items()if k!=ALTERNATE)
        rooted[j]=pads[sign]
    bench=Bench(rooted,rooted)
    result=items.copy()
    for i in picks:
        result[prefix+i]=wrap(rooted[i],datum(bench,i,row[i]))
    return result


def service(car,i,parts,other,bench,alt):
    import track_r26_mobile as kit
    source=parts[i]
    assert source.group in (3,4) and car.code=='AMR26' and source.name in SERVICE
    primary,removable=pair(bench,alt)
    assert np.array_equal(primary[0][:,6],removable[0][:,6])
    k=kit.signature(source,primary[0])
    _VARIANTS[(source.group,source.name)]=(k,wrap(other[i],removable))
    return wrap(source,primary)


def paired_source(car,item,stock):
    from track_r26_mobile import signature
    assert car.code=='AMR26'and item.name in SERVICE
    part,=(p for p in stock if (item.group,item.name)==(p.group,p.name))
    key,alternate=_VARIANTS[item.group,item.name]
    assert key==signature(part,part_mesh(part)[0])
    return key,alternate


def cockpit(car,parts,stock):
    code=car.code.replace(' ','-')
    active=PLAN[code]
    result=parts.copy()
    blanks={i:p for i,p in enumerate(stock) if p.name in ('Halo foot','Halo')}
    station=Bench(parts,blanks)
    if code=='AMR26':
        import track_r26_mobile as kit
        changes=kit.ASSEMBLIES[code][3]
        original=dict(kit.service_sources(car,changes,parts,finished=False))
        other=parts.copy()
        for i in PLAN[ALTERNATE]:
            src=parts[i]
            other[i]=original.pop(kit.signature(src,station.mesh(i)[0]))
        alternate_station=Bench(other,blanks)
    for i,recipe in active.items():
        if i<0:continue
        q=datum(station,i,recipe)
        if code=='AMR26'and i in PLAN[ALTERNATE]:
            v=datum(alternate_station,i,PLAN[ALTERNATE][i])
            result[i]=service(car,i,parts,other,q,v)
        else:result[i]=wrap(parts[i],q)
    return result
