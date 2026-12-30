"""Extract the *installed* assembly from a verified Blender scene.

Only the substituted faces go through Blender. The existing body, wheels,
graphics, UV seams and the five material choices stay in their original GLB.
Run with a factory background Blender. No imported code from the scene.
"""
import json,os,sys,subprocess
from hashlib import sha256
from pathlib import Path
sys.dont_write_bytecode=True
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import bpy
import numpy as np

def digest(p):
    return sha256(p.read_bytes()).hexdigest()

def checked(root,code,kind):
    rec=json.loads((root/'Checks'/(code+'-'+kind+'.json')).read_bytes())
    target=root/rec['file']
    assert target.parent==root and not target.is_symlink() and digest(target)==rec['sha256']
    return rec

def block(seq,field,shape,dtype='f'):
    out=np.empty((len(seq),shape),dtype)
    seq.foreach_get(field,out.ravel())
    return out

def rows(obj,graph,hood=False,roll=False):
    """Corner normals and UVs are independent of the positional weld."""
    item=obj.evaluated_get(graph)
    mesh=item.data
    mesh.calc_loop_triangles()
    matrix=np.asarray(item.matrix_world)[:3]
    trans=matrix[:,3]
    basis=matrix[:,:3]
    assert np.linalg.det(basis)>0
    corners=block(mesh.loop_triangles,'loops',3,'i')
    parts=block(mesh.loop_triangles,'material_index',1,'i').ravel()
    if roll:assert set(parts)=={0,1}
    elif not hood:assert set(parts)=={0}
    else:
        slots=[]
        for slot in obj.material_slots:
            name=slot.material.name
            # On cars with selectable T-cam colours the *whole* paint
            # shader is named after the per-session camera treatment.
            if 'Livery.'in name or ' / Camera 1 / 'in name:slots.append(1)
            elif 'Inner lining'in name:slots.append(0)
            elif 'Twill carbon'in name:slots.append(2)
            else:raise ValueError((obj.name,name))
        assert len(slots)==len(set(slots))
        parts=np.array(slots,'i')[parts]
        assert 1 in parts
    points=block(mesh.vertices,'co',3)@basis.T+trans
    points[:,[1,2]]=points[:,[2,1]]*[1.,-1.]
    idx=block(mesh.loops,'vertex_index',1,'i').ravel()
    normals=block(mesh.corner_normals,'vector',3)@np.linalg.inv(basis)
    lengths=np.linalg.norm(normals,axis=1)
    assert abs(lengths-1.).max()<.001,(obj.name,float(lengths.min()))
    normals/=lengths[:,None]
    normals[:,[1,2]]=normals[:,[2,1]]*[1.,-1.]
    if hood:
        uv=block(mesh.uv_layers['Paint'].uv,'vector',2)
        uv[:,1]=1.-uv[:,1]
    for material in np.unique(parts):
        if roll and not material:continue
        use=corners[parts==material].ravel()
        vec=[points[idx[use]],normals[use]]
        if hood and material==1:vec.append(uv[use])
        data=np.ascontiguousarray(np.column_stack(vec),dtype='<f4')
        assert np.isfinite(data).all()
        # Byte identical attribute tuples only. Keep flats and longitude splits.
        _,unique,rev=np.unique(data.view('V'+str(4*data.shape[1])).ravel(),
                               return_index=True,return_inverse=True)
        values=data[unique]
        faces=rev.reshape(-1,3).astype('<u4')
        assert np.array_equal(values[faces.ravel()],data)
        yield int(material),values,faces

def extract(root,code,target):
    finish=checked(root,code,'Finish')
    rear=checked(root,code,'Rear')
    front=checked(root,code,'Rim')
    bpy.ops.wm.open_mainfile(filepath=str(root/finish['file']),load_ui=False,use_scripts=False)
    sc=bpy.data.scenes[finish['cars']['1']['name']]
    bpy.context.window.scene=sc
    assert not sc.library and not any(lib.is_missing for lib in bpy.data.libraries)
    assert sc['Rocker kit']==rear['sha256'] and sc['Lower returns']==front['sha256']
    sc.frame_set(1)
    graph=bpy.context.evaluated_depsgraph_get()
    channels={int(ob['Recessed kit']):ob for ob in sc.objects if 'Recessed kit'in ob}
    roll,=[ob for ob in sc.objects if 'Return STEP'in ob]
    assert len(channels)==rear['parts'] and roll['Return STEP']==front['sha256']
    stage={}
    for item in rear['items']:
        key=item['id']
        ob=channels[key]
        assert not ob.hide_render and ob.visible_get() and ob['Role']==item['role']
        count=0
        for m,v,f in rows(ob,graph,hood=item['role']==13):
            stage[str(key)+'-'+str(m)+'p']=v
            stage[str(key)+'-'+str(m)+'f']=f
            count+=len(f)
        if item['role']==13:
            assert finish['cars']['1']['seams'][str(key)]==[count,0,0]
        else:
            # On the mobile display keep the evaluated edge radius of the
            # spindle, eye, pin, mounting ears and retaining hardware.
            assert item['triangles']==len(ob.data.polygons)
            assert all(m.type=='BEVEL' and m.show_render and m.show_viewport for m in ob.modifiers)
            assert (count>=item['triangles'] if ob.modifiers else count==item['triangles']),(key,count)
    (_,v,f),=rows(roll,graph,roll=True)
    assert len(f)==front['paintTriangles']
    stage.update(rp=v,rf=f,resin=np.array(roll['Cured return']),sig=np.array(finish['sha256']))
    with target.open('wb') as fp:np.savez(fp,**stage)
    print('Captured',code,len(channels),sum(len(v) for k,v in stage.items() if k.endswith('f')),flush=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)

if __name__=='__main__':
    args=sys.argv[sys.argv.index('--')+1:]
    root,work=map(lambda x:Path(x).resolve(),args[:2])
    flag=args[2]
    assert __debug__ and flag in ('export','test','capture','refresh') and root.name=='Forebody'
    assert work.name=='latest' and work.parent.name=='paddock_atelier'
    tmp=work/'profile'/'Mounted.npz'
    assert not tmp.is_symlink() and not tmp.parent.is_symlink()
    for code in args[3:]:
        assert code.isascii() and code.replace('-','').isalnum()
        rec=root/'Checks'/(code+'-Display.json')
        if flag=='export' and rec.is_file():
            subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(here/'forebody_exchange.py'),
                            str(root),str(work),'verify',code],check=True)
            continue
        extract(root,code,tmp)
        if flag=='capture':break
        subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(here/'forebody_exchange.py'),
                        str(root),str(work),flag,code],check=True)
        if tmp.is_file() and not tmp.is_symlink():tmp.unlink()
