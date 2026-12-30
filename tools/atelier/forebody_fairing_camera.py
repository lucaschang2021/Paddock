"""Same-eye photograph, clay, reflection lines and triangles at the Halo joint.

Test mode never writes a Blender file. Publication opens the actual two
saved files through their original relative library directory. Staged
frames live only until the inspection sheet passes its round trip.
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
import forebody_fairing_pass as fit
from forebody_fairing_pass import ed, surface_deck
import forebody_tip_lens as lens
from forebody_pair_views import lamp_state, inspection, VIEWS, stripe, wire, set_device
from forebody_surface import digest, read, work, root, show
from gauges import material

BOARD = HERE/'forebody_fairing_chart.py'
PROOF = work/'profile'


def record(sc, device):
    if device == 'OPTIX':
        set_device(sc, device)
    else:
        sc.cycles.device = 'CPU'
    sc.cycles.use_animated_seed = False
    sc.render.use_persistent_data = False
    sc.render.use_motion_blur = False
    sc.render.image_settings.color_mode = 'RGB'
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_depth = '8'
    assert sc.render.engine == 'CYCLES'
    bpy.context.view_layer.update()
    if sc.camera.data.type in ('ORTHO', 'PERSP'):
        # The track scene includes non-area lights. Capture their complete
        # transforms separately instead of assuming a rectangle for each.
        cfg = dict(camera=np.asarray(sc.camera.matrix_world).ravel().round(7).tolist(),
                   shift=[sc.camera.data.shift_x, sc.camera.data.shift_y],
                   span=sc.camera.data.ortho_scale, samples=sc.cycles.samples, world=sc.world.name,
                   type=sc.camera.data.type, lens=sc.camera.data.lens, sensor=sc.camera.data.sensor_width,
                   lights=sorted([[o.data.type, list(o.data.color), o.data.energy,
                                   np.asarray(o.matrix_world).ravel().round(7).tolist()]
                                  for o in sc.objects if o.type == 'LIGHT' and not o.hide_render]),
                   seed=sc.cycles.seed, width=sc.render.resolution_x, height=sc.render.resolution_y,
                   exposure=sc.view_settings.exposure, view=sc.view_settings.view_transform,
                   look=sc.view_settings.look, denoise=sc.cycles.use_denoising)
        if all(o.data.type == 'AREA' for o in sc.objects if o.type == 'LIGHT'):
            cfg['bank'] = lamp_state(sc)['lights']
        return cfg
    raise AssertionError(sc.camera.data.type)


def track(code, width, high, view):
    sc = bpy.data.scenes[ed.title(code, 2)]
    show(sc)
    if view == 'Track':
        job = lens.underside_view(code)
    else:
        # Keep the calibrated oblique projection. Widen the sensor window
        # to 2:1 without distorting the image or discarding its top edge.
        key, t, box, name, origin = next(j for j in lens.layout(code) if j[0] == 'halo')
        a, b, c, d = box
        left = (a+c)//2-(d-b)
        job = (key, t, (left, b, left+2*(d-b), d), name, origin)
    key, _, box, name, offset = job
    lens.camera(sc, job, width)
    sc.cycles.samples = 96 if high else 8
    sc.cycles.seed = 315
    sc.cycles.use_denoising = True
    sc.cycles.use_adaptive_sampling = high
    sc.cycles.max_bounces = 5
    omitted = lens.apparatus(sc, code, key)
    for layer in omitted:
        layer.exclude = True
    photo = dict(file=name, sha256=digest(lens.ASSET/name),
                 rect=[a+b for a,b in zip(box, offset*2, strict=True)],
                 excluded=[l.name for l in omitted])
    return sc, photo


def detail(code, data, style, width, high):
    base = bpy.data.scenes[ed.title(code, 1)]
    blank = bpy.data.scenes[ed.title(code, 5)]
    shift = read(ed.register(code))['shift']
    # Lock the target to the original intersection, in global millimetres.
    _, x, y, _ = data['profile']['before'][24]
    target = (x*.001, 0., y*.001)
    VIEWS[style] = (target, (-.48, 1., .45), .197, .5)
    sc = inspection(base, code, style, 88, width=width, spp=64 if high else 6)
    for ob in list(sc.objects):
        if ob.type == 'MESH':
            assert not ob.library
            bpy.data.objects.remove(ob, do_unlink=True)
    if style == 'Wire':
        mat = wire()
        for n in mat.node_tree.nodes:
            if n.type == 'WIREFRAME':
                n.inputs[0].default_value = .68
    elif style == 'Zebra':
        mat = stripe()
    else:
        mat = material('Inspection ceramic', (.67, .685, .69), .30)
    sc.view_layers[0].material_override = mat
    show(blank)
    blank.frame_set(1)
    show(blank)
    group = [o for o in blank.objects if o.type == 'MESH' and not o.hide_render and o.get('Group') == 6]
    names = sorted(o['Part'] for o in group)
    assert all(names.count(k) == 1 for k in ('Halo', 'Halo fairing', 'Halo post', 'Halo underside housing'))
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


def expose(code, data, side, source, shots, device):
    high = source['quality'] == 'print'
    width = 1800 if high else 812
    names = ['Track', 'Oblique', 'Foot', 'Zebra']
    if side:
        names.append('Wire')
    for key in names:
        if key in ('Track', 'Oblique'):
            sc, extras = track(code, width, high, key)
        else:
            sc, extras = detail(code, data, key, width, high)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width'] == 2*settings['height'] == width
        frame = PROOF/f'Fairing-{key}-{side}.png'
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
    released = 'fairing' in doc
    label = code+'-Fairing' if quality == 'print' else 'FairingTest'
    check = work/'checks'/(label+'.json')
    mark = ed.CHECKS/(code+'-Fairing.json')
    data = read(mark)
    if not released:
        assert quality == 'test'
        fit.retain(path)
        fit.retain(receipt)
    original = fit.prior(path)
    parent = doc['fairing']['parent'] if released else doc['sha256']
    assert digest(original) == parent and data['sha256'] == digest(root/data['file'])
    sources = dict(code=code, quality=quality, parent=parent,
                   current=doc['sha256'] if released else None, step=data['sha256'],
                   checks=digest(mark), tool=digest(Path(__file__)), chart=digest(BOARD),
                   gauge=digest(root/'Source/gauges.py'), lens=digest(HERE/'forebody_tip_lens.py'),
                   entry=digest(HERE/'forebody_fairing_pass.py'), register=digest(ed.register(code)),
                   projection=digest(HERE/'track_projection.py'), station=digest(HERE/'bahrain.json'),
                   oblique=digest(HERE/'oblique.json'))
    if released:
        job = doc['fairing']['packet']
        assert job['source'] == sources['step'] and job['checks'] == sources['checks']
    if check.is_file():
        prior = read(check)
        if prior['sources'] == sources:
            assert digest(work/'audit'/prior['file']) == prior['sha256']
            print('Current', label, flush=True)
            return
    shots = {}
    link = root/('.'+code+'-Shoulder.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        # The link shares the snapshot bytes and gives the relative
        # libraries the same parent folder for this one comparison.
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                if released:
                    assert fit.inspect(code, doc, job) == doc['fairing']['groups']
                else:
                    job, _ = fit.prepare(code, doc)
            else:
                fit.brow.verify(root, code, doc['tip']['brow'])
            expose(code, data, side, sources, shots, device)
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
