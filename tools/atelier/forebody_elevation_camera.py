"""Shoot the complete car through the same independently measured wheel lens.

Each registered frame includes a real photo and both *full* track assemblies.
Only the car changes; no recentering from the silhouette of either version.
"""
import sys
import os
import json
from pathlib import Path
import subprocess

import bpy
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from forebody_surface import root, work, digest, read, show, index
import forebody_surface as ed
from forebody_fairing_camera import record, lens
from grid import GRID
from track_projection import side_lens

ART = HERE/'forebody_elevation_chart.py'
REF = work.parent/'shared'/'reference'
PROOF = work/'profile'
CHECK = work/'checks'


def registered(code):
    info = read(CHECK/'WheelTrace.json')['cars'][code]
    cal = read(CHECK/'WheelCamera.json')
    assert cal['trace'] == digest(CHECK/'WheelTrace.json')
    wheel = cal['cars'][code]
    for end in ('front', 'rear'):
        info[end] = wheel['probes'][end]['fitted']
    vehicle, = [car for car in GRID if car.code.replace(' ', '-') == code]
    optics = side_lens(vehicle, info)
    assert info['frame'] in ([1200, 250], [1200, 300])
    assert info['sha256'] == digest(REF/info['file'])
    photo = {k: info[k] for k in ('file', 'sha256', 'frame', 'offset', 'front', 'rear')}
    return photo, ('under', optics, (0, 0, *info['frame']), photo['file'], (0, photo['offset']))


def shutter(sc):
    """Check the assembled, linked animation at the two shutter edges and centre.

    Road and wheels travel by the same distance. Only rotating members turn.
    The chassis, camera and the centres of the front and rear spindles stay
    in the tracking frame. Test the *deformed* tyres against the Z=0 plane.
    """
    from track_shutter import coords, world
    import math
    render = sc.render
    assert sc.frame_current == 2 and sc.get('Corner rig') == 'upright/1'
    assert render.motion_blur_position == 'CENTER'
    render.use_motion_blur = True
    render.use_compositing = True
    speed = sc['Tracking speed m/s']
    duration = sc['Exposure seconds']
    fps = render.fps/render.fps_base
    assert abs(fps*duration-render.motion_blur_shutter) < 1e-6
    assert 50 <= speed <= 62 and .004 < duration < .007
    nodes = sc.compositing_node_group.nodes
    assert {n.scene for n in nodes if n.type == 'R_LAYERS'} == {sc}
    labels = [n.label for n in nodes if n.label in ('Long lens', 'Forward scatter', 'Path radiance')]
    assert len(labels) == 3
    tyres = [x for x in sc.objects if x.get('Bearing') == 'tread']
    spindles = [x for x in sc.objects if x.name.startswith('Spindle •')]
    ground, = [x for x in sc.objects if x.name.startswith('Panning • stationary road')]
    assert len(tyres) == len(spindles) == 4
    base = [np.array(o.matrix_world.translation) for o in spindles]
    camera = np.array(sc.camera.matrix_world)
    angle = [o.rotation_euler.y for o in spindles]
    limits = np.zeros(4)
    try:
        for ratio in [-.5, -.25, 0., .25, .5]:
            t = ratio*duration
            tick = 2+fps*t
            sc.frame_set(math.floor(tick), subframe=tick-math.floor(tick))
            graph = bpy.context.evaluated_depsgraph_get()
            assert np.max(np.abs(camera-np.array(sc.camera.matrix_world))) < 1.e-6
            for tyre in tyres:
                obj = tyre.evaluated_get(graph)
                patch = world(coords(obj.data), obj.matrix_world)[:, 2].min()
                limits[0] = max(limits[0], abs(patch))
            limits[1] = max(limits[1], abs(ground.matrix_world.translation.x-speed*t))
            for i, shaft in enumerate(spindles):
                limits[2] = max(limits[2], np.linalg.norm(base[i]-np.array(shaft.matrix_world.translation)))
                turn = (shaft.rotation_euler.y-angle[i])*shaft['Radius m']
                limits[3] = max(limits[3], abs(turn+speed*t))
    finally:
        sc.frame_set(2)
        bpy.context.view_layer.update()
    assert limits.max() < .000005 and limits[0] < .000001, limits
    return dict(speedMPS=speed, seconds=duration, exposureMM=speed*duration*1000, tyres=len(tyres),
                peakMM=dict(zip(('contact', 'road', 'centre', 'turn'), (limits*1000).round(6).tolist())),
                optics=sorted(labels), steps=5)


def aim(sc, job, high, device):
    show(sc)
    lens.camera(sc, job, 3600 if high else 1200)
    sc.cycles.use_animated_seed = False
    sc.cycles.seed = 385
    sc.cycles.samples = 128 if high else 8
    sc.cycles.use_denoising = True
    sc.cycles.use_adaptive_sampling = high
    sc.cycles.max_bounces = 5
    rig = record(sc, device)
    rig['shutter'] = shutter(sc)
    rig['world'] = sc.world.name
    rig['worldNodes'] = sorted(x.bl_idname for x in sc.world.node_tree.nodes)
    rig['worldGain'] = sorted(float(x.inputs['Strength'].default_value)
                              for x in sc.world.node_tree.nodes if x.type == 'BACKGROUND')
    rig['sunAngle'] = sorted(o.data.angle for o in sc.objects if o.type == 'LIGHT'
                             and o.data.type == 'SUN' and not o.hide_render)
    rig['bounce'] = sc.cycles.max_bounces
    rig['gamma'] = sc.view_settings.gamma
    rig['sampling'] = [sc.cycles.use_adaptive_sampling, sc.cycles.adaptive_threshold]
    return rig


def capture(sc, rig, side, sources):
    frame = PROOF/f'Elevation-{side}.png'
    note = frame.with_suffix('.json')
    assert all(p.resolve() == p and not p.is_symlink() for p in (frame, note))
    signature = dict(source=sources, rig=rig, side=side)
    if frame.exists():
        assert note.is_file() and read(note)['sha256'] == digest(frame)
    if not frame.exists() or read(note)['signature'] != signature:
        print('Side view', sources['code'], side, rig['width'], rig['samples'], flush=True)
        sc.render.filepath = str(frame)
        bpy.ops.render.render(write_still=True, scene=sc.name)
        assert frame.stat().st_size > 10000, (sources['code'], 'blank')
        with note.open('w', encoding='utf8') as fp:
            json.dump(dict(signature=signature, sha256=digest(frame)), fp, allow_nan=False)
    return dict(file=frame.name, sha256=digest(frame), receipt=digest(note))


def evaluate(code, quality, device):
    from forebody_datum_pass import surface_deck
    base = index.lens_file(root, code)
    now = surface_deck(root, code)
    assert 'fairing' in now and ('datum' in now) == (code == 'A526')
    first = base.get('scenes', base.get('cars'))['1']['name']
    last = now['scenes']['1']['name']
    photo, job = registered(code)
    sources = dict(code=code, quality=quality, parent=base['sha256'], before=base['file'],
                   current=now['sha256'], installed=now['file'], calibration=digest(CHECK/'WheelCamera.json'),
                   trace=digest(CHECK/'WheelTrace.json'), tool=digest(Path(__file__)), chart=digest(ART),
                   lens=digest(HERE/'forebody_tip_lens.py'), capture=digest(HERE/'forebody_fairing_camera.py'),
                   projection=digest(HERE/'track_projection.py'), roll=digest(HERE/'track_shutter.py'), photo=photo)
    high = quality == 'print'
    label = code+'-Elevation' if high else 'ElevationTest'
    check = CHECK/(label+'.json')
    if check.is_file():
        prior = read(check)
        if prior['sources'] == sources:
            assert digest(work/'audit'/prior['file']) == prior['sha256']
            print('Current', label, flush=True)
            return
    frames = []
    fixed = None
    for side, (deck, name) in enumerate([(base, first), (now, last)]):
        path = root/deck['file']
        assert digest(path) == deck['sha256']
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        sc = bpy.data.scenes[name]
        rig = aim(sc, job, high, device)
        if fixed is None:
            fixed = rig
        assert fixed == rig, {k: (fixed[k], rig[k]) for k in fixed if fixed[k] != rig[k]}
        frames.append(capture(sc, rig, side, sources))
        assert digest(path) == deck['sha256']
    payload = dict(sources=sources, rig=fixed, frames=frames)
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(ART), str(root), str(work)],
                   input=json.dumps(payload, allow_nan=False).encode('utf8'),
                   check=True, cwd=HERE.parents[1])
    assert read(check)['sources'] == sources


if __name__ == '__main__':
    mode, engine, *codes = ed.args[2:]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU', 'OPTIX')
    assert codes and (mode == 'print' or len(codes) == 1)
    for name in codes:
        evaluate(name, mode, engine)
