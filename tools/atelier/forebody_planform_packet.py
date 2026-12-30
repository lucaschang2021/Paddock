"""Meshing for three photo-based profiles, from the actual STEP interfaces.

Short-lived payloads live in the fixed profile directory. Affected paint
loops are expressed in the signed race mesh's local coordinate system.
"""
import os,sys,json
from pathlib import Path
import numpy as np
if __name__=='__main__':
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))
from forebody_planform_fit import verify,kit,baseline,reimport,digest,read,fingerprint
from forebody_stud_packet import painted
from forebody_service_packet import finish
from forebody_chin_packet import paint
from forebody_wall_packet import archive
from forebody_front_package import panels
from forebody_arch import save


def body(code,part,solid):
    if code=='A526':
        from forebody_joint_mesh import nodes,weld
        from OCP.IMeshTools import IMeshTools_Parameters
        from OCP.BRepTools import BRepTools
        # The revised six counterbores require their own edge tolerance.
        opt=IMeshTools_Parameters()
        opt.Angle=.288
        opt.AngleInterior=.35
        opt.Deflection=.105
        opt.DeflectionInterior=.22
        opt.MinSize=.005
        BRepTools.Clean_s(solid)
        row,arr=weld(nodes(solid,'Spot faced cap',opt),solid)
        assert not row['fallbackCount'] and row['error']<.0015,row
        return row,arr
    # Sample both periodic directions of the signed loft. This keeps
    # the tiny reverse bend inside the R26 scoop on its own rows.
    # Lining is a colour split with coincident loops on the same surface.
    from dataclasses import replace
    from forebody_chin_packet import clay_skin
    from forebody_joint_mesh import weld
    v,f=clay_skin(replace(part,lining=())).data
    p=v[:,[0,2,1]]*[1.,-1.,1.]
    n=v[:,[3,5,4]]*[1.,-1.,1.]
    row,arrays=weld((p,f,n,np.zeros(len(f),'B')),solid)
    assert row['error']<.0015,row
    return row,arrays


def seats_at_float_precision(records,seats):
    # Some valid manifold triangles at the six seat lips are too slender
    # for Blender float coordinates. Change the angular sampling rather
    # than flipping normals, merging loops or deleting small triangles.
    from forebody_stud_packet import pierce,DEPTH
    xyz=records['old'].astype('d')
    cells=records['tri']
    for count in (124,130,144,150,164,152,168,172,180,200):
        v,t,keep,old,w,removed=pierce(xyz*1000.,cells,seats,n=count)
        assert 7010.<removed<7370.
        pos=(v*.001).astype('f')
        same=np.nonzero(np.abs(w-1.)<1.e-7)
        i,j,k=same
        pos[t[keep][i,j]]=xyz[cells[old[i],k]]
        assert abs(pos[t[keep]]-w@xyz[cells[old]]).max()<.0000007
        centres,axis=np.array(seats).transpose(1,0,2)
        p=v[t[~keep]]
        ix=np.linalg.norm(p.mean(1)[:,None]-centres[None],axis=2).argmin(1)
        direction=axis[ix,None]
        u=p-centres[ix,None]
        h=(u*direction).sum(2)
        radial=u-h[:,:,None]*direction
        radius=np.linalg.norm(radial,axis=2)
        bottom=abs(h+DEPTH).max(1)<1.e-6
        assert bottom.any() and radius[~bottom].min()>10.77
        normals=np.where(bottom[:,None,None],direction,-radial/np.maximum(radius[:,:,None],1.e-8))
        m=np.empty((len(t),3,3),'d')
        m[keep]=w@records['tipNormals'][cells[old]]
        m[~keep]=normals
        a,b,c=pos.astype('d')[t].transpose(1,0,2)
        dots=(np.cross(b-a,c-a)*m.mean(1)).sum(1)
        print('Lathe',count,float(dots.min()),int(sum(dots<=0.)),flush=True)
        if dots.min()>1.e-12:
            records.update(new=pos,faces=t,keep=keep,source=old,bary=w.astype('f'),
                           normals=normals.astype('f'),lathe=np.asarray(count))
            return
    raise ValueError('Float32 socket lips require resampling')


def payload(root,c):
    design=verify(root,c)
    car,old,new=baseline(root,c)
    assert design['net']==fingerprint(new[0].data[0])
    # The latch stacks, legs and actuator sleeve have no paint UVs.
    # They are removed from their original batches and mounted individually
    # from the machined solids below. Keep them out of the shell patch.
    films=new
    if c=='A526':
        from glb import PAINTED
        films=old.copy()
        for i in (0,13,14):films[i]=new[i]
        machined={rec['local']for rec in design['items']}
        for i,(a,b) in enumerate(zip(films,new,strict=True)):
            if a is b:continue
            assert i in machined and a.material not in PAINTED and a.material==b.material
    z=paint(car,old,films)
    sectors=sorted({k.split('_')[0]for k in z})
    if c=='A526':
        axes=[(np.asarray(t['centre']),np.asarray(t['axis']))for t in design['axes']]
        records=painted(car,new[0],axes)
        v,f=panels(car,[new[0]])['0-paint']
        assert np.array_equal(v[990:9633,:3],records['old'])
        assert np.array_equal(f[1248:18012]-990,records['tri'])
        records['tipNormals']=v[990:9633,3:6]
        seats_at_float_precision(records,axes)
        z.update(records)
    shapes=reimport(root/design['file'],car,design['items'],**kit(c))
    jobs=[]
    for r in design['items']:
        i=r['local']
        solid=shapes[i]
        # Use fine hardware tessellation at the telescoping sleeve, at
        # the two latch stacks and at every lock. Only the two large
        # mounting legs can use the coarser fairing tolerance.
        row,(v,f,n,_)=body(c,new[0],solid) if not i else finish(solid,r['part']=='Nose pylon')
        # Assembly volumes use 1e-8 integration. Keep the same precision
        # for deeply folded lofts instead of the mesher's coarser estimate.
        from forebody_rear_package import volume
        exact=volume(solid)
        assert abs(exact-r['volume'])<max(.002,r['volume']*.000002)
        row['error']=abs(row['mesh']/exact-1.)
        assert row['error']<.00155,(i,row['error'])
        pts=v.astype('d')*.001
        ns=n.astype('d').reshape(-1,3)/32767.
        ns/=np.linalg.norm(ns,axis=1,keepdims=True)
        a,b,d=pts.astype('f').astype('d')[f].transpose(1,0,2)
        area=np.cross(b-a,d-a)
        dots=(area*ns.reshape(-1,3,3).mean(1)).sum(1)
        print('CAD',c,i,len(pts),len(f),round(row['error']*100,5),
              'dot',float(dots.min()),row['fallbackCount'],flush=True)
        assert not row['fallbackCount'] and dots.min()>1.e-14
        key=str(i)
        z[key+'P']=pts.astype('f')
        z[key+'F']=f
        z[key+'N']=ns.astype('f')
        job=dict(r,origin=row['origin'],triangles=len(f),vertices=len(v),signed=row['mesh'],
                 delta=row['error'],winding=float(dots.min()))
        if 0<i<1148:
            from glb import part_mesh,offset,PAINTED
            p=old[i]
            assert p.material not in PAINTED
            v0,f0=part_mesh(p)
            v0[:,0]+=offset(car,p.group)
            prev=v0[:,[0,2,1]]
            prev[:,1]*=-1.
            z[key+'Match']=prev
            job.update(parentFaces=len(f0))
        jobs.append(job)
    return z,dict(code=c,jobs=jobs,sectors=sectors,source=design['sha256'],net=design['net'],
                  shift=-car.front*.001,axes=design['axes'],
                  author=digest(Path(__file__)),parent=digest(root/'Checks'/(c+'-Surface.json')))


def prepare(root,c,mode):
    work=Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    pack=work/'profile'/(c+'-Planform.npz')
    paper=work/'checks'/(c+'-PlanformPacket.json')
    assert mode in ('verify','publish','test')
    if mode=='verify':
        row=read(paper)
        assert row['packet']==digest(pack) and row['author']==digest(Path(__file__))
        assert row['net']==verify(root,c)['net']
        return
    z,meta=payload(root,c)
    if mode=='publish':
        if pack.exists():
            assert paper.is_file() and read(paper)['packet']==digest(pack)
        archive(pack,z,True)
        meta['packet']=digest(pack)
        save(paper,meta)
    print('Packet',c,len(meta['jobs']),meta['sectors'],flush=True)


if __name__=='__main__':
    assert __debug__
    for c in sys.argv[3:]:
        prepare(Path(sys.argv[1]).resolve(),c,sys.argv[2])
