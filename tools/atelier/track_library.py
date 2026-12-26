"""Share each car's immutable geometry and packed images across its cameras.

The hero is an editable standalone Blender project. Keep all other projects
beside it or in the sibling Profiles and Sweeps directories. No absolute paths
or auto-run handlers are needed when moving the folder.
"""
from hashlib import sha256
import json
import os
from pathlib import Path

import bpy
import numpy as np


def vehicle(scene):
    group=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    return [ob for ob in group.all_objects if ob.type=='MESH']


def mesh_id(m):
    """Compare positions, winding, split normals and every paint coordinate."""
    h=sha256()
    def field(items,key,n=1,dtype='f'):
        data=np.empty(len(items)*n,dtype=dtype)
        if len(data):items.foreach_get(key,data)
        h.update(len(data).to_bytes(8,'little'))
        h.update(data)
    field(m.vertices,'co',3)
    field(m.loops,'vertex_index',1,'i')
    field(m.polygons,'loop_start',1,'i')
    field(m.polygons,'material_index',1,'i')
    field(m.polygons,'use_smooth',1,'?')
    field(m.corner_normals,'vector',3)
    for uv in m.uv_layers:
        h.update(uv.name.encode('utf8'))
        field(uv.uv,'vector',2)
    return h.hexdigest()


def paint_fields(m):
    """Coordinates a shader can read, beyond the base UV maps."""
    fields={}
    for attr in m.attributes:
        if attr.name not in ('Wheel radius mm','Chromatic wheel'):continue
        width,key={'FLOAT':(1,'value'),'FLOAT_COLOR':(4,'color')}[attr.data_type]
        data=np.empty(len(attr.data)*width,dtype='f')
        attr.data.foreach_get(key,data)
        fields[attr.name]=(attr.domain,attr.data_type,sha256(data).digest())
    return fields


def image_id(img):
    if img.source=='FILE' and img.packed_file:
        return (sha256(img.packed_file.data).hexdigest(),img.colorspace_settings.name,img.alpha_mode)


def hero_path(path,model):
    folder=path.parent
    if folder.name in ('Profiles','Sweeps'):folder=folder.parent/'Studio'
    return folder/(model.replace(' ','-')+'-hero.blend')


def current_library(edit,row):
    hero=hero_path(edit,row['code'])
    if hero==edit:return not row.get('library')
    lib=row.get('library',{})
    return (hero.is_file() and lib.get('master')==hero.name and
            lib.get('sha256')==sha256(hero.read_bytes()).hexdigest())


def share(scene,path):
    """Preserve object state, paint overrides and rolling tyre shape keys."""
    hero=hero_path(path,scene['Atelier model'])
    if hero==path:return {}
    master=json.loads(hero.with_suffix('.json').read_text(encoding='utf8'))
    stamp=sha256(hero.read_bytes()).hexdigest()
    if (master['scene']!='hero' or master.get('blend')!=stamp or
            master['glb']!=scene['Source model SHA-256']):
        raise ValueError('Wrong Blender master for '+path.name)
    parts=vehicle(scene)
    candidates=[ob for ob in parts if not ob.data.shape_keys and not ob.data.animation_data
                and len(ob.material_slots)==1 and not ob.vertex_groups]
    images=[img for img in bpy.data.images if img.users and img.source=='FILE' and not img.library]
    image_names={img.name for img in images}
    with bpy.data.libraries.load(str(hero),link=True) as (src,dst):
        dst.meshes=src.meshes
        dst.images=[name for name in src.images if name in image_names]
    available={}
    for mesh in dst.meshes:
        if mesh and len(mesh.materials)==1 and not mesh.shape_keys:
            available.setdefault(mesh_id(mesh),[]).append(mesh)
    # Object-level slots let a paint change without modifying shared data.
    used=set()
    for ob in candidates:
        m=ob.data
        options=available.get(mesh_id(m),[])
        if not options:continue
        required=paint_fields(m)
        if required:
            options=[x for x in options if required.items()<=paint_fields(x).items()]
            if not options:
                raise ValueError('Master is missing wheel coordinates for '+ob.name)
        linked=next((x for x in options if x.name==m.name),options[0])
        mat=ob.material_slots[0].material
        ob.data=linked
        ob.material_slots[0].link='OBJECT'
        ob.material_slots[0].material=mat
        used.add(m)
    for m in used:
        if not m.users:bpy.data.meshes.remove(m)
    textures={image_id(i):i for i in dst.images if i and i.packed_file}
    remapped=0
    for img in images:
        target=textures.get(image_id(img))
        if target:
            img.user_remap(target)
            if not img.users:bpy.data.images.remove(img)
            remapped+=1
    shared=[ob for ob in parts if ob.data.library]
    total=sum(len(ob.data.polygons) for ob in parts)
    linked=sum(len(ob.data.polygons) for ob in shared)
    if not shared or linked<total*.5:
        raise ValueError(f'Insufficient shared geometry {len(shared)}/{len(parts)} {linked}/{total}')
    lib=shared[0].data.library
    if any(ob.data.library!=lib for ob in shared):
        raise ValueError('Multiple geometry libraries in '+path.name)
    rel='//'+os.path.relpath(hero,start=path.parent).replace('\\','/')
    lib.filepath=rel
    record=dict(master=hero.name,sha256=stamp,relative=rel,meshes=len(shared),objects=len(parts),
                polygons=linked,totalPolygons=total,images=remapped)
    scene['Linked vehicle']=json.dumps(record,sort_keys=True)
    bpy.context.view_layer.update()
    print('Shared',path.name,record,flush=True)
    return record


def start_sweep(master):
    """Append just the scene, so its static data can link back to the master."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    old=bpy.context.scene
    with bpy.data.libraries.load(str(master),link=False) as (src,dst):
        if len(src.scenes)!=1:raise ValueError('Expected one master scene')
        dst.scenes=src.scenes
    bpy.context.window.scene=dst.scenes[0]
    bpy.data.scenes.remove(old)
    bpy.context.view_layer.update()


def save_staged(path):
    """Atomically publish a checked Blender save on the same volume.

    A previous target may be hard-linked into a read-only engineering
    snapshot. Never truncate the old inode and never leave .blend1 files.
    """
    path=Path(path)
    if path.suffix!='.blend' or path.is_symlink():raise ValueError(path)
    stage=path.with_name('.'+path.stem+'.partial.blend')
    if stage.exists() or stage.is_symlink():
        raise FileExistsError('Unfinished save requires review: '+str(stage))
    bpy.context.preferences.filepaths.save_version=0
    try:
        result=bpy.ops.wm.save_as_mainfile(filepath=str(stage),compress=True,
                                           relative_remap=False,copy=True)
        if 'FINISHED' not in result or stage.stat().st_size<1024:
            raise ValueError('Incomplete Blender file')
        with stage.open('rb') as fp:
            if not fp.read(7).startswith((b'BLENDER',b'\x28\xb5\x2f\xfd',b'\x1f\x8b')):
                raise ValueError('Invalid Blender file')
        with bpy.data.libraries.load(str(stage),link=False) as (src,_):
            if not src.scenes or not src.objects:raise ValueError('Empty scene')
        os.replace(stage,path)
    finally:
        if stage.exists() and not stage.is_symlink():stage.unlink()
