"""A small linked Blender index for the 11 Surface models.

Each team has a side elevation without the front suspension, the full clay
model with the original inspection cameras, and a circuit paint scene.
All meshes, material libraries and images are linked, never appended.
"""
from pathlib import Path
import json
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from forebody_surface import args, root, work, link, proxy, show, set_screen, read, digest
from edition_library import room, CARS

BOOK = root/'Lineup.blend'
REGISTER = root/'Checks'/'Lineup.json'
TEMP = root/'.Lineup.pending.blend'
WING = 'Outboard shoulder'
TITLES = {'A': '鼻锥与 Halo', 'B': '整车白模', 'C': '赛道涂装'}
CROP = (2688, 1056)
SPAN = 3.528


def label(code, kind):
    return f'{1+CARS.index(code):02}{kind}    {code}    /    {TITLES[kind]}'


def member(code):
    info = read(root/'Checks'/(code+'-Surface.json'))
    assert info['code'] == code and info['file'] == code+'-Surface.blend'
    assert len(info['wall']['groups']) == 5
    assert info['wall']['packet']['source'] == digest(root/(code+'-Wall.step'))
    return info


def fingerprint(cars):
    models = {}
    for code in cars:
        q = member(code)
        actual = digest(root/q['file'])
        assert actual == q['sha256']
        models[q['file']] = actual
    return dict(files=models, script=digest(HERE))


def layers(layer):
    yield layer
    for child in layer.children:
        yield from layers(child)


def upright(ob):
    if ob.get('Part') != 'Upright':
        return False
    assert not ob.parent and abs(ob.matrix_basis[0][3]) < 1.e-6
    x = ob.data.vertices[0].co.x
    assert abs(x) < .3 or x > 3.
    return abs(x) < .3


def relief(layer):
    return any(s in layer.name for s in ('07 • Front left', '08 • Front right',
        '05 • Suspension', '•  Pushrod ', '01 • Tub and nose'))


def wing(layer):
    return '02 • Front wing' in layer.name or '•  Rolled returns' in layer.name


def uncouple(sc, code):
    # The two uprights are part of the linked tub, not the wheel groups.
    # Link the remaining objects a second way without copying their data.
    # Layer exclusion leaves the full clay scene and all four uprights intact.
    tub, = [q for q in layers(sc.view_layers[0].layer_collection) if '01 • Tub and nose' in q.name]
    assert not tub.children and not tub.exclude
    objects = list(tub.collection.objects)
    assert sum(map(upright, objects)) == 2
    body = bpy.data.collections.new(code+'  /  拆轮前舱')
    for ob in objects:
        if not upright(ob):
            body.objects.link(ob)
    sc.collection.children.link(body)


def profile(sc, code):
    # The scene is local. Collection visibility belongs only to this view
    # layer. Suspension and wheels in the other two scenes stay untouched.
    for marker in list(sc.timeline_markers):
        sc.timeline_markers.remove(marker)
    sc.frame_start, sc.frame_end = 1, 25
    sc.frame_current = 1
    uncouple(sc, code)
    picked = [q for q in layers(sc.view_layers[0].layer_collection) if relief(q)]
    assert len(picked) >= 4 and all(not q.exclude for q in picked)
    for q in picked:
        q.exclude = True
    nose, = [x for x in sc.objects if x.get('Part') == 'Survival cell and nose']
    # This component is fixed. Read its mesh directly, without building
    # full dependency graphs for all teams while assembling the index.
    assert not nose.parent and not nose.modifiers
    points = np.empty((len(nose.data.vertices), 3), dtype='f')
    nose.data.vertices.foreach_get('co', points.ravel())
    mat = np.asarray(nose.matrix_basis)
    low = float((points @ mat[0, :3] + mat[0, 3]).min())
    # Clay is measured from the front axle. Surface paint uses the common
    # chassis datum. Only compare bounds after registering the two origins.
    receipt = work/'checks'/(code+'-Register.json')
    assert digest(receipt) == member(code)['sources']['register']
    registration = read(receipt)
    assert registration['code'] == code
    shift = registration['shift']
    base = read(root/'Checks'/(code+'-Complete.json'))['wheelbase']
    assert abs(shift-(base-1745)*.001) < 1.e-7
    assert -3.06 < low-shift < -2.52, (code, low, shift)
    sc['Clay to track X (m)'] = -shift
    sc['Nose X (m)'] = low
    optic = bpy.data.cameras.new('Elevation / '+code)
    optic.type = 'ORTHO'
    optic.ortho_scale = SPAN
    optic.clip_start, optic.clip_end = .01, 80.
    optic.dof.use_dof = False
    camera = bpy.data.objects.new(optic.name, optic)
    camera.location = (low+SPAN*.5-.12, 7.5, .552)
    camera.rotation_euler = Vector((0., -1., 0.)).to_track_quat('-Z', 'Y').to_euler()
    sc.collection.objects.link(camera)
    sc.camera = camera
    sc.render.resolution_x, sc.render.resolution_y = CROP
    sc.render.resolution_percentage = 100
    sc.render.pixel_aspect_x = sc.render.pixel_aspect_y = 1.
    sc.render.use_border = sc.render.use_crop_to_border = False
    sc['说明'] = '正侧等比例检查。前轮、前立柱和悬架仅在此场景隐藏。同时关闭 02 • Front wing 和 Rolled returns 可看鼻锥底面。B 场景为完整装配。'


def mount(cars):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    dummy = bpy.context.scene
    for code in cars:
        data = member(code)
        for slot, roles in [('5', 'BA'), ('1', 'C')]:
            room()
            owner = data['scenes'][slot]['name']
            parent = link(root/data['file'], owner)
            assert parent[WING] == data['wall']['packet']['source']
            for kind in roles:
                sc = proxy(parent, code)
                sc.name = label(code, kind)
                sc['Model'] = data['file']
                sc['Entry'] = owner
                sc['Surface SHA'] = data['sha256']
                sc.render.filepath = bpy.path.relpath(str(work/'profile'/'Inspect.png'), start=str(root))
                if kind == 'A':
                    profile(sc, code)
                elif kind == 'B':
                    sc['说明'] = '整车白模。第 1 至 25 帧为翼片行程，第 29 至 32 帧分别查看前翼、Halo、鼻尖和正侧面。'
                    sc.frame_current = 32
                    cam, = [m.camera for m in sc.timeline_markers if m.frame == 32 and m.camera]
                    sc.camera = cam
                else:
                    sc['说明'] = '实拍机位的赛道涂装。使用 Cycles 渲染查看分层漆膜，编辑单车请打开同目录的 Surface 工程。'
                print('Linked', code, kind, len(sc.objects), sc.frame_current, flush=True)
            bpy.data.scenes.remove(parent)
    show(bpy.data.scenes[label(cars[0], 'A')])
    bpy.data.scenes.remove(dummy)
    set_screen(bpy.context.scene)


def review(cars, travel=False):
    assert len([s for s in bpy.data.scenes if not s.library]) == 3*len(cars)
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    assert not any(not m.library for m in bpy.data.meshes)
    assert not any(not m.library for m in bpy.data.materials)
    assert not any(im.is_missing or not im.library for im in bpy.data.images if im.source == 'FILE')
    pages = {}
    for c in cars:
        rec = member(c)
        for kind in TITLES:
            entry = rec['scenes']['1' if kind == 'C' else '5']
            sc = bpy.data.scenes[label(c, kind)]
            assert not sc.library and sc['Entry'] == entry['name'] and sc['Surface SHA'] == rec['sha256']
            assert sc[WING] == rec['wall']['packet']['source']
            assert sc.camera and not sc.camera.is_missing
            assert len(sc.objects) == entry['objects']+int(kind == 'A')
            assert not any(ob.is_missing or (ob.data and ob.data.is_missing) for ob in sc.objects)
            assert all(ob.library and ob.data.library for ob in sc.objects if ob.type == 'MESH')
            result = dict(file=sc['Model'], scene=sc['Entry'], objects=len(sc.objects))
            if kind != 'C':
                vl = sc.view_layers[0]
                hidden = [q for q in layers(vl.layer_collection) if q.exclude and relief(q)]
                assert (len(hidden) >= 4) == (kind == 'A')
                assert sum(map(upright, vl.objects)) == (0 if kind == 'A' else 2)
                assert sum(x.get('Part') == 'Upright' for x in vl.objects) == (2 if kind == 'A' else 4)
                assert sum(wing(q) for q in layers(vl.layer_collection)) == 2
                assert sum(ob.get('Part') == 'Outboard tunnel' for ob in vl.objects) == 2
                assert sum(ob.get('Part') == 'Slick' for ob in vl.objects) == (2 if kind == 'A' else 4)
                assert sum(ob.get('Part') == 'Front endplate' for ob in vl.objects) == 2
                assert sum(ob.get('Part') == 'Survival cell and nose' for ob in vl.objects) == 1
                assert sum(ob.get('Part') == 'Halo' for ob in vl.objects) >= 1
                if kind == 'A':
                    assert sc.frame_current == 1 and sc.frame_end == 25 and not sc.timeline_markers
                    assert abs(sc.camera.data.ortho_scale-SPAN) < 1.e-6
                    assert sc.camera.data.type == 'ORTHO'
                    result.update(excluded=len(hidden), noseX=sc['Nose X (m)'])
                else:
                    assert sc.frame_current == 32 and sc.frame_end == 32
                    assert not hidden and len(sc.timeline_markers) >= 7
                    if travel:
                        show(sc)
                        for i in (1, 13, 25, 29, 30, 31, 32):
                            sc.frame_set(i)
                            assert sc.camera and not sc.camera.is_missing
            else:
                assert all(n.scene == sc for n in sc.compositing_node_group.nodes if n.type == 'R_LAYERS')
                assert sum(ob.get(WING) == '1-paint' for ob in sc.objects) == 1
            pages[sc.name] = result
        print('Verified links', c, flush=True)
    show(bpy.data.scenes[label(cars[0], 'A')])
    return pages


def snapshot():
    """Keep the installed index readable until its replacement reopens."""
    assert BOOK.exists()==REGISTER.exists()
    if not BOOK.exists():
        return None
    info=read(REGISTER)
    assert info['file']==BOOK.name and len(info['entries'])==3*len(CARS)
    assert digest(BOOK)==info['sha256']
    storage=work.parent/'shared'/'v1_baseline'
    assert storage.is_dir() and storage.resolve()==storage and not storage.is_symlink()
    pair=[]
    latest=member('VF-26')
    if 'fixture' in member('A526'):
        assert 'fixture' in member('VCARB-03')
        label='BeforeFixtures'
    else:
        label='BeforeKeyline' if 'keyline' in latest else 'BeforeApron' if 'apron' in latest else 'BeforeBoard'
    for path in (BOOK,REGISTER):
        backup=storage/('Lineup-'+label+path.suffix)
        assert backup.resolve()==backup and not backup.is_symlink()
        if not backup.exists():
            os.link(path,backup)
        assert path.samefile(backup)
        pair.append((path,backup,digest(backup)))
    return pair


def install(receipt,original):
    if original:
        assert all(p.samefile(b) and digest(b)==h for p,b,h in original)
        os.replace(TEMP,BOOK)
        try:
            os.replace(receipt,REGISTER)
        except BaseException:
            os.link(original[0][1],TEMP)
            os.replace(TEMP,BOOK)
            raise
        assert all(digest(b)==h for _,b,h in original)
    else:
        assert not BOOK.exists() and not REGISTER.exists()
        TEMP.rename(BOOK)
        try:
            receipt.rename(REGISTER)
        except BaseException:
            BOOK.rename(TEMP)
            raise


def run(mode, selection):
    assert __debug__ and mode in ('test', 'publish', 'verify')
    cars = tuple(selection) or CARS
    assert mode == 'test' or cars == CARS
    expected = fingerprint(cars)
    if mode == 'verify':
        note = read(REGISTER)
        assert digest(BOOK) == note['sha256'] and expected == note['sources']
        bpy.ops.wm.open_mainfile(filepath=str(BOOK), load_ui=False, use_scripts=False)
        assert review(cars, True) == note['entries']
        return
    receipt = REGISTER.with_suffix('.pending')
    assert not any(p.is_symlink() or p.resolve()!=p for p in (BOOK, REGISTER, TEMP, receipt))
    assert not TEMP.exists() and not receipt.exists()
    if mode=='publish' and REGISTER.exists() and read(REGISTER)['sources']==expected:
        return run('verify',selection)
    original=snapshot() if mode=='publish' else None
    try:
        mount(cars)
        before = review(cars)
        bpy.context.preferences.filepaths.save_version = 0
        for _ in range(3):
            for lib in bpy.data.libraries:
                if lib.parent:
                    continue
                target = Path(bpy.path.abspath(lib.filepath)).resolve()
                assert target.is_file() and root.parent in target.parents
                lib.filepath = bpy.path.relpath(str(target), start=str(root))
            result = bpy.ops.wm.save_as_mainfile(filepath=str(TEMP), compress=True,
                                                relative_remap=False, copy=True)
            assert 'FINISHED' in result and 1024 < TEMP.stat().st_size < 8*1024**2
            with bpy.data.libraries.load(str(TEMP), link=False) as (header, _):
                assert set(header.scenes) == set(before) and not header.meshes
            bpy.ops.wm.open_mainfile(filepath=str(TEMP), load_ui=False, use_scripts=False)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        else:
            raise AssertionError('An absolute path survived reopening')
        assert review(cars, True) == before
        assert expected == fingerprint(cars)
        print('Rechecked', len(before), 'scenes', TEMP.stat().st_size, 'bytes', flush=True)
        if mode == 'publish':
            info = dict(file=BOOK.name, sha256=digest(TEMP), entries=before, sources=expected)
            with receipt.open('x', encoding='utf8') as fp:
                json.dump(info, fp, indent=1, ensure_ascii=False, allow_nan=False)
            assert read(receipt) == info
            install(receipt,original)
            assert digest(BOOK)==info['sha256'] and read(REGISTER)==info
    finally:
        if TEMP.is_file() and not TEMP.is_symlink():
            TEMP.unlink()
        if receipt.is_file() and not receipt.is_symlink():
            receipt.unlink()


if __name__ == '__main__':
    run(args[2], args[3:])
