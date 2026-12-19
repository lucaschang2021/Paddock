"""Check that the editable Cycles scenes survive relocation without source textures."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct

import bpy
from mathutils import Vector
from lights import panels, detail_panels, blender
from framing import pose
from closeups import closeup
from grid import GRID
from comparison import KEYS


def check_paint(path,images):
    # Resolve the two packed paint maps against each particular GLB.
    # A complete set of six different filenames could still reference
    # the same metallic response if the wrong scene was copied.
    assert path.parent.name in KEYS
    model = path.parents[3]/'Finishes'/(path.parent.name+'.glb')
    raw = model.read_bytes()
    size = struct.unpack_from('<I',raw,12)[0]
    doc = json.loads(raw[20:20+size])
    packed = {im.name:im.packed_file.data for im in images}
    for ref in doc['images'][:2]:
        view = doc['bufferViews'][ref['bufferView']]
        start = 28 + size + view['byteOffset']
        assert packed[ref['name']+'.png']==raw[start:start+view['byteLength']]


def check_rig(scene,detail=False):
    # Assert that the area sources used for the realtime transport really
    # exist in this packed Cycles file, including their axes and radiance.
    lamps=[o for o in scene.objects if o.type=='LIGHT' and o.data.type=='AREA']
    names={o.name for o in lamps}
    rig=1 if 'Back edge' in names else 2 if 'Halo reflection' in names else 0
    sources=(*panels(),*detail_panels()) if detail else panels()
    for panel in sources:
        if not panel.power[rig]:
            continue
        position=Vector(blender(panel.source))
        lamp=next((o for o in lamps if o.name.split('.')[0]==panel.name and
                   (o.location-position).length<.00001),None)
        assert lamp is not None, panel.name
        source=lamp.data
        assert source.shape=='RECTANGLE' and abs(source.energy-panel.power[rig])<.001
        assert abs(source.size-panel.size[0])<.00001 and abs(source.size_y-panel.size[1])<.00001
        assert all(abs(a-b)<.00001 for a,b in zip(source.color,panel.colour))
        normal=(position-Vector(blender(panel.aim))).normalized()
        along=normal.cross(Vector(blender(panel.axis))).cross(normal).normalized()
        basis=lamp.matrix_world.to_3x3()
        assert (normal-basis.col[2]).length<.00001 and (along-basis.col[0]).length<.00001
    return ('studio','wet','overhead')[rig]


def inspect(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    assert scene.render.engine == 'CYCLES'
    assert scene.camera and scene.camera.type == 'CAMERA'
    assert scene.camera.name.endswith(path.stem.rpartition('-')[-1])
    comparison = path.stem=='W17-paint'
    assert scene.get('Atelier • microfinish')==1
    assert scene.render.use_compositing and scene.compositing_node_group
    assert any(n.bl_idname=='CompositorNodeGlare' for n in scene.compositing_node_group.nodes)
    harness=bpy.data.materials['Harness']
    assert harness.users and any(n.label=='Woven webbing' for n in harness.node_tree.nodes)
    if comparison or path.parent.name in ('Details','Optics') or path.stem.endswith('-feature'):
        width=2048 if comparison else {'Optics':3840,'Details':2368}.get(path.parent.name,2160)
        assert (scene.render.resolution_x,scene.render.resolution_y)==(width,width*5//8)
        assert scene.cycles.samples>={3840:128,2048:72}.get(width,80) and not scene.render.use_border
        if path.parent.name=='Optics' and path.stem.endswith('-front'):
            assert abs(scene.objects['Red warning light'].data.spread-.67)<.0001
            assert abs(scene.objects['Haze backlight'].data.spread-.96)<.0001
            assert 'Forward strip' in scene.objects and 'Slick shoulder' in scene.objects
        if path.parent.name=='Optics' and path.stem.endswith('-cockpit'):
            assert 'Harness reveal' in scene.objects and 'Silver return' in scene.objects
    if scene.get('Atelier • microfinish'):
        mat=next(m for m in bpy.data.materials if m.name.startswith('Livery.') and m.users)
        paint=mat.node_tree.nodes.get('Principled BSDF')
        assert paint.inputs['Normal'].links[0].from_node!=paint.inputs['Coat Normal'].links[0].from_node
        assert any(n.type=='TEX_VORONOI' for n in mat.node_tree.nodes)
        tyre=next(m for m in bpy.data.materials if m.name.startswith('Slick.') and m.users)
        assert any(n.type=='TEX_VORONOI' for n in tyre.node_tree.nodes)
    if path.stem.endswith('-feature'):
        name=path.stem.removesuffix('-feature')
        team=next(c.id for c in GRID if c.code.replace(' ','-')==name)
        lens=dict(view=11,aspect=1.6,**closeup(team))
        origin,rotation,distance=pose(lens)
        camera=scene.camera
        assert camera.data.dof.use_dof and abs(camera.data.dof.focus_distance-distance)<.0001
        assert (camera.location-origin).length<.00001
        assert all((a-b).length<.00001 for a,b in zip(camera.matrix_world.to_3x3(),rotation))
        assert abs(camera.data.lens-camera.data.sensor_width*distance/lens['span'])<.0001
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
    rig = check_rig(scene,path.parent.name=='Optics')
    images = [img for img in bpy.data.images if img.source=='FILE' and img.users]
    # The slick sidewalls always use the fixed circuit atlas. Season paint
    # needs the second pigment and roughness/metallic pair in addition.
    expected={'circuit.png','circuit-rm.png','studio_small_03_1k.hdr'}
    if 'Livery.season' in bpy.data.materials:
        expected.update({'season.png','season-rm.png'})
    assert {img.name for img in images}==expected, [(img.name,img.source,img.users) for img in images]
    packed = {}
    for img in images:
        assert img.packed_file and img.packed_file.size>5000, img.name
        assert img.filepath.startswith('//'), img.filepath
        # Force Blender to decode the embedded bytes after opening the file.
        assert img.size[0]>=1024 and img.size[1]>=512, img.name
        packed[img.name] = list(img.size)
    assert any(img.colorspace_settings.name=='Non-Color' for img in images)
    if comparison:
        check_paint(path,images)
    print(path.name, len(groups), 'groups,', triangles, 'triangles,', len(packed), 'packed images', flush=True)
    return dict(file=path.name,sha256=sha256(path.read_bytes()).hexdigest(),
                groups=len(groups),meshes=len(parts),triangles=triangles,lights=lamps,
                microfinish=bool(scene.get('Atelier • microfinish')),
                rig=rig,embeddedImages=packed,camera=scene.camera.name,cyclesSamples=scene.cycles.samples)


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
    manifest=studio.parent/'Checks/Geometry.json'
    geometry={r['model'].replace(' ','-'):r['sourceTriangles']
              for r in json.loads(manifest.read_text(encoding='utf-8'))} if manifest.exists() else {}
    for file,row in zip(files,rows):
        row['file']=file.relative_to(studio).as_posix()
        if geometry:
            assert row['triangles']==geometry[file.stem.rpartition('-')[0]],file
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
