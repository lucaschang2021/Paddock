"""Inspect the assembled MCL40 bridge at matched Bahrain and Suzuka lenses.

The background and cameras are held constant. Show both supports in a
second, neutral material study to expose the far-side connection.
"""
from pathlib import Path
import json
import os
import subprocess
import sys
import bpy
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forebody_bridge_pass as fit
from forebody_bridge_pass import ed, surface_deck
from forebody_fairing_camera import record, lens, inspection, VIEWS, stripe, wire, material
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_bridge_chart.py'
PROOF = work/'profile'
REF = work.parent/'shared'/'reference'
CHECK = work/'checks'

CROPS = {'Ridge': (1044, 181, 1196, 257), 'RidgeJP': (2456, 1300, 3192, 1668)}


def barrier(sc):
    """A real background in the reflection field, with a shallow seam.

    The wall is part of the temporary lighting rig. No masks or pixels
    from either race photograph are composited into the two renderings.
    """
    import math
    mat = bpy.data.materials.new('Suzuka / fabric barrier')
    mat.use_nodes = True
    node = mat.node_tree.nodes.get('Principled BSDF')
    node.inputs['Base Color'].default_value = (.088, .0018, .010, 1.)
    node.inputs['Roughness'].default_value = .48
    node.inputs['Specular IOR Level'].default_value = .14
    # Two tension lines. A few millimetres of slack under load are
    # enough to break up a broad specular stripe in the rolled camera.
    step = .0125
    cols, rows = 461, 93
    grid = []
    for i in range(cols):
        x = -5.45+i*step
        for j in range(rows):
            z = -.04+j*step
            h = z-.003*math.sin(7.*x)
            sag = .0022*math.sin(6.2*x+z)*math.cos(32.*z+1.1*x)
            sag += .0007*math.sin(48.*z-3.8*x+.17*math.sin(24.*x))
            sag += .0005*math.sin(12.*x+50.*h)
            for v in (.22, .47):
                sag -= .0045*math.exp(-((h-v)/.009)**2)
            grid.append((x, -1.95+sag, z))
    cells = [(n, n+1, n+1+rows, n+rows) for n in range(rows*(cols-1)) if n%rows != rows-1]
    mesh = bpy.data.meshes.new('Suzuka / barrier')
    mesh.from_pydata(grid, [], cells, shade_flat=False)
    mesh.materials.append(mat)
    mesh.update()
    wall = bpy.data.objects.new(mesh.name, mesh)
    sc.collection.objects.link(wall)
    return wall


def day(sc):
    """Suzuka, low pass at the endplate. One sun with real occlusion.

    The existing oblique view has a broad pit-lane fill. The registration
    frame shows a compact shadow of the cascade on the outboard face.
    Keep the existing geometry and all reflected surroundings. Suppress
    the area panels and cap the disc in the dome before adding direct sun.
    The two versions of the car and both crops share this temporary rig.
    """
    from mathutils import Vector
    from track_weather import sky_only
    if 'Suzuka daylight' in sc:
        return
    sc.world = sc.world.copy()
    sc.world.name = 'Suzuka / open air'
    sky_only(sc, (.53, .945, 1.32), 2.15)
    globe = sc.world.node_tree.nodes['Background'].inputs['Strength']
    assert not globe.is_linked
    globe.default_value *= .42
    lights = {}
    for lamp in sc.objects:
        if lamp.type != 'LIGHT' or lamp.hide_render:
            continue
        assert lamp.data.type == 'AREA'
        local = lights[lamp] = lamp.copy()
        local.data = lamp.data.copy()
        local.data.energy *= .034
    # The MCL40 studio has its own bank of area panels. Record every
    # emitter and require the same transform and strength on both takes.
    assert len(lights) == 16 and all(o.data.energy >= 0. for o in lights.values())
    assert sum(o.data.energy for o in lights.values()) > 250.
    print('Studio fill', len(lights), flush=True)
    ed.replace(sc.collection, lights, 'Suzuka')
    assert set(sc.objects).isdisjoint(lights)
    solar = bpy.data.lights.new('Suzuka / directional key', 'SUN')
    solar.angle = np.deg2rad(.66)
    solar.color = (1., .981, .96)
    solar.energy = 25.8
    sun = bpy.data.objects.new(solar.name, solar)
    # A key from the rear intersects the track-side gallery at 46 m.
    # Light the face from the open end of the pit lane instead.
    sun.location = (-.4, .66, .64)
    sun.rotation_euler = (-Vector(sun.location)).to_track_quat('-Z', 'Y').to_euler()
    sc.collection.objects.link(sun)
    barrier(sc)
    sc['Suzuka daylight'] = True
    bpy.context.view_layer.update()


def track(code, width, high, key, survey):
    from grid import GRID
    from track_projection import side_lens
    sc = bpy.data.scenes[ed.title(code, 2 if key.endswith('JP') else 1)]
    show(sc)
    if key.endswith('JP'):
        day(sc)
        data = survey
        assert data['size'] == [3200, 1800]
        t = np.array(data['lens'], float)
        t[4:] *= data['size'][0]/data['width']
        job = ('japan', t, CROPS[key], data['file'], (0, 0))
    else:
        data = read(CHECK/'WheelTrace.json')['cars'][code]
        anchors = read(CHECK/'WheelCamera.json')['cars'][code]
        car = next(c for c in GRID if c.code == code)
        for end in ('rear', 'front'):
            data[end] = anchors['probes'][end]['fitted']
        job = ('under', side_lens(car, data), CROPS[key], data['file'], (0, data['offset']))
    _, _, rect, name, offset = job
    assert digest(REF/name) == data['sha256']
    lens.camera(sc, job, width)
    if not key.endswith('JP'):
        sc.view_settings.exposure += .24
    sc.cycles.samples = 112 if high else 6
    sc.cycles.seed = 532
    sc.cycles.use_denoising = True
    sc.cycles.use_adaptive_sampling = high
    sc.cycles.max_bounces = 5
    globe = sc.world.node_tree.nodes.get('Background')
    photo = dict(file=name, sha256=data['sha256'],
                 sky=globe.inputs['Strength'].default_value if globe else None,
                 sun=sorted(o.data.angle for o in sc.objects if o.type == 'LIGHT'
                            and o.data.type == 'SUN' and not o.hide_render),
                 rect=[a+b for a,b in zip(rect, offset*2, strict=True)])
    return sc, photo


def detail(code, key, width, high):
    base = bpy.data.scenes[ed.title(code, 1)]
    blank = bpy.data.scenes[ed.title(code, 5)]
    shift = read(ed.register(code))['shift']
    style = next(v for v in ('Wire', 'Zebra', 'Foot') if key.endswith(v))
    # Camera axes in metres. Hide both lateral wing stacks equally on
    # the two versions so neither endplate can occlude the stay.
    outer = key.startswith('Wing')
    if outer:
        VIEWS[style] = ((-2.498, 0., .172), (-.83, .51, .55), 1.604, .5)
    else:
        VIEWS[style] = ((-2.618, .061, .16), (-.63, 1., -.09), .718, .5)
    sc = inspection(base, code, style, 91 if outer else 92, width=width, spp=64 if high else 6)
    for ob in list(sc.objects):
        if ob.type == 'MESH':
            assert not ob.library
            bpy.data.objects.remove(ob, do_unlink=True)
    if style == 'Wire':
        mat = wire()
        for n in mat.node_tree.nodes:
            if n.type == 'WIREFRAME':
                n.inputs[0].default_value = .49
    elif style == 'Zebra':
        mat = stripe()
    else:
        mat = material('Inspection ceramic', (.67, .685, .69), .30)
    sc.view_layers[0].material_override = mat
    show(blank)
    blank.frame_set(1)
    show(blank)
    include = {'Survival cell and nose', 'Nose pylon', 'Pylon shoe return', 'Main plane',
               'First flap', 'Trim flap', 'Central flap housing', 'Front flap bracket'}
    group = [o for o in blank.objects if o.type == 'MESH' and not o.hide_render
             and o.get('Part') in include and o.get('Group') in (0, 1)]
    names = sorted(o['Part'] for o in group)
    assert names.count('Survival cell and nose') == names.count('Main plane') == 1
    assert names.count('Pylon shoe return') == names.count('Nose pylon') == 2
    for ob in group:
        q = ob.copy()
        q.animation_data_clear()
        m = ob.matrix_world.copy()
        q.parent = None
        m.translation.x -= shift
        q.matrix_world = m
        sc.collection.objects.link(q)
    show(sc)
    return sc, names


def expose(code, survey, side, source, shots, device):
    high = source['quality'] == 'print'
    width = 1800 if high else 812
    names = [*CROPS, 'NoseFoot', 'WingFoot', 'NoseZebra', 'WingZebra']
    if side:
        names.extend(['NoseWire', 'WingWire'])
    for key in names:
        if key in CROPS:
            sc, extras = track(code, width, high, key, survey)
        else:
            sc, extras = detail(code, key, width, high)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width'] == 2*settings['height'] == width
        frame = PROOF/f'Bridge-{key}-{side}.png'
        note = frame.with_suffix('.json')
        assert all(p.resolve() == p and not p.is_symlink() for p in (frame, note))
        signature = dict(code=code, source=source, rig=settings, side=side, key=key, content=extras)
        if frame.is_file():
            assert note.is_file() and read(note)['sha256'] == digest(frame)
        if not frame.exists() or read(note)['signature'] != signature:
            print('Inspect', code, key, side, width, settings['samples'], flush=True)
            sc.render.filepath = str(frame)
            bpy.ops.render.render(write_still=True, scene=sc.name)
            assert frame.stat().st_size > 3000, (code, key, 'blank')
            with note.open('w', encoding='utf8') as fp:
                json.dump(dict(signature=signature, sha256=digest(frame)), fp, allow_nan=False)
        view['frames'].append(dict(file=frame.name, sha256=digest(frame), receipt=digest(note)))


def evaluate(code, quality, device):
    path, receipt = ed.path(code), ed.receipt(code)
    doc = surface_deck(root, code)
    released = 'bridge' in doc
    label = code+'-BridgeStudy' if quality == 'print' else 'BridgeTest'
    check = work/'checks'/(label+'.json')
    mark = ed.CHECKS/(code+'-Bridge.json')
    data = read(mark)
    assert released and code == 'MCL40'
    survey = read(CHECK/'Secondary.json')['cars'][code]
    assert survey['sha256'] == data['photo']['angle']['sha256']
    original = fit.prior(path)
    parent = doc['bridge']['parent']
    assert digest(original) == parent and data['sha256'] == digest(root/data['file'])
    sources = dict(code=code, quality=quality, parent=parent,
                   current=doc['sha256'], step=data['sha256'],
                   checks=digest(mark), tool=digest(Path(__file__)), chart=digest(BOARD),
                   gauge=digest(root/'Source/gauges.py'), lens=digest(HERE/'forebody_tip_lens.py'),
                   climate=digest(HERE/'track_weather.py'),
                   entry=digest(HERE/'forebody_bridge_pass.py'), assembly=digest(HERE/'forebody_fairing_camera.py'), register=digest(ed.register(code)),
                   projection=digest(HERE/'track_projection.py'), station=digest(CHECK/'WheelCamera.json'),
                   trace=digest(CHECK/'WheelTrace.json'), oblique=survey['lens'])
    job = doc['bridge']['packet']
    assert job['source'] == sources['step'] and job['checks'] == sources['checks']
    if check.is_file():
        prior = read(check)
        if prior['sources'] == sources:
            assert digest(work/'audit'/prior['file']) == prior['sha256']
            print('Current', label, flush=True)
            return
    shots = {}
    link = root/('.'+code+'-Bridge.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        # The link shares the snapshot bytes and gives the relative
        # libraries the same parent folder for this one comparison.
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                assert fit.inspect(code, doc, job) == doc['bridge']['groups']
            else:
                fit.scene_check(code, doc)
            expose(code, survey, side, sources, shots, device)
    finally:
        if link.is_file() and not link.is_symlink() and link.samefile(original):
            link.unlink()
    assert digest(path) == doc['sha256'] and digest(original) == parent
    payload = dict(sources=sources, shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(BOARD), str(root), str(work)],
                   input=json.dumps(payload, allow_nan=False).encode('utf8'),
                   check=True, cwd=HERE.parents[1])
    assert read(check)['sources'] == sources


if __name__ == '__main__':
    mode, engine, *codes = ed.args[2:]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU', 'OPTIX')
    assert codes and (mode == 'print' or len(codes) == 1)
    for name in codes:
        evaluate(name, mode, engine)
