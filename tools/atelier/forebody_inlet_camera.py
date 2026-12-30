"""Compare the same two radiator lips under three registered and three inspection lenses."""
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
import forebody_inlet_pass as fit
from forebody_inlet_pass import ed, surface_deck
from forebody_fairing_camera import record, inspection, VIEWS, stripe, wire, material
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_inlet_chart.py'
PROOF = work/'profile'


from forebody_fairing_camera import lens
from forebody_elevation_camera import registered
CODE = ed.args[4] if len(ed.args)>4 else 'VF-26'
assert CODE in ('VF-26','RB22')
CHECK = work/'checks'
REF = work.parent/'shared'/'reference'
import forebody_inlet_bind as bind
import forebody_vf_keyline as registered_lens

CROPS = registered_lens.CROPS = {'Side': (612, 81, 792, 171),
                                'Reverse': (1692, 1233, 1972, 1373),
                                'Bahrain': (1288, 693, 1810, 954)} if CODE=='VF-26' else {
                                'Side': (382, 70, 652, 205),
                                'Reverse': (708, 612, 1452, 984),
                                'China': (960, 820, 2000, 1340)}
registered_lens.OVERHEAD = 'Bahrain' if CODE=='VF-26' else 'China'
STYLES = ('Clay', 'Zebra', 'Wire')


def detail(code, style, width, high):
    base = bpy.data.scenes[ed.title(code, 1)]
    blank = bpy.data.scenes[ed.title(code, 5)]
    shift = read(ed.register(code))['shift']
    VIEWS[style] = ((-.642,.432,.568), (-1., .73, .285), .536, .5) if CODE=='VF-26' else (
        (.117,.573,.445), (-.267,1.,.623), 1.424, .5)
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
    included = ('Sidepod and radiator throat','Radiator lamella')
    if CODE=='RB22':
        included+=('Panel fastener seat','Panel fastener head','Hex socket')
    group = [o for o in blank.objects if o.type == 'MESH' and not o.hide_render and
             o.get('Part') in included and (o.get('Part') in included[:2] or
             any(o.name.startswith(str(i+1).zfill(4)+' ') for k in (725,789) for i in range(k+1,k+28)))]
    names = sorted(o['Part'] for o in group)
    assert names.count('Sidepod and radiator throat')==2 and names.count('Radiator lamella')>=2, names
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
        return detail(CODE,key,width,high)
    return registered_lens.point(key,width,high,secondary)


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
        frame = PROOF/f'Inlet-{key}-{side}.png'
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
    issued = 'inlet' in doc
    note = CHECK/((CODE+'-InletStudy.json') if quality == 'print' else ('InletTest.json' if CODE=='VF-26' else 'RollTest.json'))
    if not issued:
        assert quality=='test'
        for f in (path, ed.receipt(CODE)):
            fit.retain(f)
    original = fit.prior(path)
    base = doc['inlet']['parent'] if issued else doc['sha256']
    assert digest(original) == base
    secondary = read(CHECK/'Secondary.json')['cars'][CODE]
    source = dict(code=CODE, quality=quality, parent=base, current=doc['sha256'] if issued else None,
                  tool=digest(Path(__file__)), chart=digest(BOARD), authors=bind.authors(),
                  film=doc['keyline']['film'], inlet=digest(root/(CODE+'-Inlet.step')), support=digest(HERE/'support_views.json'),
                  lens=digest(HERE/'forebody_tip_lens.py'), trace=digest(CHECK/'WheelTrace.json'),
                  wheel=digest(CHECK/'WheelCamera.json'), reverse=secondary['lens'])
    if note.exists():
        result = read(note)
        if result['sources'] == source:
            assert result['sha256'] == digest(work/'audit'/result['file'])
            return
    shots = {}
    link = root/('.'+CODE+'-Inlet.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                if issued:
                    layer=doc['inlet']
                    assert fit.inspect(CODE,doc,layer['packet']) == layer['groups']
                else:
                    fit.prepare(CODE,doc)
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
    mode, engine = ed.args[2:4]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU','OPTIX')
    evaluate(mode, engine)
