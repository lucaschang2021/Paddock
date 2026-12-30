"""Inspect the A526 centre section under three fixed wheel cameras."""
import json
import os
from pathlib import Path
import subprocess
import sys

import bpy
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forebody_stud_pass as fit
from forebody_stud_pass import ed, surface_deck
import forebody_datum_camera as studio
from forebody_datum_camera import (CROPS, record, lens, inspection, VIEWS, stripe, wire,
                                    material, CHECK, PROOF, REF, show, digest, read, work, root)

BOARD = HERE/'forebody_stud_chart.py'
CROPS.update(Side=(1040, 162, 1170, 227), LowJP=(2800, 1419, 3200, 1619))


def track(code, width, high, key, survey):
    if key != 'High':
        return studio.track(code, width, high, key, survey)
    data = next(r for r in read(HERE/'support_views.json') if r['id']=='alpine')
    sc = bpy.data.scenes[ed.title(code, 2)]
    show(sc)
    # Use the reflected light rig of the opposite high camera. Never
    # modify the shell or re-centre the tip to line up the picture.
    rect = (2072, 206, 2408, 374)
    assert data['frame'] == [830, 553] and data['file'] == 'bahrain-17-alpine.webp'
    t = np.array(data['lens'], float)
    t[4:] *= 2700/830
    lens.camera(sc, ('high', t, rect, data['file'], (0,0)), width)
    sc.cycles.samples = 112 if high else 6
    sc.cycles.seed = 532
    sc.cycles.use_denoising = True
    sc.cycles.use_adaptive_sampling = high
    sc.cycles.max_bounces = 5
    return sc, dict(file=data['file'], sha256=digest(REF/data['file']), rect=list(rect))


def detail(code, key, width, high):
    base = bpy.data.scenes[ed.title(code, 1)]
    blank = bpy.data.scenes[ed.title(code, 5)]
    shift = read(ed.register(code))['shift']
    style = key
    VIEWS[style] = ((-2.728, .092, .237), (-.296, 1., .182), .466, .5)
    sc = inspection(base, code, style, 88, width=width, spp=64 if high else 6)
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
    include = {'Survival cell and nose', 'Flush adjuster bezel', 'Flush adjuster socket',
               'Central flap housing', 'Nose pylon', 'Main plane', 'First flap',
               'Pylon shoe return', 'Actuator collar', 'Flap actuator', 'Quick release head'}
    group = [o for o in blank.objects if o.type == 'MESH' and not o.hide_render and o.get('Part') in include]
    names = sorted(o['Part'] for o in group)
    assert names.count('Nose pylon') == names.count('Pylon shoe return') == 2 and {'Survival cell and nose','Central flap housing',
            'Main plane','Flush adjuster bezel','Flush adjuster socket'} <= set(names), names
    for ob in group:
        q = ob.copy()
        q.animation_data_clear()
        m = ob.matrix_world.copy()
        q.parent = None
        m.translation.x -= shift
        q.matrix_world = m
        sc.collection.objects.link(q)
    show(sc)
    assert names.count("Quick release head") in (0,6)
    return sc, [a for a in names if a!="Quick release head"]


def expose(code, survey, side, source, shots, device):
    high = source['quality'] == 'print'
    width = 1800 if high else 812
    # High uses the unmodified environment before the low Suzuka rig is installed.
    names = ['Side', 'High', 'LowJP', 'Foot', 'Zebra', 'Wire']
    for key in names:
        if key in CROPS or key == 'High':
            sc, extras = track(code, width, high, key, survey)
        else:
            sc, extras = detail(code, key, width, high)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width'] == 2*settings['height'] == width
        frame = PROOF/f'Studs-{key}-{side}.png'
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
    released = 'studs' in doc
    label = code+'-StudsStudy' if quality == 'print' else code+'-StudsTrial'
    check = work/'checks'/(label+'.json')
    mark = ed.CHECKS/(code+'-Studs.json')
    data = read(mark)
    assert released and code == 'A526'
    survey = read(CHECK/'DatumSurvey.json')
    assert digest(CHECK/'WheelCamera.json') == survey['registration']
    assert digest(CHECK/'WheelTrace.json') == survey['trace']
    assert survey['method'] == digest(HERE/'forebody_datum_survey.py')
    original = fit.prior(path)
    parent = doc['studs']['parent']
    assert digest(original) == parent and data['sha256'] == digest(root/data['file'])
    sources = dict(code=code, quality=quality, parent=parent,
                   current=doc['sha256'], step=data['sha256'],
                   checks=digest(mark), tool=digest(Path(__file__)), chart=digest(BOARD),
                   gauge=digest(root/'Source/gauges.py'), lens=digest(HERE/'forebody_tip_lens.py'),
                   climate=digest(HERE/'track_weather.py'),
                   entry=digest(HERE/'forebody_stud_pass.py'), studio=digest(Path(studio.__file__)),
                   pose=digest(HERE/'support_views.json'), assembly=digest(HERE/'forebody_fairing_camera.py'), register=digest(ed.register(code)),
                   projection=digest(HERE/'track_projection.py'), station=survey['registration'],
                   oblique=digest(CHECK/'DatumSurvey.json'))
    origins = {row['file']: row['sha256'] for row in read(ed.CHECKS/'A526-Web.json')['photos']}
    assert all(origins[r['file']]==r['sha256']for r in data['photos'])
    assert len(origins)==3 and all(digest(REF/n)==h for n,h in origins.items())
    sources['photos']=origins
    job = doc['studs']['packet']
    assert job['step'] == sources['step'] and job['checks'] == sources['checks']
    if check.is_file():
        prior = read(check)
        if prior['sources'] == sources:
            assert digest(work/'audit'/prior['file']) == prior['sha256']
            print('Current', label, flush=True)
            return
    shots = {}
    link = root/('.'+code+'-Studs.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        # The link shares the snapshot bytes and gives the relative
        # libraries the same parent folder for this one comparison.
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                assert fit.inspect(code, doc, job) == doc['studs']['groups']
            else:
                assert fit.prior(receipt).is_file() and digest(fit.prior(receipt)) == doc['studs']['record']
                assert read(fit.prior(receipt))['sha256'] == parent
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
