"""Transfer the rolled liner as a continuous seam, not a triangle-centre label."""
import numpy as np


def margin(car,part,points):
    from geometry import sample
    from scipy.spatial import cKDTree
    from scipy.interpolate import CubicSpline
    raw=sample(part)[0]
    assert raw.shape==(46,72,3) and part.name=='Roll hoop intake'
    q=raw[:,:,[0,2,1]]*[1.,-1.,1.]
    q[:,:,0]-=car.front
    # The original lining ends at section 15. Interpolate the contour in
    # the transverse direction, then measure along the local skin tangent.
    x=np.arange(73.)
    def smooth(ring):
        return CubicSpline(x,np.vstack([ring,ring[:1]]),bc_type='periodic')
    t=np.arange(72*96)/96.
    spline=smooth(q[15])
    support=spline(t)
    up=spline(t,1)
    up/=np.linalg.norm(up,axis=1)[:,None]
    field=smooth(q[16]-q[14])(t)
    field-=up*np.sum(field*up,axis=1)[:,None]
    field/=np.linalg.norm(field,axis=1)[:,None]
    xyz=points*1000
    dist,nearest=cKDTree(support).query(xyz)
    d=np.sum(field[nearest]*(xyz-support[nearest]),axis=1)
    outside=dist>4.
    far,row=cKDTree(q.reshape(-1,3)).query(xyz[outside])
    d[outside]=dist[outside]*np.where((row//72<15)&(far<22.),-1.,1.)
    return d,dist


def crosscheck(v,f):
    e=f[:,[0,1,1,2,2,0]].reshape(-1,2).astype('int64')
    key=e[:,0]*len(v)+e[:,1]
    inv=e[:,1]*len(v)+e[:,0]
    assert len(np.unique(key))==len(key) and np.array_equal(np.sort(key),np.sort(inv))
    a,b,c=(v-v[0])[f].transpose(1,0,2)
    return np.sum(a*np.cross(b,c))/6.


def divide(car,part,points,faces,normals):
    d,distance=margin(car,part,points)
    old=crosscheck(points,faces)
    sign=d[faces]<0
    cross=sign.min(1)!=sign.max(1)
    # Each edge with opposite signs must be subdivided on both faces.
    # Find closed contours before choosing the mouth of the scoop.
    hits=np.flatnonzero(cross)
    q=faces[hits]
    e=q[:,[0,1,1,2,2,0]].reshape(-1,2)
    cut=e[(d[e[:,0]]<0)!=(d[e[:,1]]<0)]
    a,b=cut.T
    key=np.minimum(a,b).astype('i8')*len(d)+np.maximum(a,b)
    order=np.argsort(key)
    assert np.array_equal(key[order[::2]],key[order[1::2]])
    left,right=(order.reshape(-1,2)//2).T
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    graph=coo_matrix((np.ones(len(left)),(left,right)),shape=(len(hits),len(hits)))
    count,label=connected_components(graph,directed=False)
    rings=[]
    for chain in range(count):
        idx=hits[label==chain]
        t=distance[faces[idx]]
        rings.append((len(idx),int(chain),round(t.min(),4),round(np.median(t),4),round(t.max(),4)))
    first=max((r for r in rings if r[2]<.05),key=lambda r:r[0])
    assert 260<first[0]<440 and first[4]<3.,(car.code,first)
    roi=np.zeros_like(cross)
    roi[hits[label==first[1]]]=True
    starts=np.flatnonzero(roi)
    loop=normals.reshape(-1,3,3)
    # New positions are convex combinations on the original edges. Reuse
    # the same vertex on both faces but keep the analytic loop normals.
    newpts=points.tolist()
    segments={}
    fields=[]
    for fi in starts:
        tri=faces[fi]
        rings=[[],[]]
        for i,j in ((0,1),(1,2),(2,0)):
            a,b=tri[i],tri[j]
            left=int(d[a]<0)
            rings[left].append((a,loop[fi,i]))
            if (d[a]<0)==(d[b]<0):
                continue
            key=tuple(sorted([int(a),int(b)]))
            # The cap prevents micrometric slivers at exactly coincident
            # vertices during conversion to Blender single precision.
            w=np.clip(d[a]/(d[a]-d[b]),.025,.975)
            if key not in segments:
                segments[key]=len(newpts)
                newpts.append(points[a]*(1.-w)+points[b]*w)
            normal=loop[fi,i]*(1.-w)+loop[fi,j]*w
            for r in rings:
                r.append((segments[key],normal/np.linalg.norm(normal)))
        for colour,r in enumerate(rings):
            for k in range(2,len(r)):
                corners=(r[0],r[k-1],r[k])
                fields.append(([i for i,n in corners],[n for i,n in corners],colour))
    added,ns,dye=zip(*fields)
    v=np.asarray(newpts)
    f=np.vstack([faces[~roi],added]).astype('i')
    n=np.vstack([loop[~roi],ns])
    m=np.r_[np.mean(sign[~roi],axis=1)>.5,dye].astype('u1')
    assert len(segments)==first[0] and len(f)==len(faces)+2*len(segments)
    new=crosscheck(v,f)
    assert abs(new/old-1.)<1.e-9
    a,b,c=v.astype('f').astype('d')[f].transpose(1,0,2)
    area=np.cross(b-a,c-a)
    mag=np.linalg.norm(area,axis=1)
    cos=np.sum(area*n.mean(1),axis=1)/mag
    assert np.all(mag>1.e-14) and np.all(cos>0.),(int(np.sum(cos<=0.)),mag.min(),cos.min())
    return v,f,n.reshape(-1,3),m
