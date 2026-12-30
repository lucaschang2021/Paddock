"""Record two real exposures and three unpainted front foot inspections."""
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
import forebody_vf_pass as fit
from forebody_vf_pass import ed, surface_deck
from forebody_fairing_camera import record, inspection, VIEWS, stripe, wire, material
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_vf_chart.py'
PROOF = work/'profile'


from forebody_fairing_camera import lens
from forebody_elevation_camera import registered
CODE = 'VF-26'
CHECK = work/'checks'
REF = work.parent/'shared'/'reference'
CROPS = {'Side': (638, 54, 834, 152), 'Reverse': (1610, 1118, 2150, 1388)}
STYLES = ('Clay', 'Zebra', 'Wire')


def detail(code, style, width, high):
    base = bpy.data.scenes[ed.title(code, 1)]
    blank = bpy.data.scenes[ed.title(code, 5)]
    shift = read(ed.register(code))['shift']
    VIEWS[style] = ((-.884,.012,.680), (-.48, 1., .775), .443, .5)
    sc = inspection(base, code, style, 88, width=width, spp=48 if high else 6)
    for ob in list(sc.objects):
        if ob.type == 'MESH':
            assert not ob.library
            bpy.data.objects.remove(ob, do_unlink=True)
    if style == 'Wire':
        mat = wire()
        for n in mat.node_tree.nodes:
            if n.type == 'WIREFRAME':
                n.inputs[0].default_value = .39
    elif style == 'Zebra':
        mat = stripe()
    else:
        mat = material('Inspection ceramic', (.67, .685, .69), .30)
    sc.view_layers[0].material_override = mat
    show(blank)
    blank.frame_set(1)
    show(blank)
    group = [o for o in blank.objects if o.type == 'MESH' and not o.hide_render and
             o.get('Part') in ('Nose camera','Camera window','Halo post','Halo foot','Halo front return')]
    names = sorted(o['Part'] for o in group)
    assert all(names.count(k) == 1 for k in ('Halo post', 'Nose camera')) and names.count('Halo front return') == 2, names
    for ob in group:
        q = ob.copy()
        q.animation_data_clear()
        m = ob.matrix_world.copy()
        q.parent = None
        m.translation.x -= shift
        q.matrix_world = m
        sc.collection.objects.link(q)
    show(sc)
    return sc, dict(parts=names)


def point(key, width, high, secondary):
    if key in STYLES:
        return detail(CODE, key, width, high)
    sc = bpy.data.scenes[ed.title(CODE, list(CROPS).index(key)+1)]
    show(sc)
    box = CROPS[key]
    if key == 'Side':
        photo, job = registered(CODE)
        _, camera, _, name, offset = job
        measure = ('under', camera, box, name, offset)
        origin = photo['sha256']
    else:
        t = np.array(secondary['lens'], float)
        t[4:] *= secondary['size'][0]/secondary['width']
        name, offset = secondary['file'], (0, 0)
        measure = ('reverse', t, box, name, offset)
        origin = secondary['sha256']
    assert digest(REF/name) == origin
    lens.camera(sc, measure, width)
    sc.cycles.samples = 104 if high else 10
    sc.cycles.seed = 662
    sc.cycles.use_denoising = True
    sc.cycles.use_adaptive_sampling = high
    sc.cycles.max_bounces = 5
    return sc, dict(file=name, sha256=origin, rect=[a+b for a,b in zip(box,offset*2,strict=True)])


def expose(side, source, shots, device, secondary):
    code = CODE
    high = source['quality'] == 'print'
    width = 1440 if high else 832
    for key in (*CROPS, *STYLES):
        sc, extras = point(key, width, high, secondary)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width'] == 2*settings['height'] == width
        frame = PROOF/f'Apron-{key}-{side}.png'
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


def evaluate(quality, device):
    path = ed.path(CODE)
    doc = surface_deck(root, CODE)
    layer = doc['apron']
    note = CHECK/('VF-26-ApronStudy.json' if quality == 'print' else 'ApronTest.json')
    original = fit.prior(path)
    base = layer['parent']
    assert digest(original) == base
    secondary = read(CHECK/'Secondary.json')['cars'][CODE]
    source = dict(code=CODE, quality=quality, parent=base, current=doc['sha256'],
                  tool=digest(Path(__file__)), chart=digest(BOARD), authors=fit.authors(CODE),
                  checks=digest(root/'Checks/VF-26-Apron.json'), source=layer['packet']['source'],
                  lens=digest(HERE/'forebody_tip_lens.py'), trace=digest(CHECK/'WheelTrace.json'),
                  wheel=digest(CHECK/'WheelCamera.json'), reverse=secondary['lens'])
    if note.exists():
        result = read(note)
        if result['sources'] == source:
            assert result['sha256'] == digest(work/'audit'/result['file'])
            return
    shots = {}
    link = root/'.VF-26-Apron.link.blend'
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                assert fit.inspect(CODE,doc,layer['packet']) == layer['groups']
            expose(side, source, shots, device, secondary)
    finally:
        if link.is_file() and not link.is_symlink() and link.samefile(original):
            link.unlink()
    assert digest(original) == base and digest(path) == doc['sha256']
    payload = dict(sources=source, shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(BOARD), str(root), str(work)],
                   input=json.dumps(payload, allow_nan=False).encode('utf8'),
                   check=True, cwd=HERE.parents[1])
    assert read(note)['sources'] == source


if __name__ == '__main__':
    mode, engine = ed.args[2:]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU','OPTIX')
    evaluate(mode, engine)
