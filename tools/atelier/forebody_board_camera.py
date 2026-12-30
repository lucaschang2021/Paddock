"""Compare isolated wake boards or the three W17 upper panels in identical light."""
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
import forebody_board_pass as boards
import forebody_silver_pass as silver
from forebody_board_pass import ed, surface_deck
from forebody_fairing_camera import record, inspection, VIEWS, stripe, wire, material
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_board_chart.py'
PROOF = work/'profile'


def detail(code, style, width, high):
    base = bpy.data.scenes[ed.title(code, 1)]
    blank = bpy.data.scenes[ed.title(code, 5)]
    shift = read(ed.register(code))['shift']

    # Look along the positive Y side with the front of the car at the right of frame.
    # The other side would show through the slots, confusing the section.
    # Offset the optical centre, never the plate. A common magnification
    # and light rig keep thin leaves comparable to the tall return.
    dx, dz = {
        'SF-26': (3,38), 'MCL40': (94,31), 'RB22': (35,-30),
        'AMR26': (0,-23), 'A526': (38,0), 'FW48': (8,26),
        'VCARB-03': (7,-5), 'VF-26': (3,27), 'R26': (53,-20),
        'MAC-26': (4,-17),
    }.get(code,(0,0))
    aim = (-.676+.001*dx, .788, .253+.001*dz)
    VIEWS[style] = (aim, (.38, 1., .255), .92, .5)
    if code == 'W17':
        VIEWS[style] = ((.974,.18,.673), (.37,1.,.51),1.616,.5)
    sc = inspection(base, code, style, 94, width=width, spp=48 if high else 6)
    for ob in list(sc.objects):
        if ob.type == 'MESH':
            assert not ob.library
            bpy.data.objects.remove(ob, do_unlink=True)
    if style == 'Wire':
        mat = wire()
        for n in mat.node_tree.nodes:
            if n.type == 'WIREFRAME':
                n.inputs[0].default_value = .40
    elif style == 'Zebra':
        mat = stripe()
    else:
        mat = material('Inspection ceramic', (.67, .685, .69), .30)
    sc.view_layers[0].material_override = mat
    show(blank)
    blank.frame_set(1)
    show(blank)
    if code == 'W17':
        group = [o for o in blank.objects if o.type == 'MESH' and not o.hide_render and
                 o.get('Part') in ('Cockpit shoulder rail', 'Engine cowling')]
        names = sorted(o['Part'] for o in group)
        assert names == ['Cockpit shoulder rail']*2 + ['Engine cowling'], names
    else:
        include = {'Tyre wake board', 'Wake return', 'Board hanger', 'Upright clamp', 'Vane collar', 'Vane lock', 'Vane recess'}
        graph = bpy.context.evaluated_depsgraph_get()
        group = []
        for ob in blank.objects:
            if ob.type != 'MESH' or ob.hide_render or ob.get('Part') not in include:
                continue
            obj = ob.evaluated_get(graph)
            bounds = np.asarray(obj.bound_box)
            world = bounds @ np.asarray(obj.matrix_world)[:3, :3].T + np.asarray(obj.matrix_world)[:3, 3]
            assert world[:, 1].min()*world[:, 1].max() > 0.
            if world[:, 1].mean() > 0.:
                group.append(ob)
        names = sorted(o['Part'] for o in group)
        assert 1 <= names.count('Tyre wake board') <= 4
        assert names.count('Board hanger') == 2, names
        assert names.count('Upright clamp') == 2 * names.count('Wake return'), names
        anchors = names.count('Board hanger') + names.count('Upright clamp')
        assert all(names.count(x) == anchors for x in ('Vane collar','Vane lock','Vane recess')), names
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


def expose(code, side, source, shots, device):
    high = source['quality'] == 'print'
    width = 1640 if high else 844
    for key in ('Foot', 'Zebra', 'Wire'):
        sc, extras = detail(code, key, width, high)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width'] == 2*settings['height'] == width
        frame = PROOF/f'Board-{key}-{side}.png'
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
    path = ed.path(code)
    doc = surface_deck(root, code)
    layer, kind, fit = ('silver','Mantle',silver) if code == 'W17' else ('board','Board',boards)
    label = code+'-'+kind+'Study' if quality == 'print' else kind+'Test'
    check = work/'checks'/(label+'.json')
    mark = ed.CHECKS/(code+'-'+kind+'.json')
    data = read(mark)
    assert layer in doc
    original = fit.prior(path)
    parent = doc[layer]['parent']
    assert digest(original) == parent and data['sha256'] == digest(root/data['file'])
    sources = dict(code=code, quality=quality, parent=parent, current=doc['sha256'],
                   step=data['sha256'], checks=digest(mark), tool=digest(Path(__file__)),
                   chart=digest(BOARD), gauge=digest(root/'Source/gauges.py'),
                   entry=digest(Path(fit.__file__)),
                   assembly=digest(HERE/'forebody_fairing_camera.py'), register=digest(ed.register(code)))
    job = doc[layer]['mantle' if code == 'W17' else 'packet']
    assert job['source'] == sources['step'] and job['checks'] == sources['checks']
    if check.is_file():
        prior = read(check)
        if prior['sources'] == sources:
            assert digest(work/'audit'/prior['file']) == prior['sha256']
            print('Current', label, flush=True)
            return
    shots = {}
    link = root/('.'+code+'-Board.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        # The link shares the snapshot bytes and gives the relative
        # libraries the same parent folder for this one comparison.
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                blank = bpy.data.scenes[ed.title(code, 5)]
                show(blank)
                if code == 'W17':
                    fit.bind.inspect(blank, job, True)
                else:
                    assert fit.fit.examine(blank, job, True) == doc['board']['groups']['5']
            expose(code, side, sources, shots, device)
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
