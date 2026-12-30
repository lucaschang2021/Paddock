"""Update the original editable white assembly in memory, then publish a
new standalone Blender file. Requires the original White/ series and an
equipped white_packet.py handoff. No library, driver or plugin dependencies.
"""
from hashlib import sha256
from pathlib import Path
from argparse import ArgumentParser
import bpy
import sys,json,os
import numpy as np

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from white_build import (BASIS,mapped,validate,part_object,collection,local_fillet,
                         select_camera,set_device,save_staged)
from white_materials import stripe

def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def component_index(scene):
    main=next(g for g in scene.collection.children if g.name.endswith('• Vehicle'))
    return main,sorted(main.all_objects,key=lambda ob:int(ob.name[:4]))


def ancestry(o):
    return (o['Part'],o['Group'],o.get('Control',''),o.parent.name if o.parent else '')


def geometry(mesh):
    p=np.empty(len(mesh.vertices)*3,'f')
    mesh.vertices.foreach_get('co',p)
    i=np.empty(len(mesh.loops),'i')
    mesh.loops.foreach_get('vertex_index',i)
    return p.reshape(-1,3),i


def links(o):
    p,i=geometry(o.data)
    result=sha256(p.tobytes())
    result.update(i.tobytes())
    n=np.empty((len(i),3),'f')
    o.data.corner_normals.foreach_get('vector',n.ravel())
    result.update(n.round(5).tobytes())
    result.update(repr(ancestry(o)).encode())
    return result.digest()


def payload(packet):
    with np.load(packet,allow_pickle=False)as z:
        head=json.loads(z['header'].tobytes())
        axis=np.asarray([head['frontAxle'],0.,0.])
        return (head,axis,mapped(z['points'],axis).astype('f'),z['loops'],
                z['normals']@BASIS.T,z['size'],z['materials'],z['motion'])


def portions(data):
    head,axis,p,idx,norm,size,mats,motion=data
    a=b=c=0
    for i,entry in enumerate(head['parts']):
        vc,nl,nf=entry[5:8]
        yield i,entry,(p[a:a+vc],idx[b:b+nl],norm[b:b+nl],size[c:c+nf],mats[c:c+nf])
        a+=vc
        b+=nl
        c+=nf
    assert (a,b,c)==(len(p),len(idx),len(size))


def check_rig(scene,data):
    head,axis,*_,motion=data
    actual={o.get('Control'):o for o in scene.objects if o.type=='EMPTY' and o.get('Control')}
    assert set(actual)==set(head['groups'])
    peak=0.
    for frame,pose in enumerate(motion,1):
        scene.frame_set(frame)
        for name,row in zip(head['groups'],pose,strict=True):
            state=np.asarray(actual[name].matrix_world)
            rot=row[:,:3]
            loc=mapped(rot@axis+row[:,3],axis)
            diff=max(abs(BASIS@rot@BASIS.T-state[:3,:3]).max(),abs(loc-state[:3,3]).max())
            peak=max(float(diff),peak)
    scene.frame_set(1)
    assert peak<.000003,(peak,scene.name)
    return actual,peak


def migrate(scene,data):
    head,axis,p,idx,norm,size,mats,motion=data
    assert scene['Chassis']==head['code'] and not bpy.data.libraries
    main,old=component_index(scene)
    count=len(old)
    assert count+7==len(head['parts']),(count,len(head['parts']))
    rig,peak=check_rig(scene,data)
    added=collection('14 • Nose instrumentation',main)
    colors=[bpy.data.materials[name]for name in ('MAT_Clay_PrimaryBody','MAT_Carbon_AeroStructural','MAT_Rubber_Tyre','MAT_Alloy_Mechanical','MAT_Optical_Insert')]
    prior={}
    touched=[]
    indices=[]
    unchanged=[]
    for i,row,args in portions(data):
        name,group,category,bone,bevel,vc,nl,nf,volume=row
        expected='%04d  %s'%(i+1,name)
        if i>=count:
            assert name.startswith('Camera 2 ') and not bone and category==added.name
            obj=part_object(expected,added,rig,row,*args,colors)
            touched.append(obj)
            continue
        obj=old[i]
        assert obj.get('Part')==name and obj.get('Group')==group and obj.get('Control','')==bone,(i,row[:4],ancestry(obj))
        a,b=geometry(obj.data)
        if a.shape==args[0].shape and np.max(np.abs(a-args[0]))<.00000005 and np.array_equal(b,args[1]):
            prior[i]=links(obj)
            unchanged.append(i)
            continue
        # Keep the original object, transform, assembly collection, keyframes,
        # modifiers and name. Replace only the data block for the changed solid.
        assert name not in ('Slick','Halo foot','Mirror glass'),name
        if name in ('Halo','Halo fairing'):
            assert head['code']=='W17' and group==6
            assert a.shape==args[0].shape
            motion_z=np.max(abs(a-args[0]),axis=0)
            assert max(motion_z[:2])<1.e-6 and .017<motion_z[2]<.025,(name,motion_z)
        shim=part_object('Bench • '+expected,added,rig,row,*args,colors)
        before=obj.data
        label=before.name
        obj.data=shim.data
        obj['Enclosed volume (mm3)']=float(volume)
        bpy.data.objects.remove(shim,do_unlink=True)
        if before.users==0:bpy.data.meshes.remove(before)
        obj.data.name=label
        touched.append(obj)
        indices.append(i)
    assert 30<=len(indices)<=85,(len(indices),[o['Part']for o in touched[:128]])
    scene['Source geometry SHA-256']=head['hash']
    scene['Source triangles']=head['triangles']
    scene['Closed components']=len(head['parts'])
    scene['Quad faces']=int(np.count_nonzero(size==4))
    scene['Revised components']=len(indices)
    scene['Reference']='Photo-constrained exterior study | 2026'
    scene.render.filepath='//'+head['code']+'-Assembly.png'
    for o in touched:o['Revision']='Forebody / 2026'
    local_fillet(touched,scene)
    select_camera(scene,'Salon',3200)
    scene.render.threads_mode='FIXED'
    scene.render.threads=6
    scene.render.use_persistent_data=False
    scene.frame_set(1)
    scene.cycles.device='CPU'
    print('Adjusted',head['code'],len(indices),'preserved',len(prior),'new',len(touched)-len(indices),flush=True)
    return prior,indices,peak


def readback(scene,data,prior,indices,peak):
    head=data[0]
    _,reloaded_peak=check_rig(scene,data)
    peak=max(peak,reloaded_peak)
    report=validate(scene,True)
    main,allparts=component_index(scene)
    assert len(allparts)==len(head['parts'])
    for i,row,args in portions(data):
        ob=allparts[i]
        a,b=geometry(ob.data)
        assert ob['Part']==row[0] and np.max(abs(a-args[0]))<5.e-8 and np.array_equal(b,args[1]),(i,ob.name)
        if i in prior:assert links(ob)==prior[i],(ob.name,'locked mesh')
    assert report['source']==head['hash']
    report.update(replaced=len(indices),replacedIndices=indices,preserved=len(prior),added=7,rigDelta=peak,
                  lockedDigest=sha256(b''.join(prior.values())).hexdigest(),
                  local=True,rigFrames=len(data[-1]),cameras=[o.name for o in scene.objects if o.type=='CAMERA'])
    return report


def run(basis,folder,packet,snapshots=None):
    data=payload(packet)
    code=data[0]['code']
    source=basis/(code+'.blend')
    source_hash=digest(source)
    output=folder/(code+'-Assembly.blend')
    stage=folder/('.'+code+'-QA.blend')
    assert folder.resolve()!=basis.resolve()and not source.is_symlink()
    assert not stage.exists()and not stage.is_symlink() and not output.is_symlink()
    baseline=None
    if snapshots is None:
        assert not output.exists(),output
    else:
        # Snapshot once before replacing the active name. The new file
        # is independently reloaded before it can become the default.
        assert snapshots.is_dir()and not snapshots.is_symlink()
        assert snapshots.resolve()!=folder.resolve()and snapshots.drive==folder.drive
        previous=json.loads((folder/'Assembly.json').read_bytes())[code]
        assert previous['original']==source_hash
        assert previous['file']==output.name and previous['sha256']==digest(output)
        backup=snapshots/output.name
        if not backup.exists():os.link(output,backup)
        assert not backup.is_symlink()and digest(backup)==previous['sha256']
        baseline=previous['sha256']
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.open_mainfile(filepath=str(source),load_ui=False,use_scripts=False)
    scene=bpy.context.scene
    prior,indices,peak=migrate(scene,data)
    validate(scene,False)
    scene['Original SHA-256']=source_hash
    try:
        save_staged(stage)
        bpy.ops.wm.open_mainfile(filepath=str(stage),load_ui=False,use_scripts=False)
        report=readback(bpy.context.scene,data,prior,indices,peak)
        assert source_hash==digest(source)
        report.update(original=source_hash,file=output.name,sha256=digest(stage),size=stage.stat().st_size)
        if baseline:
            assert digest(output)==baseline and report['sha256']!=baseline
            report.update(before=baseline,edition='fitted')
        stage.replace(output)
    finally:
        if stage.exists()and not stage.is_symlink()and stage.parent.resolve()==folder.resolve():stage.unlink()
    receipt=folder/'Assembly.json'
    log=json.loads(receipt.read_bytes()) if receipt.is_file()else {}
    log[code]=report
    temp=receipt.with_suffix('.pending')
    assert not temp.is_symlink() and not receipt.is_symlink()
    temp.write_text(json.dumps(log,indent=1,ensure_ascii=False),encoding='utf8')
    temp.replace(receipt)
    print('Verified',code,report['count'],'solids',report['evaluatedFaces'],'faces',output.stat().st_size,flush=True)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('basis',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('packet',type=Path)
    parser.add_argument('--snapshots',type=Path)
    o=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    assert __debug__ and o.packet.name=='WhitePacket.npz'
    run(o.basis,o.folder,o.packet,o.snapshots)
