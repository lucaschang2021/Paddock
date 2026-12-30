"""Linked camera bench for the 2026 Surface cars, with viewport-only photo guides.

All source meshes remain linked. The ten optional transverse linings each
have one new editable strip. The original cars are unchanged. The secondary ID colours are local material
overrides by complete face ranges. No scene renders an image of the reference.
"""
import base64
from contextlib import contextmanager
from hashlib import sha256
from types import SimpleNamespace
import json
import os
from pathlib import Path
import subprocess
import sys

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from forebody_surface import args, root, work, link, proxy, show, set_screen, read, digest
from forebody_front_field import coordinates, indices, normal_stamp
from forebody_identity_exposure import select
from forebody_photo_marks import MARKS
import forebody_williams_light as copper
import forebody_sf_register as stencil
import forebody_port_mesh as ports

LINERS = {}
from assemble import replace
from edition_library import room, CARS

TOOL = HERE/'forebody_match_photos.py'
OPTIONS = {'FW48': 'Outrigger', 'VCARB-03': 'Casings'}
BOOK = root/'Matched.blend'
NOTE = root/'Checks/Matched.json'
TEMP = root/'.Matched.pending.blend'
LICENSE = 'Local fit reference. Exclude guide images and this book from application bundles.'


def guides(codes):
    LINERS.clear()
    LINERS.update(ports.load(codes))
    cmd = [os.environ['ATELIER_FIT_PY'], '-B', str(TOOL), str(work), *codes]
    return json.loads(subprocess.check_output(cmd))


def require_book(code, option):
    key = code+'-'+(OPTIONS[code]+'Studio' if option else 'Surface')
    data = read(root/'Checks'/(key+'.json'))
    file = root/data['file']
    assert file.parent == root and digest(file) == data['sha256']
    if option:
        binding = data['sources']
        assert binding['mesh'] == read(root/'Checks'/(code+'-Surface.json'))['sha256']
    return data


def assign(group, geometry, ids, ink):
    # Face numbers are verified on the evaluated object below; use an integer
    # selection field so no mesh has to be copied into the inspection file.
    index = group.nodes.new('GeometryNodeInputIndex')
    index.location = (-1120, -220)
    start = np.r_[ids[0], ids[1:][np.diff(ids) != 1]]
    stop = np.r_[ids[:-1][np.diff(ids) != 1], ids[-1]]
    assert len(start) <= 36
    previous = None
    for i,(a,b) in enumerate(zip(start,stop)):
        values = []
        for j,(op,limit) in enumerate([('GREATER_THAN',a-1),('LESS_THAN',b+1)]):
            node = group.nodes.new('FunctionNodeCompare')
            node.data_type = 'INT'
            node.operation = op
            node.location = (-856, -150-424*i-202*j)
            # 5.2 exposes only sockets of the current comparison type.
            pair = {p.name:p for p in node.inputs if p.type == 'INT' and p.enabled}
            group.links.new(index.outputs[0],pair['A'])
            pair['B'].default_value = int(limit)
            values.append(node.outputs[0])
        node = group.nodes.new('FunctionNodeBooleanMath')
        node.operation = 'AND'
        node.location = (-589,-228-424*i)
        for j,signal in enumerate(values):
            group.links.new(signal,node.inputs[j])
        signal = node.outputs[0]
        if previous:
            union = group.nodes.new('FunctionNodeBooleanMath')
            union.operation = 'OR'
            union.location = (-355,-246-416*i)
            group.links.new(previous,union.inputs[0])
            group.links.new(signal,union.inputs[1])
            signal = union.outputs[0]
        previous = signal
    coat = group.nodes.new('GeometryNodeSetMaterial')
    coat.location = (0,0)
    group.links.new(previous,coat.inputs['Selection'])
    group.links.new(geometry,coat.inputs['Geometry'])
    coat.inputs['Material'].default_value = ink
    return coat.outputs['Geometry']


def add_identity(scene, code, shade):
    ob, _, subset, stamp = select(scene,code)
    assert shade == stamp['shade']
    with evaluation_only(ob):
        reference = shape_stamp(evaluated(ob))
    copy = ob.copy()
    copy['Pre-ID stamp'] = reference
    assert ob.data == copy.data and ob.data.library
    replace(scene.collection,{ob:copy},code+' · Guide')
    graph = bpy.data.node_groups.new(code+' · Camera ID', 'GeometryNodeTree')
    graph.interface.new_socket(name='Geometry',in_out='INPUT',socket_type='NodeSocketGeometry')
    graph.interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
    entry = graph.nodes.new('NodeGroupInput')
    entry.location = (-259,67)
    out = graph.nodes.new('NodeGroupOutput')
    out.location = (230,0)
    ink = bpy.data.materials.new(code+' · Camera wrap')
    ink.use_nodes = True
    bs, = (n for n in ink.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    colour = (.647,.981,.0034,1.) if shade else (.0052,.0057,.0064,1.)
    ink.diffuse_color = colour
    for k,v in [('Base Color',colour),('Roughness',.399),('Metallic',0.),
                ('Coat Weight',.123),('Coat Roughness',.297),('Specular IOR Level',.237)]:
        bs.inputs[k].default_value = v
    result = assign(graph,entry.outputs[0],np.flatnonzero(subset),ink)
    graph.links.new(result,out.inputs[0])
    copy.modifiers.new('Photo ID · Camera band', 'NODES').node_group = graph
    copy.modifiers.move(len(copy.modifiers)-1,0)
    copy['Photo ID'] = ink.name
    return copy


@contextmanager
def evaluation_only(obj):
    # An evaluated copy of all eleven complete cars for every camera
    # would keep dozens of redundant dependency graphs alive. Geometry
    # bound to this housing has no time or scene dependent modifiers.
    previous = bpy.context.scene
    temp = bpy.data.scenes.new('Validate camera material')
    try:
        assert not obj.animation_data and all(m.type == 'NODES' for m in obj.modifiers)
        temp.collection.objects.link(obj)
        show(temp)
        yield
    finally:
        show(previous)
        bpy.data.scenes.remove(temp)


def evaluated(obj):
    bpy.context.view_layer.update()
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data


def shape_stamp(mesh,reset=None):
    from forebody_front_field import corner
    materials = np.empty(len(mesh.polygons),'i')
    mesh.polygons.foreach_get('material_index',materials)
    if reset is not None:
        materials[reset] = 0
    stamp = sha256()
    for array in [coordinates(mesh),indices(mesh),corner(mesh),materials]:
        stamp.update(array.tobytes())
    stamp.update(normal_stamp(mesh).encode())
    return stamp.hexdigest()


def surface_keys(m,selection):
    xyz = coordinates(m)[indices(m).reshape(-1,3)[selection]].reshape(-1,9)
    return np.ascontiguousarray(xyz).view('V36').ravel()


def check_identity(scene, code):
    obj, old, subset, stamp = select(scene,code)
    with evaluation_only(obj):
        return verify_triangles(scene,code,obj,old,subset,stamp)


def verify_triangles(scene,code,obj,old,subset,stamp):
    orig, new = obj.data, evaluated(obj)
    assert orig.library and not old[subset].any()
    ink, = (i for i,m in enumerate(new.materials) if m and m.name == obj['Photo ID'])
    active = np.empty(len(new.polygons),'i')
    new.polygons.foreach_get('material_index',active)
    # Some parent scenes remove obsolete sections. Match the visible
    # triangles, not their indices after the deletion.
    expected = np.sort(surface_keys(orig,subset))
    actual = np.sort(surface_keys(new,active == ink))
    assert np.array_equal(expected,actual), (code,len(expected),len(actual))
    assert shape_stamp(new,active == ink) == obj['Pre-ID stamp'], (code,'evaluated shape')
    assert stamp['shade'] == scene['Camera ID']
    return dict(stamp, shape=obj['Pre-ID stamp'])


def make_image(record,name):
    w,h = record['size']
    raw = base64.b64decode(record.pop('bytes'),validate=True)
    assert sha256(raw).hexdigest() == record['png']
    for existing in bpy.data.images:
        if not existing.library and existing.get('Crop pixels')==record['png']:
            assert existing['Reference']==record['photo']
            return existing
    img = bpy.data.images.new(name,width=w,height=h,alpha=False)
    img['Crop pixels']=record['png']
    img.source = 'FILE'
    img.filepath_raw = '//CameraGuides/'+name+'.png'
    img.pack(data=raw,data_len=len(raw))
    img['Reference'] = record['photo']
    img['Use'] = LICENSE
    # Read size first so Blender decodes the newly packed pixels.
    actual = list(img.size)
    assert actual == [w,h] and img.has_data and img.colorspace_settings.name == 'sRGB', (
        name,actual,img.has_data,img.colorspace_settings.name)
    return img


def aim(sc, code, key, record):
    guide = make_image(record, code+'-'+key)
    rig = record['rig']
    u,v,r,b = record['origin']
    x,y,x1,y1 = record['rect']
    w,h = record['size']
    gain = (r-u)/w
    assert 0 < gain < 20
    eye = bpy.data.cameras.new(code+' / '+record['title'])
    eye.type = rig['type']
    eye.sensor_fit = 'HORIZONTAL'
    eye.sensor_width = rig['sensor']
    if eye.type == 'ORTHO':
        eye.ortho_scale = rig['span']/gain
    else:
        eye.lens = rig['lens']*gain
        assert abs(eye.lens/rig['lens']-gain) < .0001
    dx,dy = rig['shift']
    eye.shift_x = ((x+x1-u-r)*.5+dx*(r-u))/w
    eye.shift_y = ((v+b-y-y1)*.5+dy*(r-u))/w
    camera = bpy.data.objects.new(eye.name,eye)
    sc.collection.objects.link(camera)
    matrix = Matrix(np.array(rig['camera']).reshape(4,4))
    camera.matrix_world = matrix
    distance = matrix.translation.length
    eye.clip_start, eye.clip_end = max(.05,distance-7), distance+80
    eye.dof.use_dof = False
    eye.passepartout_alpha = 1
    eye.show_passepartout = True
    eye.show_background_images = True
    bg = eye.background_images.new()
    bg.source = 'IMAGE'
    bg.image = guide
    bg.show_background_image = True
    bg.display_depth = 'FRONT'
    bg.alpha = .36
    bg.frame_method = 'FIT'
    bg.scale = 1
    bg.offset = (0,0)
    sc.camera = camera
    sc.timeline_markers.clear()
    ren = sc.render
    ren.engine = 'CYCLES'
    factor = max(1,round(1536/max(w,h)))
    ren.resolution_x, ren.resolution_y, ren.resolution_percentage = w*factor,h*factor,100
    ren.pixel_aspect_x = ren.pixel_aspect_y = 1
    ren.filepath = bpy.path.relpath(str(work/'profile/Camera.png'),start=str(root))
    ren.image_settings.file_format = 'PNG'
    ren.use_compositing = ren.use_sequencer = ren.use_border = False
    ren.use_motion_blur = ren.film_transparent = False
    sc.cycles.samples = rig['samples']
    sc.cycles.seed = rig['seed']
    sc.cycles.use_denoising = sc.cycles.use_adaptive_sampling = True
    sc.cycles.max_bounces = rig.get('bounce',6)
    sc.view_settings.view_transform = rig['view']
    sc.view_settings.look = rig['look']
    sc.view_settings.exposure = rig['exposure']
    sc['说明'] = '相机视图叠加实拍。选择相机，在背景图像中调节不透明度。F12 只渲染模型。'
    sc['照片'] = record['photo']
    sc['框选范围'] = record['rect']
    sc['Photo pixels'] = record['png']
    sc['Camera ID'] = -1 if record['shade'] is None else record['shade']

def owner(code, key, book):
    if key in 'HIJL':
        name, = (n for n in book['entries'] if ' / 02 ' in n)
        return name, book['entries'][name]['objects']
    slot = book['scenes']['1' if key in 'ABCKMN' else '2']
    return slot['name'], slot['objects']


def title(code,key,r):
    return f"{CARS.index(code)+1:02}{key}    {code}    /    {r['title']}"


def reproject(sc, record):
    # Independent reprojection of six chassis points in the uncropped
    # subject lens, expressed in pixels of the input photograph.
    u,v,r,b = record['origin']
    x,y,x1,y1 = record['rect']
    rig = record['rig']
    m = np.array(rig['camera']).reshape(4,4)
    drift = []
    camera = sc.camera
    assert not camera.parent and not camera.constraints and not camera.animation_data
    assert camera.rotation_mode == 'XYZ' and not camera.data.animation_data
    # Read the serialized local transform of this unparented camera directly.
    # The base transform is also checked after switching to its active scene.
    transform = Matrix.LocRotScale(camera.location, camera.rotation_euler, camera.scale)
    obj = SimpleNamespace(data=camera.data, matrix_world=transform)
    points = ((-2.85,0,.2),(-1.69,.79,.34),(-.82,0,.61),(-.195,.22,.88),
              (.29,-.105,1.072),(1.67,.81,.35))
    for point in points:
        q = (np.array(point)-m[:3,3]) @ m[:3,:3]
        assert q[2] < 0
        scale = (1./rig['span'] if rig['type'] == 'ORTHO'
                 else -rig['lens']/(rig['sensor']*q[2]))
        expected = [(u+r)*.5,(v+b)*.5]+(q[:2]*scale-rig['shift'])*[r-u,u-r]
        a = world_to_camera_view(sc,obj,Vector(point))
        actual = [x+(x1-x)*a.x,y1-(y1-y)*a.y]
        drift.append(float(np.linalg.norm(expected-actual)))
    assert max(drift)<.04,(sc.name,drift)
    return max(drift)


def need_id(code,record):
    tone = record['shade']
    return tone is not None and tone != MARKS[code][0][2]


def setup(codes,entries,grade=True):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    dummy = bpy.context.scene
    for code in codes:
        room()
        data = entries[code]
        for batch in ['ABCKMN','DEFGOP','HIJL']:
            if batch[0] not in data:
                continue
            book = require_book(code,batch == 'HIJL')
            origin,nobj = owner(code,batch[0],book)
            base = link(root/book['file'],origin)
            assert len(base.objects) == nobj, (origin,len(base.objects),nobj)
            swap = None
            for key in batch:
                if key not in data:
                    continue
                info = data[key]
                sc = proxy(base,code)
                sc.name = title(code,key,info)
                sc['Model'] = book['file']
                sc['Entry'] = origin
                sc['Signature'] = book['sha256']
                aim(sc,code,key,info)
                if need_id(code,info):
                    if swap is None:
                        prior = select(sc,code)[0]
                        swap = {prior:add_identity(sc,code,info['shade'])}
                    else:
                        replace(sc.collection,swap,code+' · Guide')
                if grade and key in 'KL':
                    assert code == copper.CODE
                    copper.fit(sc)
                if grade and key in 'OP':
                    assert code == stencil.CODE
                    stencil.fit(sc)
                if key == 'N':
                    ports.build(sc,code,LINERS[code],sys.modules[__name__])
                    sc['说明'] = '内壁试件仅在此机位装车。M 为原件。调整前后保持灯光、相机与外圈装配。'
                layer = sc.view_layers[0]
                for ob in layer.objects:
                    if ob.select_get(view_layer=layer):
                        ob.select_set(False,view_layer=layer)
                layer.objects.active = sc.camera
                sc.camera.select_set(True,view_layer=layer)
                print('Mounted camera', sc.name, flush=True)
            bpy.data.scenes.remove(base)
    sc = bpy.data.scenes[title(codes[0],'A',entries[codes[0]]['A'])]
    bpy.data.scenes.remove(dummy)
    set_screen(sc)
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type != 'VIEW_3D':
                continue
            space = area.spaces.active
            space.use_local_camera = False
            space.region_3d.view_perspective = 'CAMERA'
            space.region_3d.view_camera_zoom = 10.
            space.overlay.show_overlays = True
            for item in ['show_floor','show_axis_x','show_axis_y','show_axis_z','show_cursor',
                         'show_extras','show_relationship_lines','show_object_origins','show_text']:
                if hasattr(space.overlay,item):
                    setattr(space.overlay,item,False)


def check(codes, entries):
    assert len([s for s in bpy.data.scenes if not s.library]) == sum(len(e) for e in entries.values())
    local=[m for m in bpy.data.meshes if not m.library]
    assert len(local)==len(LINERS) and {m[ports.STAMP] for m in local}==set(LINERS)
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    report = {}
    for code in codes:
        room()
        books = {k:require_book(code,k) for k in ([False,True] if code in OPTIONS else [False])}
        for key, info in entries[code].items():
            book = books[key in 'HIJL']
            origin,nobj = owner(code,key,book)
            label = title(code,key,info)
            scene = bpy.data.scenes[label]
            assert scene['Model'] == book['file'] and scene['Signature'] == book['sha256']
            assert scene['Entry'] == origin and not scene.library and not scene.timeline_markers
            assert len(scene.objects)==nobj+1+int(key=='N') and all(not ob.is_missing for ob in scene.objects)
            assert all((ob.data.library or (key=='N' and ob.get(ports.STAMP)==code)) and
                       not ob.data.is_missing for ob in scene.objects if ob.type=='MESH')
            assert scene.camera and not scene.camera.library and not scene.camera.data.library
            assert scene.view_layers[0].objects.active == scene.camera
            eye = scene.camera.data
            layer, = eye.background_images
            assert eye.show_background_images and layer.display_depth == 'FRONT' and layer.show_background_image
            assert abs(layer.alpha-.36)<.00001 and layer.frame_method == 'FIT' and layer.scale == 1.
            assert tuple(layer.offset) == (0.,0.) and layer.rotation == 0.
            pic = layer.image
            assert pic.packed_file and pic['Reference'] == info['photo']
            assert sha256(pic.packed_file.data).hexdigest() == info['png'] == scene['Photo pixels']
            assert list(pic.size) == info['size'] and scene.render.resolution_x*pic.size[1] == scene.render.resolution_y*pic.size[0]
            assert not scene.render.use_compositing and not scene.render.use_border and not scene.render.use_sequencer
            assert scene.render.engine == 'CYCLES'
            expected = need_id(code,info)
            assert sum('Photo ID' in o for o in scene.objects)==int(expected), label
            item = dict(name=label, file=book['file'], entry=origin, reference=info['photo'], sha=info['sha'],
                        image=info['png'], window=info['rect'], camera=info['rig']['type'],
                        reprojection=round(reproject(scene,info),5), meshes=sum(ob.type=='MESH' for ob in scene.objects))
            if expected:
                item['case'] = check_identity(scene,code)
            if key in 'OP':
                item['letters'] = stencil.inspect(scene)
            else:
                assert stencil.TAG not in scene
            if key in 'KL':
                item['collar'] = copper.inspect(scene)
            else:
                assert copper.TAG not in scene
            if key=='N':
                item['port']=ports.verify(scene,code,LINERS[code],sys.modules[__name__])
            report[code+'-'+key] = item
    print('Camera checks',len(report),'max px',max(v['reprojection'] for v in report.values()),
          'ID assignments',sum('case' in v for v in report.values()),'local liners',len(local),flush=True)
    show(bpy.data.scenes[report[codes[0]+'-A']['name']])
    return report


def stamps(codes):
    assets = {}
    for code in codes:
        for option in ([False,True] if code in OPTIONS else [False]):
            book = require_book(code,option)
            assets[book['file']] = book['sha256']
    return dict(fleet=assets, ports=digest(root/'Checks/Ports.json'),
                drawing=digest(root/'Ports.step'), authors={name:digest(HERE/name) for name in [
        Path(__file__).name, TOOL.name, 'forebody_williams_light.py',
        'forebody_port_mesh.py','forebody_ports.py',
        'forebody_sf_register.py', 'forebody_material_pair.py',
        'forebody_copper.py', 'forebody_identity_exposure.py', 'forebody_photo_marks.py']})


def save_checked(records,codes):
    # Save only new camera guides, ID bindings, inserts and references to the originals.
    assert not TEMP.exists() and not TEMP.is_symlink()
    for attempt in range(3):
        bpy.context.preferences.filepaths.save_version = 0
        for lib in bpy.data.libraries:
            if lib.parent:
                continue
            target = Path(bpy.path.abspath(lib.filepath)).resolve()
            assert target.is_file() and root.parent in target.parents
            lib.filepath = bpy.path.relpath(str(target),start=str(root))
        assert 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(TEMP),compress=True,
                                                          relative_remap=False,copy=True)
        assert 100_000 < TEMP.stat().st_size < 56*1024**2
        # Opening a full grid can promote dependencies to direct links.
        # On the next pass TEMP would be both the current project and the
        # library to inspect. Release it before testing the on-disk index.
        bpy.ops.wm.read_factory_settings(use_empty=True)
        assert not bpy.data.filepath
        with bpy.data.libraries.load(str(TEMP),link=False) as (names,_):
            assert len(names.meshes)==len(LINERS) and len(names.scenes) == len(records)
        bpy.ops.wm.open_mainfile(filepath=str(TEMP),load_ui=False,use_scripts=False)
        absolute = [lib.name for lib in bpy.data.libraries
                    if not lib.parent and not lib.filepath.startswith('//')]
        print('Library pass',attempt+1,'new direct links',len(absolute),absolute[:4],flush=True)
        if not absolute:
            break
    else:
        raise RuntimeError('Absolute library path survived')
    print('Reopened',TEMP.name,TEMP.stat().st_size,flush=True)


def run(mode,codes):
    assert __debug__ and mode in ('measure','test','publish','verify')
    assert set(codes).issubset(CARS) and len(set(codes)) == len(codes)
    assert mode in ('measure','test') or tuple(codes) == tuple(CARS)
    assert not TEMP.exists() and not TEMP.is_symlink()
    expected = stamps(codes)
    entries = guides(codes)
    if mode == 'verify':
        meta = read(NOTE)
        assert meta['sources'] == expected and meta['sha256'] == digest(BOOK)
        bpy.ops.wm.open_mainfile(filepath=str(BOOK),load_ui=False,use_scripts=False)
        assert meta['entries'] == check(codes,entries)
        return
    setup(codes,entries)
    report = check(codes,entries)
    if mode == 'measure':
        return
    pending = NOTE.with_suffix('.pending')
    assert not pending.exists() and not pending.is_symlink()
    if mode == 'publish':
        assert not BOOK.exists() and not NOTE.exists()
        assert not BOOK.is_symlink() and not NOTE.is_symlink()
    try:
        set_screen(bpy.context.scene)
        for screen in bpy.context.window_manager.windows:
            for area in screen.screen.areas:
                if area.type=='VIEW_3D':
                    area.spaces.active.overlay.show_overlays=True
        save_checked(report,codes)
        assert report == check(codes,entries)
        assert expected == stamps(codes)
        if mode == 'publish':
            info = dict(file=BOOK.name,sha256=digest(TEMP),entries=report,sources=expected)
            with pending.open('x',encoding='utf8') as handle:
                json.dump(info,handle,ensure_ascii=False,indent=1,allow_nan=False)
            assert read(pending) == info
            TEMP.rename(BOOK)
            try:
                pending.rename(NOTE)
            except BaseException:
                BOOK.rename(TEMP)
                raise
            assert digest(BOOK) == info['sha256']
    finally:
        for p in (pending,TEMP):
            if p.is_file() and not p.is_symlink():
                p.unlink()


if __name__ == '__main__':
    run(args[2], args[3:] or CARS)
