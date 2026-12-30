"""Independent round trip via Blender's Khronos glTF importer."""
import bpy,json,sys
from hashlib import sha256
from pathlib import Path
import numpy as np
sys.dont_write_bytecode=True
digest=lambda p:sha256(p.read_bytes()).hexdigest()
def verify(folder,code):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    new=folder/(code+'-Display.gltf')
    check=json.loads((folder/'Checks'/(code+'-Display.json')).read_bytes())
    assert digest(new)==check['sha256'] and digest(folder/check['buffer'])==check['binary']
    result=bpy.ops.import_scene.gltf(filepath=str(new),merge_vertices=False,import_pack_images=True)
    assert 'FINISHED'in result
    objects=[o for o in bpy.context.scene.objects if o.type=='MESH']
    assert all(o.visible_get() and not o.hide_render for o in objects)
    names=[m.name for m in bpy.data.materials]
    assert all('Livery.'+key in names for key in ('circuit','season','mix1','mix2','mix3')),names
    assert all(k in names for k in ('Cured return','Rear • Black ox','Rear • Bearing','Rear • Titanium'))
    assert all(i.packed_file for i in bpy.data.images if i.source=='FILE' and i.users)
    triangles=sum(len(o.data.loop_triangles) for o in objects)
    assert triangles==check['triangles']['total'],(code,triangles,check['triangles'])
    shell=[o for o in objects if 'role'in o or 'parts'in o]
    assert len(objects)==len(shell)+check['baseMeshes']
    assert sum(len(o.data.loop_triangles)for o in shell)==check['triangles']['installed']
    assert sum('parts'in o for o in shell)==1
    verts=[]
    for o in objects:
        v=np.empty((len(o.data.vertices),3),'f')
        o.data.vertices.foreach_get('co',v.ravel())
        assert o.data.has_custom_normals,(o.name,'normals')
        verts.append(v@np.array(o.matrix_world)[:3,:3].T+np.array(o.matrix_world)[:3,3])
    v=np.vstack(verts)
    width=np.ptp(v[:,1])*1e3
    assert np.isfinite(v).all()and 1800.<width<=1900. and abs(v[:,2].min())<1e-6,(code,v.min(0),v.max(0))
    print('Opened',code,triangles,len(shell),round(width,3),flush=True)
    return {'sha256':check['sha256'],'input':check['original'],'width':round(float(width),5),
            'lowest':round(float(v[:,2].min())*1e3,5),'triangles':triangles,'loaded':len(objects),
            'installed':len(shell),'materials':names,'version':bpy.app.version_string}

if __name__=='__main__':
    root,*codes=sys.argv[sys.argv.index('--')+1:]
    root=Path(root).resolve()
    assert root.name=='Forebody'and __debug__
    records={x:verify(root,x)for x in codes}
    if len(records)==11:
        index=root/'Checks'/'Displays.json'
        out=index.with_suffix('.pending')
        assert not out.is_symlink()and not index.is_symlink()
        out.write_text(json.dumps(records,ensure_ascii=False,indent=1,allow_nan=False)+'\n',encoding='utf8')
        out.replace(index)
