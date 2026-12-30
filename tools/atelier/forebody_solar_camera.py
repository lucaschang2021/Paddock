"""Re-light both A526 nose assemblies using the shadow fit, in memory only."""
import json
import os
from pathlib import Path
import subprocess
import sys

import bpy
from mathutils import Vector
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from forebody_stud_camera import (ed, fit, lens, studio, record, read, root, work, CHECK, REF,
                                  PROOF, show, digest, surface_deck)

BOARD = HERE/'forebody_solar_chart.py'
CAR = 'A526'
CROPS = {'High': (2072, 206, 2408, 374), 'Wide': (1360, 80, 2480, 640)}


def front_finish(sc):
    """The test wheels lack the fluorescent annulus of the presentation car."""
    count = 0
    for side in ('left', 'right'):
        wheel, = [o for o in sc.objects if o.name.startswith('Front ' + side + ' • Livery.circuit')]
        assert wheel.parent.name.startswith('Spindle') and not wheel.hide_render
        assert .45 < wheel.dimensions.x < .5 and wheel.dimensions.y < .06
        rim = wheel.copy()
        sc.collection.objects.link(rim)
        assert not rim.library and rim.parent == wheel.parent and rim.data == wheel.data
        mat = bpy.data.materials.new('A526 / test day wheel finish')
        mat.use_nodes = True
        layer = mat.node_tree.nodes['Principled BSDF']
        layer.inputs['Base Color'].default_value = (.009, .011, .014, 1.)
        layer.inputs['Roughness'].default_value = .327
        layer.inputs['Metallic'].default_value = .37
        layer.inputs['Coat Weight'].default_value = .16
        layer.inputs['Coat Roughness'].default_value = .27
        rim.material_slots[0].material = mat
        wheel.hide_render = True
        assert len(rim.material_slots) == 1 and rim.active_material == mat and not rim.hide_render
        count += 1
    assert count == 2


def asphalt(sc):
    """Local panning test pad. No writes to the linked circuits or the car."""
    road, = [o for o in sc.objects if o.name.startswith('Course • riding surface')]
    zinc, = [o for o in sc.objects if o.name.startswith('Outside white boundary')]
    rig = road.parent
    assert rig == zinc.parent and rig.name.startswith('Panning • stationary road')
    assert 'Asphalt' in road.active_material.name
    def pigment(source, name, scale):
        mat = source.active_material.copy()
        mat.name = 'Bahrain / ' + name
        tree = mat.node_tree
        if source == road:
            # UV maps follow the panning support. World-space procedural
            # gravel would remain fixed to the camera despite the shutter.
            links = [a for a in tree.links if a.from_node.type == 'NEW_GEOMETRY'
                     and a.from_socket.name == 'Position']
            assert links
            uv = tree.nodes.new('ShaderNodeTexCoord')
            for a in links:
                tree.links.new(uv.outputs['Object'], a.to_socket)
        base = tree.nodes['Principled BSDF'].inputs['Base Color']
        old = base.links[0].from_socket
        mult = tree.nodes.new('ShaderNodeVectorMath')
        mult.operation = 'MULTIPLY'
        mult.inputs[1].default_value = scale
        tree.links.new(old, mult.inputs[0])
        cap = tree.nodes.new('ShaderNodeVectorMath')
        cap.operation = 'MINIMUM'
        cap.inputs[1].default_value = (.93, .93, .93)
        tree.links.new(mult.outputs[0], cap.inputs[0])
        tree.links.new(cap.outputs[0], base)
        return mat

    others = [o for o in sc.objects if o.parent == rig and o.type == 'MESH'
              and o.name.startswith(('Painted rumble','Red shoulder','Border.','Outside white boundary'))]
    assert len(others) == 6 and zinc in others
    surface = road.copy()
    sc.collection.objects.link(surface)
    surface.material_slots[0].material = pigment(road, 'stone', (3.40, 3.31, 3.28))
    floor = [float((road.matrix_world @ v.co).z) for v in road.data.vertices]
    assert max(floor)-min(floor) < 1.e-6 and abs(floor[0]) < .004
    for o in others + [road]:
        o.hide_render = True
    assert not surface.hide_render and surface.parent == rig

    # Back-projection at the wide crop. Across the left edge, the lower
    # boundary measures -3.025 / -3.033 m at x=10/160. On the far right,
    # the thin line measures -0.937 and -0.940 m at x=910/1110.
    ground = floor[0] + .00035
    inv = rig.matrix_world.inverted()
    for name, start, end, colour in (
        ('verge', -14., -3.421, (.073, .075, .026)),
        ('concrete', -3.421, -3.285, (.81, .8, .79)),
        ('white band', -3.285, -3.029, (1.95, 1.95, 1.95)),
        ('white line', -.94, -.888, (1.23, 1.23, 1.23)),
    ):
        corners = [inv @ Vector((x, y, ground)) for x,y in
                   [(-26.,start), (26.,start), (26.,end), (-26.,end)]]
        slab = bpy.data.meshes.new(name)
        slab.from_pydata(corners, [], [(0,1,2,3)])
        slab.update()
        slab.materials.append(pigment(zinc, name, colour))
        obj = bpy.data.objects.new('Bahrain / ' + name, slab)
        sc.collection.objects.link(obj)
        obj.parent = rig
        obj.visible_shadow = False
    bpy.context.view_layer.update()


def frame(key, setup, high, solar, sky):
    width = (1800 if key == 'High' else 2240) if high else 812
    pose, = [s for s in read(HERE/'support_views.json') if s['id'] == 'alpine']
    assert pose['file'] == setup['origin'] and pose['frame'] == [830, 553]
    sc = bpy.data.scenes[ed.title(CAR, 2)]
    show(sc)
    sc.timeline_markers.clear()
    if 'Sakhir sun' not in sc:
        # Use the existing split sky and disc, preserving the full
        # environment. Replace the Japanese sun axis with the measured one.
        studio.day(sc)
        bpy.context.view_layer.update()
        asphalt(sc)
        front_finish(sc)
        sun, = [o for o in sc.objects if o.type == 'LIGHT' and o.data.type == 'SUN']
        sun.name = 'Bahrain / fitted track sun'
        sun.data.energy = solar
        sun.data.angle = np.deg2rad(.54)
        sun.location = setup['blenderXYZ']
        sun.rotation_euler = (-Vector(sun.location)).to_track_quat('-Z', 'Y').to_euler()
        sc.world.name = 'Bahrain / open sky'
        sc.world.node_tree.nodes['Background'].inputs['Strength'].default_value *= sky
        for obj in sc.objects:
            if obj.type == 'LIGHT' and obj.data.type == 'AREA' and not obj.hide_render:
                assert not obj.library and not obj.data.library
                obj.data.energy *= 3.45
        sc['Sakhir sun'] = setup['blenderXYZ']
    t = np.array(pose['lens'], float)
    t[4:] *= 2700/830
    lens.camera(sc, ('sakhir', t, CROPS[key], pose['file'], (0,0)), width)
    sc.cycles.samples = 112 if high else 10
    sc.cycles.seed = 532
    sc.cycles.use_denoising = True
    sc.cycles.use_adaptive_sampling = high
    sc.cycles.max_bounces = 5
    return sc


def shutter(sc):
    # This view already has rolling tyres, independently fixed brake pieces
    # and a moving road in the camera frame. Do not spin the whole upright.
    render = sc.render
    assert sc.frame_current == 2 and sc.get('Corner rig') == 'upright/1'
    assert render.motion_blur_position == 'CENTER'
    road, = [o for o in sc.objects if o.name.startswith('Panning • stationary road')]
    speed, duration = sc['Tracking speed m/s'], sc['Exposure seconds']
    fps = render.fps / render.fps_base
    assert 10 < speed < 95 and 0.0003 < duration < .016
    assert abs(fps * duration - render.motion_blur_shutter) < 1.e-6
    start = np.array(sc.camera.matrix_world)
    ground = []
    try:
        for n in (1, 2, 3):
            sc.frame_set(n)
            bpy.context.view_layer.update()
            assert np.max(abs(start - np.array(sc.camera.matrix_world))) < 1.e-6
            ground.append(road.matrix_world.translation.x)
    finally:
        sc.frame_set(2)
    assert np.max(abs(np.diff(ground)*fps - speed)) < .001
    render.use_motion_blur = True
    return dict(speed=speed, time=duration, pan=speed*duration, ground=ground)


def run(mode, engine, solar, sky):
    path = ed.path(CAR)
    deck = surface_deck(root, CAR)
    assert 'studs' in deck
    check = CHECK/'A526-Solar.json'
    sun = read(check)
    prior = fit.prior(path)
    exposure = CHECK/'A526-StudsStudy.json'
    oldchart = read(exposure)
    before = digest(prior)
    assert before == deck['studs']['parent'] == oldchart['sources']['parent']
    assert digest(path) == deck['sha256'] == oldchart['sources']['current']
    assert sun['mesh'] == read(CHECK/'InstalledHeads.json')['mesh']
    assert sun['source'] == digest(HERE/'forebody_solar_fit.py')
    assert digest(REF/sun['origin']) == sun['photograph'] and sun['optics'] == digest(HERE/'support_views.json')
    sources = dict(parent=before, current=deck['sha256'], print=digest(exposure), direction=digest(check),
                   light=solar, sky=sky, weather=digest(HERE/'track_weather.py'), camera=digest(Path(__file__)),
                   study=digest(HERE/'forebody_stud_camera.py'), writer=digest(BOARD) if BOARD.exists() else None)
    high = mode == 'print'
    link = root/'.A526-Sun.link.blend'
    assert link.resolve() == link and not link.exists() and not link.is_symlink()
    shots = {}
    try:
        if high:
            os.link(prior, link)
        for side in ((0, 1) if high else (1,)):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            for key, rect in CROPS.items():
                sc = frame(key, sun, high, solar, sky)
                rig = record(sc, engine)
                rig['shutter'] = shutter(sc)
                rig['raceTrack'] = 'Bahrain estimate, black front wheel annuli'
                rig['sky'] = sc.world.node_tree.nodes['Background'].inputs['Strength'].default_value
                if key == 'High':
                    match = oldchart['shots']['High']['rig']
                    for prop in ('camera','shift','seed','exposure','type','lens','sensor','view','look'):
                        assert rig[prop] == match[prop], (prop, rig[prop], match[prop])
                if key not in shots:
                    shots[key] = dict(rig=rig, frames=[], setup=dict(file=sun['origin'],
                                     sha256=sun['photograph'], rect=list(rect)))
                assert shots[key]['rig'] == rig
                base = PROOF/f'Sun-{key}-{side}.png'
                note = base.with_suffix('.json')
                assert not base.is_symlink() and not note.is_symlink() and base.resolve() == base
                args = dict(source=sources, light=rig, side=side, shot=key)
                if base.is_file():
                    assert note.is_file() and read(note)['hash'] == digest(base)
                if not base.exists() or read(note)['args'] != args:
                    sc.render.filepath = str(base)
                    print('A526 sunlight', mode, side, key, solar, sky, flush=True)
                    bpy.ops.render.render(write_still=True, scene=sc.name)
                    note.write_text(json.dumps(dict(hash=digest(base), args=args),
                                               allow_nan=False, indent=1), encoding='utf8')
                shots[key]['frames'].append(dict(file=base.name, sha256=digest(base), receipt=digest(note)))
    finally:
        if link.exists() and not link.is_symlink() and link.samefile(prior):
            link.unlink()
    assert digest(path) == deck['sha256'] and digest(prior) == before
    if high:
        subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(BOARD), str(root), str(work)],
                       input=json.dumps(dict(sources=sources, shots=shots), allow_nan=False).encode(),
                       cwd=HERE.parents[1], check=True)


if __name__ == '__main__':
    mode, engine, sun, environment = ed.args[2:]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU','OPTIX')
    assert 2 <= float(sun) <= 80 and .01 < float(environment) < 6
    run(mode, engine, float(sun), float(environment))
