"""A526 STEP hardware, closed clay body and a local cut of the existing paint UV set.

Keep printed surfaces on the old polygon corners, including both copies at
UV seams. Solid operations on a welded, high precision copy supply only the
cut topology, wall material and barycentric interpolation weights.
"""
from pathlib import Path
import numpy as np
import sys

from forebody_wall_fit import setup,read,digest
from forebody_stud import axes,DEPTH,RADIUS,LOCAL,CODE
from forebody_stud_fit import KIT,verify,BASE,signature
from forebody_rear_package import reimport
from forebody_chin import apply
from forebody_arch import save

HERE=Path(__file__).resolve().parent


def pierce(pos,cell,seats,n=108):
    """Subtract six blind cylindrical seats. Track each face back to the old UV triangle."""
    import manifold3d as mf
    # Position seams in the render asset are held as independent loops.
    points,inv=np.unique(pos.astype('d'),axis=0,return_inverse=True)
    t=inv.ravel()[cell]
    group=mf.Manifold.reserve_ids(1)
    solid=mf.Manifold(mf.Mesh64(points,np.asarray(t,'Q'),run_index=np.array([0,t.size],'Q'),
                  run_original_id=np.array([group],'I'),face_id=np.arange(len(t),dtype='Q')))
    assert solid.status()==mf.Error.NoError and solid.volume()>0,(solid.status(),solid.volume())
    cutters=[]
    for j,(p,axis)in enumerate(seats):
        u,w=axes(axis)
        surf=mf.Manifold.cylinder(DEPTH+7.,RADIUS,RADIUS,n)
        cutters.append(surf.transform(np.column_stack((u,w,axis,p-DEPTH*axis))))
    fresh=solid-mf.Manifold.batch_boolean(cutters,mf.OpType.Add)
    assert fresh.status()==mf.Error.NoError
    mesh=fresh.to_mesh64()
    v=mesh.vert_properties[:,:3]
    f=np.asarray(mesh.tri_verts,'i')
    origins=np.repeat(mesh.run_original_id,np.diff(np.array(mesh.run_index,'l'))//3)
    assert len(origins)==len(f)
    owner=np.asarray(mesh.face_id,'i')
    keep=origins==group
    old=owner[keep]
    # Barycentric provenance for original split normals and UVs.
    a,b,c=pos.astype(float)[cell[old]].transpose(1,0,2)
    d1,d2=b-a,c-a
    m=np.stack([d1,d2,np.cross(d1,d2)],axis=2)
    local=np.linalg.solve(m,(v[f[keep]]-a[:,None]).transpose(0,2,1)).transpose(0,2,1)
    weights=np.concatenate((1.-local[:,:,:2].sum(2,keepdims=True),local[:,:,:2]),axis=2)
    error=abs((weights@pos[cell[old]])-v[f[keep]]).max()
    assert error<.000025 and weights.min()>-.00015,(error,weights.min())
    print('Carve',len(points),len(v),len(f),int(keep.sum()),error,
          float(solid.volume()-fresh.volume()),flush=True)
    return v,f,keep,old,weights,float(solid.volume()-fresh.volume())


def painted(c,p,seats):
    import glb
    from forebody_panels import arrays,category
    previous=glb.specific
    try:
        glb.specific=lambda car:[p]if car is c else previous(car)
        panels=[a for a in glb.panels(c)if a.group==0 and category(a)=='paint']
    finally:
        glb.specific=previous
    assert [len(q.v)for q in panels[-3:]]==[8515,64,64]
    v,f=arrays(panels)['0-paint']
    xyz=v[-8643:,:3].astype('d')
    cells=f[-16764:]-990
    assert xyz.shape==(8643,3) and len(f)==18012 and cells.min()==0 and cells.max()==8642
    new,t,keep,old,weights,removed=pierce(xyz*1000.,cells,seats)
    assert 7010.<removed<7370.
    assert len(new)>len(xyz) and len(t)>len(cells)
    # Keep surviving positions bitwise intact in Blender.
    assert float(abs(new[t[keep]]*.001-weights@xyz[cells[old]]).max())<1.e-8
    print('Outer skin',len(t),len(old),'removed',round(removed,6),flush=True)
    walls=t[~keep]
    middle=new[walls].mean(axis=1)
    centres,axis=np.array(seats).transpose(1,0,2)
    h=((middle[:,None]-centres[None])*axis).sum(axis=2)
    station=np.linalg.norm(middle[:,None]-centres[None],axis=2).argmin(1)
    rel=new[walls]-centres[station,None]
    normal=axis[station,None,:]
    along=(rel*normal).sum(axis=2)
    radial=rel-along[:,:,None]*normal
    radii=np.linalg.norm(radial,axis=2)
    floor=abs(along+DEPTH).max(axis=1)<1.e-6
    assert min(radii[~floor].ravel())>10.77 and floor.any()
    ns=np.where(floor[:,None,None],normal,-radial/np.maximum(radii[:,:,None],1.e-8))
    assert np.allclose(np.linalg.norm(ns,axis=2),1.)
    rows=dict(old=xyz.astype('f'),tri=cells,new=(new*.001).astype('f'),faces=t,keep=keep,
              source=old,bary=weights.astype('f'),normals=ns.astype('f'))
    return rows


def ceramic(solid):
    from forebody_joint_mesh import nodes,weld
    from OCP.IMeshTools import IMeshTools_Parameters
    from OCP.BRepTools import BRepTools
    opt=IMeshTools_Parameters()
    opt.Angle=.308
    opt.AngleInterior=.41
    opt.Deflection=.138
    opt.DeflectionInterior=.29
    opt.MinSize=.008
    BRepTools.Clean_s(solid)
    row,arr=weld(nodes(solid,'Spot faced cap',opt),solid)
    assert not row['fallbackCount'] and row['error']<.0015,row
    return row,arr


def sample(root,work):
    setup(root)
    from forebody_datum_survey import surfaces
    from forebody_chin_packet import clay_skin
    from forebody_wall_packet import gypsum
    from forebody_service_packet import finish
    check=root/'Checks/A526-Studs.json'
    record=verify(root,read(check))
    c,_,datum=surfaces(root)
    cap=apply(c,datum,pose=read(root/BASE)['fit'])[0]
    assert signature(cap)==record['net']
    centres=[(np.array(r['centre']),np.array(r['axis']))for r in record['axes']]
    payload=painted(c,cap,centres)
    solids=reimport(root/record['file'],c,record['items'],**KIT)
    clay=clay_skin(cap)
    before=gypsum(c,[clay],[clay],[0])
    old=before['0_before_P']
    print('Old',old.shape,old.min(0),old.max(0),np.unique(before['0_before_M']),flush=True)
    levels=np.unique(before['0_before_M'])
    assert len(levels)==1
    parts=[]
    for item in record['items']:
        i=item['local']
        row,(v,f,n,_)=ceramic(solids[i]) if not i else finish(solids[i],False)
        pts=v.astype('d')+row['origin']
        ns=n.astype('d').reshape(-1,3)/32767.
        ns/=np.linalg.norm(ns,axis=1,keepdims=True)
        job=dict(item,net=record['net'],triangles=len(f),vertices=len(v),
                 delta=row['error'],signed=row['mesh'])
        print(i,len(f),len(v),row['error'],row['fallbackCount'],flush=True)
        if not i:
            payload.update({k:a for k,a in before.items() if '_before_' in k})
            pts[:,0]-=c.front
            key='0_now_'
            assert np.allclose(pts.min(0)*.001,old.min(0),atol=.00035)
            assert np.allclose(pts.max(0)*.001,old.max(0),atol=.00035)
            for t,arr in zip('PFNSMV',(pts*.001,f.ravel(),ns,np.full(len(f),3,'i'),
                                      np.full(len(f),levels[0]),row['mesh']),strict=True):
                payload[key+t]=np.asarray(arr)
            render=pts*.001
        else:
            key=str(i)
            job.update(origin=row['origin'])
            render=v*.001
            payload[key+'P']=render
            payload[key+'F']=f
            payload[key+'N']=ns.astype('f')
        a,b,d=render.astype('f').astype('d')[f].transpose(1,0,2)
        dots=(np.cross(b-a,d-a)*ns.reshape(-1,3,3).mean(1)).sum(1)
        print('Winding',dots.min(),int((dots<=1.e-14).sum()),flush=True)
        assert not row['fallbackCount'] and dots.min()>1.e-14
        parts.append(job)
    return record,parts,payload


def run(root,work):
    from forebody_wall_packet import archive
    report,jobs,rows=sample(root,work)
    layer=root/'A526-StudsPatch.npz'
    archive(layer,rows,False)
    plan=dict(code=CODE,checks=digest(root/'Checks/A526-Studs.json'),step=report['sha256'],jobs=jobs,
              patch=digest(layer),authors={name:digest(HERE/name) for name in (
                   'forebody_stud_packet.py','forebody_chin_packet.py','forebody_service_packet.py',
                   'forebody_joint_mesh.py','forebody_panels.py')})
    dest=work/'checks/A526-StudsPacket.json'
    if dest.exists():
        assert read(dest)==plan
    else:save(dest,plan)
    print('Packed',len(jobs),len(rows['faces']),sum(j['triangles'] for j in jobs),flush=True)


if __name__=='__main__':
    assert __debug__
    run(*(Path(p).resolve() for p in sys.argv[1:]))
