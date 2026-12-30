"""Paired exposures of W17 optics from three locked views."""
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
import forebody_blade_pass as fit
from forebody_blade_pass import ed, surface_deck
from forebody_fairing_camera import record, inspection, VIEWS, stripe, wire, material
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_blade_chart.py'
PROOF = work/'profile'


from forebody_fairing_camera import lens
from forebody_elevation_camera import registered
CODE = ed.args[4]
CHECK = work/'checks'
REF = work.parent/'shared'/'reference'
import forebody_blade_bind as bind

TITLE = bind.TITLE
BASE = bind.BASE
assert CODE==bind.CODE
CROPS={'Side':(451,9,555,61),'Japan':(1681,540,1937,668),'Reverse':(1050,524,1338,668)}
STYLES=('Clay','Zebra','Wire')


def detail(code, style, width, high):
    base = bpy.data.scenes[ed.title(code, 1)]
    blank = bpy.data.scenes[ed.title(code, 5)]
    shift = read(ed.register(code))['shift']
    VIEWS[style]=((.304,0.,1.07),(-.894,.49,.61),.407,.5)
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
    group=[o for o in blank.objects if o.type=='MESH' and not o.hide_render and
           ((o.name[:4].isdigit() and 857<=int(o.name[:4])<=884 and o.get('Group')==5) or bind.PIN in o)]
    names=sorted(o['Part'] for o in group)
    assert names.count('Camera tower')==1
    assert names.count('Aerial lead')==1 and names.count('Telemetry antenna') in (1,2)
    assert names.count('Aerial grommet')==1+names.count('Telemetry antenna')
    for ob in group:
        q = ob.copy()
        q.animation_data_clear()
        m = ob.matrix_world.copy()
        q.parent = None
        m.translation.x -= shift
        q.matrix_world = m
        sc.collection.objects.link(q)
    show(sc)
    return sc, dict(parts=['W17 camera head'], axis=list(VIEWS[style][1]))


def point(key,width,high,secondary):
    if key in STYLES:
        return detail(CODE,key,width,high)
    sc=bpy.data.scenes[ed.title(CODE,1)]
    show(sc)
    box=CROPS[key]
    if key=='Side':
        photo,job=registered(CODE)
        _,camera,_,name,offset=job
        measure=('under',camera,box,name,offset)
    elif key=='Japan':
        t=np.array(secondary['lens'],float)
        t[4:]*=secondary['size'][0]/secondary['width']
        name,offset=secondary['file'],(0,0)
        assert name=='gp-mercedes-7.webp'
        measure=('reverse',t,box,name,offset)
    else:
        v=next(p for p in lens.SUPPORT if p['id']=='mercedes')
        t=np.asarray(v['lens'],float)
        t[4:]*=2700/v['frame'][0]
        name,offset=v['file'],(0,0)
        assert name=='bahrain-09-mercedes.webp'
        measure=('reverse',t,box,name,offset)
    origin=read(root/'Checks'/(BASE+'.json'))['photo']['references'][name]
    assert digest(REF/name)==origin
    eye=lens.camera(sc,measure,width)
    if key!='Side':
        eye.data.clip_start=float(measure[1][3])-5.
    sc.cycles.samples=128 if high else 12
    sc.cycles.seed=662
    sc.cycles.use_denoising=True
    sc.cycles.use_adaptive_sampling=high
    sc.cycles.max_bounces=5
    return sc,dict(file=name,sha256=origin,rect=[a+b for a,b in zip(box,offset*2,strict=True)])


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
        frame = PROOF/f'{TITLE}-{key}-{side}.png'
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
    issued = 'service' in doc
    note = CHECK/(BASE+'Study.json' if quality=='print' else TITLE+'Test.json')
    if not issued:
        assert quality=='test'
        for f in (path, ed.receipt(CODE)):
            fit.retain(f)
    original = fit.prior(path)
    base = doc['service']['parent'] if issued else doc['sha256']
    assert digest(original) == base
    secondary = read(CHECK/'Secondary.json')['cars'][CODE]
    source = dict(code=CODE, quality=quality, parent=base, current=doc['sha256'] if issued else None,
                  tool=digest(Path(__file__)), chart=digest(BOARD), authors=bind.authors(),
                  part=digest(root/(BASE+'.step')), packet=digest(root/'Checks'/(BASE+'.json')),
                  lens=digest(HERE/'forebody_tip_lens.py'), trace=digest(CHECK/'WheelTrace.json'),
                  wheel=digest(CHECK/'WheelCamera.json'), reverse=secondary['lens'],
                  support=digest(HERE/'support_views.json'), mesh=digest(HERE/'forebody_blade_packet.py'))
    if note.exists():
        result = read(note)
        if result['sources'] == source:
            assert result['sha256'] == digest(work/'audit'/result['file'])
            return
    shots = {}
    link = root/('.'+BASE+'.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                if issued:
                    layer=doc['service']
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
