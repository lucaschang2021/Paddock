"""Record object-addressed paint and machining targets in existing scenes."""
import bpy,sys,os,json
import numpy as np
from pathlib import Path
args=sys.argv[sys.argv.index('--')+1:]
root,latest=map(Path,args[:2])
def read(p):return json.loads(p.read_bytes())
def report(val):
    try:return list(val)
    except TypeError:return val

def study(code):
    front=(root/(code+'-Front.blend')).is_file()
    assembly=root/(code+('-Front.blend'if front else'-Finish.blend'))
    bpy.ops.wm.open_mainfile(filepath=str(assembly),load_ui=False,use_scripts=False)
    sc,=[q for q in bpy.data.scenes if q.name.startswith(code) and '01  'in q.name and not q.library]
    bpy.context.window.scene=sc
    result=dict(scene=sc.name,frame=sc.frame_current,source=assembly.name,meshes=[],materials={},world=tuple(sc.world.color),camera=[list(r)for r in sc.camera.matrix_world],units=sc.unit_settings.scale_length)
    for ob in sc.objects:
        if ob.type!='MESH'or ob.hide_render:continue
        m=ob.active_material
        if m is None:continue
        mesh=ob.data
        n=len(mesh.vertices)
        bounds=np.array(ob.bound_box)
        res=dict(name=ob.name,origin=ob.library.filepath if ob.library else '',mesh=ob.data.name,
                 vertices=n,faces=len(mesh.polygons),mat=m.name,slots=[x.material.name if x.material else None for x in ob.material_slots],
                 uv=[k.name for k in mesh.uv_layers],mods=[q.name for q in ob.modifiers],
                 group=ob.users_collection[0].name,keys=list(ob.keys()),
                 transform=[list(v) for v in ob.matrix_world],
                 bounds=(np.stack([bounds.min(0),bounds.max(0)])*1000.).round(2).tolist())
        result['meshes'].append(res)
        if m.name in result['materials']or not m.node_tree:continue
        tree=m.node_tree
        bsdf=next((n for n in tree.nodes if n.type=='BSDF_PRINCIPLED'),None)
        if not bsdf:continue
        props=['Base Color','Roughness','Metallic','Specular IOR Level','Anisotropic','Coat Weight','Coat Roughness','Normal']
        data={p:(b.links[0].from_node.name if b.is_linked else report(b.default_value))for p in props for b in (bsdf.inputs[p],)}
        result['materials'][m.name]=dict(params=data,kind=m.library.filepath if m.library else '',
            graph=[(n.type,n.label)for n in tree.nodes if n.label],
            textures=[(n.image.name,list(n.image.size))for n in tree.nodes if n.type=='TEX_IMAGE'and n.image])
    print('Study',code,len(result['meshes']),len(result['materials']),flush=True)
    return result

d={c:study(c)for c in args[2:]}
p=latest/'checks'/'SurfaceInventory.json'
assert not p.is_symlink()
p.write_text(json.dumps(d,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
