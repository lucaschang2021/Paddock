"""Check that the editable Cycles scenes survive relocation without source textures."""
from argparse import ArgumentParser
import json
from pathlib import Path

import bpy


def inspect(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    assert scene.render.engine == 'CYCLES'
    assert scene.camera and scene.camera.type == 'CAMERA'
    assert scene.camera.name.endswith(path.stem.rpartition('-')[-1])
    assert scene.world and scene.world.node_tree
    bodies = [c for c in scene.collection.children if c.name.endswith(' • Vehicle')]
    assert len(bodies)==1 and bodies[0].name == path.stem.rpartition('-')[0]+' • Vehicle'
    groups = list(bodies[0].children)
    assert len(groups)==12 and all(group.objects for group in groups)
    parts = [obj for obj in bodies[0].all_objects if obj.type=='MESH']
    triangles = sum(len(obj.data.polygons) for obj in parts)
    assert triangles>200000
    assert all(obj.active_material and obj.active_material.node_tree for obj in parts)
    assert any(obj.data.uv_layers for obj in parts)
    lamps = sum(o.type=='LIGHT' for o in scene.objects)
    assert lamps>=7
    images = [img for img in bpy.data.images if img.source=='FILE' and img.users]
    assert len(images)==3, [(img.name,img.source,img.users) for img in bpy.data.images]
    packed = {}
    for img in images:
        assert img.packed_file and img.packed_file.size>5000, img.name
        assert img.filepath.startswith('//'), img.filepath
        # Force Blender to decode the embedded bytes after opening the file.
        assert img.size[0]>=1024 and img.size[1]>=512, img.name
        packed[img.name] = list(img.size)
    assert any(img.colorspace_settings.name=='Non-Color' for img in images)
    print(path.name, len(groups), 'groups,', triangles, 'triangles,', len(packed), 'packed images', flush=True)
    return dict(file=path.name,groups=len(groups),meshes=len(parts),triangles=triangles,lights=lamps,
                embeddedImages=packed,camera=scene.camera.name,cyclesSamples=scene.cycles.samples)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--test-render',type=Path,help='Render a small frame from the last packed file')
    parser.add_argument('--pattern',default='*.blend')
    options=parser.parse_args()
    studio=options.folder.resolve()/'Studio'
    files=sorted(studio.rglob(options.pattern))
    assert files, studio
    rows=[inspect(file) for file in files]
    if options.test_render:
        scene=bpy.context.scene
        scene.render.resolution_percentage=24
        scene.cycles.samples=8
        scene.cycles.device='CPU'
        scene.render.threads=5
        scene.render.filepath=str(options.test_render.resolve())
        bpy.ops.render.render(write_still=True)
    if options.pattern=='*.blend':
        checks=studio.parent/'Checks'
        checks.mkdir(exist_ok=True)
        (checks/'Blender.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
