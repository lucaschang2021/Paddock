"""SF-26 Australia. Form the bridge from the front photograph on the existing
wing and survival-cell datums. Mill only a short blind mouth where the
photograph cannot resolve intake depth. Coordinates are mm, Y up.
"""
from dataclasses import replace
from types import SimpleNamespace
import numpy as np

PYLON=(1617-683,1632-683)
SHOE=(1663-683,1676-683)
CROWN=(132.,132.,132.,131.,131.,123.,108.,92.)
GAUGE=(19.,22.,22.,21.5,21.,21.,24.,26.)

def sweeps(piece):
    # Keep each chord, signed incidence and foot height. Refit the span and
    # sweep separately, so that the return can be formed on the revised leg.
    a,u,v=piece.data
    assert piece.name=='Nose pylon' and a.shape==(8,14,3)
    b=a.copy()
    side=np.sign(a[:,:,2].mean())
    for q,d,w in zip(b,CROWN,GAUGE,strict=True):
        z=q[:,2]
        z[:]=(z-z.mean())*(w/np.ptp(z))+side*d
    return replace(piece,data=(b,u,v))


def fittings(parts):
    from track_hardware import saddle
    out=list(parts)
    assert parts[0].name=='Survival cell and nose'
    for i,j in zip(PYLON,SHOE,strict=True):
        leg=out[i]=sweeps(parts[i])
        base=parts[j]
        def foot(label,m,rows,steps,around):
            assert base.name==label and base.material==m
            assert np.sign(base.data[0][:,:,2].mean())==np.sign(leg.data[0][:,:,2].mean())
            out[j]=replace(base,data=(np.array(rows),steps,around))
        saddle(SimpleNamespace(skin=foot),leg)
    return out

FACE=-2858.35
MID=196.0625
WIDTH,HEIGHT,RADIUS=34.,10.25,2.5
LIP,DEPTH=.75,15.


def band(delta):
    # A true circular corner and a constant wall offset on all four flats.
    # Work in the YZ plane in the direction of increasing polar angle.
    a,b=HEIGHT/2.-RADIUS,WIDTH/2.-RADIUS
    yz=[]
    for j,(y,z) in enumerate(((a,b),(-a,b),(-a,-b),(a,-b))):
        for t in np.linspace(j*np.pi*.5,(j+1)*np.pi*.5,6):
            yz.append(np.array([y,z])+(RADIUS+delta)*np.array([np.cos(t),np.sin(t)]))
        nxt=yz[-1].copy()
        nxt[j%2]*=-1.
        yz.extend(np.linspace(yz[-1],nxt,3 if j%2==0 else 9)[1:-1])
    return np.asarray(yz)


def zip_face(rim,slot):
    """Minimise long edges on the thin face with a monotone walk of the
    two rings. A radial sort alone fails at the long flat of the aperture.
    Both floating and packed positions have to agree on every winding."""
    def order(points):
        ang=np.arctan2(points[:,1],points[:,0])
        ids=np.argsort(ang)
        ids=np.roll(ids,-np.argmin(abs(ang[ids])))
        return np.r_[ids,ids[0]]
    a=order(rim)
    b=order(slot)+len(rim)
    verts=np.vstack([rim,slot])+[MID,0.]
    v=np.stack((verts,np.rint(verts.astype('f')*8.)/8.))
    def area(t):
        u,p,q=v[:,t].transpose(1,0,2)
        A,B=p-u,q-u
        return (A[:,1]*B[:,0]-A[:,0]*B[:,1]).min()
    def score(t):
        w=area(t)
        if w<=.002:return np.inf
        tri=verts[t]
        return (((tri-np.roll(tri,1,0))**2).sum()/w)**1.4
    solutions={(0,0):(0.,[])}
    for i,x in enumerate(a):
        for j,y in enumerate(b):
            if (i,j)not in solutions:continue
            base,rows=solutions[i,j]
            for u,w,t in ((i+1,j,[x,y,a[(i+1)%len(a)]]),(i,j+1,[x,y,b[(j+1)%len(b)]])):
                if u>=len(a)or w>=len(b):continue
                distance=base+score(t)
                if distance<solutions.get((u,w),(np.inf,))[0]:
                    solutions[u,w]=(distance,rows+[t])
    return np.asarray(solutions[len(rim),len(slot)][1],'i')


def port(rim):
    """Return a manifold continuation of the incoming rim. Preserve the
    seam at the blind end so it shades as a separate internal surface."""
    assert rim.shape==(64,3) and np.max(abs(rim[:,0]-FACE))<.0006
    assert abs(rim[:,1].mean()-MID)<.1
    x=rim[:,0].mean()
    origin=[MID,0.]
    vs=[rim]
    ns=[np.broadcast_to([-1.,0.,0.],rim.shape)]
    fs=[]
    w=band(0.)
    side=band(1.)-w
    count=len(w)
    k=np.arange(count)
    seam=len(rim)
    for row,t in enumerate([0.,np.pi/6,np.pi/3,np.pi/2,None]):
        # Quarter circle easing into the port. There are two coincident
        # loops only at the hard transition from wall to closure.
        s,c=(1.,0.)if t is None else (np.sin(t),np.cos(t))
        d=DEPTH if t is None else LIP*(1.-c)
        b=w+side*LIP*(1.-s)
        vs.append(np.column_stack((np.full(count,x+d),b+origin)))
        ns.append(np.column_stack((-np.full(count,c),-s*side)))
        if not row:fs.append(zip_face(rim[:,1:]-origin,b))
        else:
            i=k+seam+(row-1)*count
            j=np.roll(i,-1)
            fs.extend([np.stack(t,1)for t in ((i,i+count,j),(j,i+count,j+count))])
    tip=seam+5*count
    vs.extend([vs[-1],np.asarray([[x+DEPTH,MID,0.]])])
    ns.append(np.tile([-1.,0.,0.],(count+1,1)))
    fs.append(np.stack((k+tip,np.full(count,tip+count),np.roll(k,-1)+tip),axis=1))
    v,n,f=np.concatenate(vs),np.concatenate(ns),np.vstack(fs).astype('i')
    a,b,c=v[f].transpose(1,0,2)
    dot=(np.cross(b-a,c-a)*n[f].mean(1)).sum(1)
    if np.any(dot<=0.):raise ValueError(('port orientation',np.where(dot<=0.)[0][:10]))
    return v,n,f,tip


def terminal(v,f):
    sel=np.all(np.abs(v[f,0]-FACE)<.0006,axis=1)
    ids=np.unique(f[sel])
    assert sel.sum()==62 and ids.shape==(64,)
    return ids,sel


def finish(piece):
    from sculpt import part_mesh
    assert piece.group==0 and piece.material==1 and piece.kind=='skin'
    a,b=part_mesh(piece)
    ids,mask=terminal(a,b)
    v,n,f,tip=port(a[ids,:3])
    tone=np.ones(len(v))
    tone[tip:]=8
    index=np.r_[ids,np.arange(len(a),len(a)+len(v)-len(ids))]
    assert np.allclose(a[ids,3:6],n[:len(ids)])
    points=np.vstack([a,np.column_stack([v,n,tone])[len(ids):]])
    facets=np.vstack([b[~mask],index[f]])
    out=replace(piece,kind='installed',data=(points,facets))
    return out


def equip(parts):
    out=fittings(parts)
    out[0]=finish(parts[0])
    return out
