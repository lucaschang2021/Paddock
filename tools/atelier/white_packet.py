"""Pack the exact audited triangles as welded, selectable quad strips.

This is a transient handoff to Blender's bundled Python. Only NumPy is
required by the recipient. Never bake a photo, scene or executable object.
"""
import os
os.environ['ATELIER_SERIES']='track'
from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np

from white_audit import GRID,assembly,geo_record,PLATES
from white_kinematics import Rig,UPPER_ONLY


def crc_surface(p,q,n,f,materials):
    # Coincident input rims have separate normal domains. Weld position
    # only, keeping the analytic normal of every original loop. The
    # 10 nm key is well below both tessellation and STEP tolerance here.
    _,take,remap=np.unique(np.rint(q.astype('d')*1.e5).astype('i'),axis=0,
                           return_index=True,return_inverse=True)
    remap=remap.reshape(-1)
    tri=remap[f]
    v=q[take].astype('d')
    a,b,c=(v-v[0])[tri].transpose(1,0,2)
    volume=np.sum(np.cross(a,b)*c)/6.
    edges=tri[:,[0,1,1,2,2,0]].reshape(-1,2).astype('i8')
    key=edges[:,0]*len(v)+edges[:,1]
    dual=edges[:,1]*len(v)+edges[:,0]
    if (np.any(key==dual) or not np.array_equal(np.sort(key),np.sort(dual))
            or len(np.unique(key))!=len(key) or volume<=0.):
        raise ValueError(('Surface boundary or orientation',p.name,volume))
    # A long, cambered aerofoil has extremely acute ear triangles at
    # the tips. Keep each planar end as a single ordered cap in Blender
    # so a rim bevel never offsets a diagonal into the next rail. The
    # corners retain their original loop normals, including the seam.
    caps=[]
    if p.name in ('Active rear flap shoulder','Lower rear flap shoulder',
                  'Active rear flap','Lower rear flap','Rear wing main plane',
                  'Main plane','First flap','Trim flap'):
        mask=np.ones(len(f),bool)
        for z in (q[:,2].min(),q[:,2].max()):
            end=np.all(abs(q[f,2]-z)<1.e-5,axis=1)
            if not end.any():continue
            faces=f[end]
            boundary=set()
            for x,y in faces[:,[0,1,1,2,2,0]].reshape(-1,2):
                if (y,x) in boundary:boundary.remove((y,x))
                else:boundary.add((x,y))
            mapping=dict(boundary)
            cycle=[min(mapping)]
            for _ in range(1,len(mapping)):cycle.append(mapping[cycle[-1]])
            assert len(set(cycle))==len(boundary)==len(faces)+2
            assert mapping[cycle[-1]]==cycle[0] and len(np.unique(materials[end]))==1
            caps.append((np.array(cycle),materials[end][0]))
            mask[end]=False
        a,b,c=a[mask],b[mask],c[mask]
        tri,f,materials=tri[mask],f[mask],materials[mask]
    # Pair only original rail triangles (a,b,c) and (c,d,a).
    # Keep ears and sharply twisted pairs on their source diagonal.
    ii=np.arange(0,len(tri)-1,2)
    paired=(f[ii,0]==f[ii+1,2]) & (f[ii,2]==f[ii+1,0])
    paired &= materials[ii]==materials[ii+1]
    fn=np.cross(b-a,c-a)
    fn/=np.linalg.norm(fn,axis=1,keepdims=True)
    paired &= np.sum(fn[ii]*fn[ii+1],axis=1)>.975
    if p.kind=='machined':paired[:]=False
    jj=ii[paired]
    # Both diagonals must have a well-conditioned, outward triangulation.
    a,b,c,d=v[np.column_stack((tri[jj],tri[jj+1,1]))].transpose(1,0,2)
    n1=np.cross(b-a,d-a)
    n2=np.cross(c-b,d-b)
    keep=(n1*fn[jj]).sum(1)>1.e-7
    keep&=(n2*fn[jj]).sum(1)>1.e-7
    jj=jj[keep]
    size=np.full(len(f),3,'i')
    size[jj]=4
    size[jj+1]=0
    corners=np.column_stack((f,np.full(len(f),-1,'i')))
    corners[jj,3]=f[jj+1,1]
    idx=corners[np.arange(4)[None,:]<size[:,None]]
    mat=materials[size>0]
    size=size[size>0]
    for loop,finish in caps:
        size=np.append(size,np.int32(len(loop)))
        idx=np.concatenate([idx,loop])
        mat=np.append(mat,finish)
    return v,remap[idx].astype('i'),n[idx],size,mat,volume


def category(piece):
    if piece.name.startswith('Camera 2 '):return '14 • Nose instrumentation'
    g=piece.group
    if g in (8,9,10,11):return ('07 • Front left','08 • Front right',
                               '09 • Rear left','10 • Rear right')[g-8]
    if g==1:return '02 • Front wing'
    if g==2:return '11 • Rear wing'
    if g==7:return '06 • Floor and diffuser'
    if g in (3,4):return '04 • Sidepods and outlets'
    if g==6:return '03 • Cockpit and Halo'
    if g==5:return '13 • Power unit cover'
    n=piece.name.lower()
    if any(k in n for k in ('suspension','wishbone','pivot','rod end','damper',
           'track rod','rocker','push rod','pull rod','steering link','brake',
           'gearbox pickup','pickup pin','driveshaft','boot clamp','upright fork','rod boot')):
        return '05 • Suspension'
    if any(k in n for k in ('seat','headrest','head restraint','bolster','steering wheel',
           'steering column','grip','thumb','bucket','cockpit','cheek lining','buckle',
           'harness','webbing','belt','strap','adjuster','release','switch','woven',
           'dash','paddle','detent','binnacle','instrument surround','rpm indicator',
           'button','rail boss','pin drive')):
        return '03 • Cockpit and Halo'
    if any(k in piece.name for k in ('Rain light','RIS ','Rear camera','Crash box',
                   'Exhaust','Diffuser','Warning ring','Rear wing brace')):
        return '12 • Crash structure and optics'
    return '01 • Tub and nose'


def appearance(p,m):
    name=p.name.lower()
    if name.startswith('camera 2 '):
        finish=4 if p.material==23 else 3 if p.material in (6,7) else 1
        return np.full_like(m,finish)
    if name.startswith(('tyre size','slick')):return np.full_like(m,2)
    if any(k in name for k in ('rear camera glass','lens glass','mirror glass','mirror face','camera window','mirror signal lens')):
        return np.full_like(m,4)
    if name in ('lens','rain light','rain light optic','camera optic'):
        return np.full_like(m,4 if name in ('lens','rain light','camera optic') else 3)
    if name in ('camera lens surround','ris optical well','exhaust seam','wing pivot recess'):
        return np.full_like(m,3)
    if name in ('mirror signal well','mirror back seal'):return np.full_like(m,1)
    if name=='exhaust outlet':return np.where(m==1,1,3).astype('B')
    if any(k in name for k in ('inner lining','central flap housing','active wing servo',
                  'wing control bridge','wing end plate','nose pylon','rocker arm','actuator shoe')):
        return np.full_like(m,1 if p.material not in (6,7) else 3)
    return m


def bevel(part):
    # Circular profiles are already rolled. On wing tips, plates, and
    # solid flat cut ends use a sub-mm physical fillet in Blender only.
    n=part.name.lower()
    if n.startswith('camera 2 '):
        # The outer fairing already has a rolled return in the CAD surface.
        return .0 if n.endswith('housing') else .075 if n.endswith('glass') else .15
    if n=='mirror signal lens':return .13
    if n=='mirror shell':return .36
    if part.packed_fan:return .18
    if part.kind not in ('skin','rod'):return 0.
    if any(k in n for k in ('plane','flap','winglet','endplate','vane','fence','splitter',
           'wing brace','strake','shutter','diffuser','bargeboard','gurney','dorsal',
           'stay','floor','bracket','separator','footplate','wishbone','actuator','pylon',
           'plate','pedestal','lip','guide','airfoil','wake board','rocker arm')):
        return .29 if part.kind=='skin' else .14
    if any(k in n for k in ('rotor','spindle','screw','socket','bolt','pin','nut','fastener')):
        return .12
    return 0.


def decode_car(s):
    return next(c for c in GRID if c.code.replace(' ','-')==s)


def packet(car,path):
    code=car.code.replace(' ','-')
    bundle=assembly(car)
    spec=geo_record(car,bundle)
    assert spec['widthMM']<=1900. and spec['wheelbaseMM']<=3400.
    assert not spec['nearZeroArea'] and not spec['opposedNormals']
    assert all(abs(bounds[0][1])<1.e-5 for bounds in spec['tyreBoundsMM'])
    parts,v,n,f,m,labels,stats,digest=bundle
    rig=Rig(car,parts,stats)
    info=[]
    fields=[[] for _ in range(5)]
    offset=0
    for piece,st,bone in zip(parts,stats,rig.group):
        start=offset
        offset+=st[2]
        tris=f[start:offset]
        lo,hi=tris.min(),tris.max()+1
        color=appearance(piece,m[start:offset])
        mesh=crc_surface(piece,v[lo:hi],n[lo:hi],tris-lo,color)
        for column,arr in zip(fields,mesh[:5]):column.append(arr)
        info.append([piece.name,piece.group,category(piece),bone,bevel(piece),
                     len(mesh[0]),len(mesh[1]),len(mesh[3]),round(mesh[-1],6)])
    assert offset==len(f)
    groups=('L','F','R','K','D')
    motion=[]
    for t in np.linspace(0.,1.,25):
        t=t*t*(3.-2.*t)
        poses=rig.pose(t*rig.forward,t*rig.aft)
        motion.append([np.column_stack(poses[g]) for g in groups])
    header=dict(code=code,team=car.id,parts=info,frontAxle=car.front,wheelbase=car.wheelbase,
                width=spec['widthMM'],hash=digest,triangles=len(f),plates=PLATES,
                groups=groups,mode=['Corner_HighDownforce','Straight_LowDrag'],
                frontCount=1 if car.id in UPPER_ONLY else 2,front=rig.forward,back=rig.aft)
    kwargs={key:np.concatenate(rows) for key,rows in zip(
        ('points','loops','normals','size','materials'),fields)}
    with path.open('wb') as stream:
        np.savez(stream,header=np.frombuffer(json.dumps(header).encode(),np.uint8),
                 motion=np.array(motion),**kwargs)
    print(code,len(info),'closed solids',int((kwargs['size']==4).sum()),
          'quads',len(f),'source triangles',digest[:12],flush=True)


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('car')
    ap.add_argument('scratch',type=Path)
    opt=ap.parse_args()
    if opt.scratch.name!='WhitePacket.npz' or opt.scratch.is_symlink():
        ap.error('Use the dedicated WhitePacket.npz scratch slot')
    packet(decode_car(opt.car),opt.scratch)
