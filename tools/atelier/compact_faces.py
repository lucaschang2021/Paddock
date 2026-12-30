"""Index the 1/8 mm display mesh without folding a rounded surface.

Use the unaltered CAD sampling for the Blender, GLB and STEP workflows.
The compact mesh keeps each original vertex, normal and coating attribute.
Check signed integer areas against the packed loop normals. Recover cap
boundaries before choosing alternate diagonals on the compact lattice.
"""
import os
import numpy as np

# Leave the archived survey and its face counts reproducible.
INSTALLED=(os.environ.get('ATELIER_SERIES')=='track' and
           os.environ.get('ATELIER_DRIVE_PASS')=='installed')

def face_signs(data,faces):
    points=data[faces,:3].astype(np.int64)
    area=np.cross(points[:,1]-points[:,0],points[:,2]-points[:,0])
    normals=data[faces,3:6].sum(axis=1,dtype=np.int64)
    return (area*normals).sum(axis=1),np.any(area,axis=1)


def patch_cap(data,old):
    # Recover the original boundary loop from the directed interior edges.
    edges=set()
    for a,b,c in old.tolist():
        for i,j in ((a,b),(b,c),(c,a)):
            if (j,i) in edges:edges.remove((j,i))
            else:edges.add((i,j))
    link=dict(edges)
    if len(link)!=len(old)+2 or len(link)!=len(edges):return
    ring=[min(link)]
    for _ in range(1,len(link)):ring.append(link[ring[-1]])
    if len(set(ring))!=len(ring) or link[ring[-1]]!=ring[0]:return
    # The projected cross product is exact in the signed integer lattice.
    # Use dynamic triangulation so both sides of each chord are valid.
    p=data[ring,:3].astype(np.int64)
    n=len(p)
    normal=data[ring[0],3:6].astype(np.int64)
    scores=np.full((n,n),-1.,'d')
    idx=np.arange(n-1)
    scores[idx,idx+1]=np.inf
    split=np.zeros((n,n),int)
    for span in range(2,n):
        i=np.arange(n-span)[:,None]
        j=i+span
        k=i+np.arange(1,span)
        cross=np.cross(p[k]-p[i],p[j]-p[i])
        signed=cross@normal
        valid=(signed>0)|(~np.any(cross,axis=2))
        value=np.minimum(np.minimum(scores[i,k],scores[k,j]),signed)
        best=np.where(valid,value,-1.)
        scores[i[:,0],j[:,0]]=best.max(axis=1)
        split[i[:,0],j[:,0]]=best.argmax(axis=1)+i[:,0]+1
    if scores[0,-1]<0:return
    out=[]
    stack=[(0,n-1)]
    while stack:
        i,j=stack.pop()
        if j-i<=1:continue
        k=split[i,j]
        out.append((ring[i],ring[k],ring[j]))
        stack.extend(((i,k),(k,j)))
    return np.array(out)


def close_lines(data,faces,area):
    """Restore shared edges lost when three distinct samples become collinear.

    The collapsed face is (a,b,k), with k on the long edge ab. The neighbour
    (b,a,m) still has area. Insert k into its edge so both sides of the
    seam use ak and kb. This changes no positions or surface area. Never
    cross an index split, borrow a material or move a CAD control point.
    """
    if not INSTALLED or area.all():return faces[area]
    f=faces.copy()
    p=data[:,:3].astype(np.int64)
    while True:
        progress=False
        for i in np.flatnonzero(~area):
            tri=f[i]
            side=p[tri]-p[np.roll(tri,-1)]
            edges=(side*side).sum(1)
            if not edges.min():continue
            a,b,k=np.roll(tri,-np.argmax(edges))
            adjacent=np.flatnonzero((f==a).any(1)&(f==b).any(1))
            if len(adjacent)!=2:continue
            j,=(j for j in adjacent if j!=i)
            if not area[j]:continue
            m,=(r for r in f[j] if r not in (a,b))
            new=np.array([(a,m,k),(m,b,k)])
            if face_signs(data,new)[0].min()<=0:continue
            f[[i,j]]=new
            area[i]=True
            progress=True
        if not progress:break
    return f[area]


def display_faces(data,faces,source):
    """Return compact triangle indices. Only quantised data may be edited."""
    d,area=face_signs(data,faces)
    bad=np.flatnonzero((d<=0)&area)
    if not len(bad):return close_lines(data,faces,area)
    f=faces.copy()
    for i in bad:
        if d[i]>0 or not area[i]:continue
        normal=data[f[i,0],3:6]
        same=np.flatnonzero(np.all(data[f,3:6]==normal,axis=(1,2)))
        if i not in same:continue
        # Flat end caps have separate vertices, independent of the strip.
        rows=f[same]
        in_patch=np.any(rows==f[i,0],axis=1)
        while True:
            ext=np.any(np.isin(rows,rows[in_patch]),axis=1)
            if np.array_equal(ext,in_patch):break
            in_patch=ext
        same=same[in_patch]
        cap=patch_cap(data,f[same])
        if cap is None:continue
        f[same]=cap
        d[same],area[same]=face_signs(data,cap)
    bad=np.flatnonzero((d<=0)&area)
    for i in bad:
        if d[i]>0 or not area[i]:continue
        # Use the other diagonal only inside a matched four-corner strip.
        j=int(i^1)
        if j>=len(f):continue
        a,b,c=map(int,f[min(i,j)])
        g,e,h=map(int,f[max(i,j)])
        if g!=c or h!=a:continue
        ff=np.array([(a,b,e),(b,c,e)])
        signs,valid=face_signs(data,ff)
        if np.any((signs<=0)&valid):continue
        order=[min(i,j),max(i,j)]
        f[order]=ff;d[order]=signs;area[order]=valid
    bad=np.flatnonzero((d<=0)&area)
    for i in bad:
        if d[i]>0 or not area[i]:continue
        # At a tight section crest the two skins can occupy the same
        # grid plane after rounding. Check the adjacent rounding choice
        # only within 0.085 mm of source. Keep the seam joined and all
        # adjacent triangles oriented. No changes to the source samples.
        choices=[]
        for idx in f[i]:
            all_same=np.flatnonzero(np.all(source[:,:3]==source[idx,:3],axis=1))
            adj=np.flatnonzero(np.any(np.isin(f,all_same),axis=1))
            for ax in range(3):
                entry=data[idx,ax]
                exact=float(source[idx,ax])*8.
                step=1 if entry<exact else -1
                if abs(entry+step-exact)>.68:continue
                data[all_same,ax]+=step
                signs,valid=face_signs(data,f[adj])
                data[all_same,ax]-=step
                if np.any(valid&(signs<=0)&(d[adj]>0)):continue
                if np.any(area[adj]&~valid):continue
                if signs[adj==i][0]<=0:continue
                score=(np.sum((d[adj]<=0)&(signs>0)),abs(entry-exact))
                choices.append((score,all_same,ax,step,adj,signs,valid))
        if choices:
            _,group,ax,s,ix,signs,valid=max(choices,key=lambda r:r[0])
            data[group,ax]+=s
            d[ix]=signs;area[ix]=valid
    if np.any((d<=0)&area):raise ValueError('Fold remaining after 1/8 mm packing')
    if np.max(np.abs(source[:,:3]-data[:,:3]/8))>.085001:
        raise ValueError('Excessive display displacement')
    return close_lines(data,f,area)
