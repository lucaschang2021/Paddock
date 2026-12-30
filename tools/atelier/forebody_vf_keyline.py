"""Photograph the VF-26 and RB22 transfers with three registered lenses."""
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
import forebody_vf_lacquer as fit
from forebody_vf_lacquer import ed, surface_deck
from forebody_fairing_camera import record
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_vf_transfer.py'
PROOF = work/'profile'


from forebody_fairing_camera import lens
from forebody_elevation_camera import registered
CODE = ed.args[4] if len(ed.args)>4 else 'VF-26'
assert CODE in ('VF-26','RB22')
TEAM = 'haas' if CODE == 'VF-26' else 'redbull'
OVERHEAD = 'Bahrain' if CODE == 'VF-26' else 'Japan'
CHECK = work/'checks'
REF = work.parent/'shared'/'reference'
CROPS = {OVERHEAD: (904, 552, 1812, 1006),
         'Side': (596, 63, 816, 173), 'Reverse': (1558, 1130, 2180, 1441)} if CODE=='VF-26' else {
         OVERHEAD: (964, 805, 1896, 1271),
         'Side': (362, 52, 782, 262), 'Reverse': (658, 531, 1562, 983)}


def point(key, width, high, secondary):
    sc = bpy.data.scenes[ed.title(CODE, 1 if key=='Side' else 2)]
    show(sc)
    box = CROPS[key]
    if key == OVERHEAD:
        anchor, = [q for q in lens.SUPPORT if q['id']==TEAM]
        name, offset = anchor['file'], (0,0)
        refs = read(HERE.parents[1]/'assets_ref'/'index.json')['teams'][TEAM]
        origin, = [q['sha256'] for q in refs['photographs'] if q['file']==name]
        t = np.array(anchor['lens'],float)
        t[4:] *= (2700. if TEAM=='haas' else 3200.)/anchor['frame'][0]
        measure = ('pad',t,box,name,offset)
    elif key == 'Side':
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
    for key in CROPS:
        sc, extras = point(key, width, high, secondary)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width'] == 2*settings['height'] == width
        frame = PROOF/f'Keyline-{key}-{side}.png'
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
    issued = 'keyline' in doc
    note = CHECK/((CODE+'-KeylineStudy.json') if quality == 'print' else ('KeylineTest.json' if CODE=='VF-26' else 'IndigoTest.json'))
    if not issued:
        assert quality=='test'
        for f in (path, ed.receipt(CODE)):
            fit.retain(f)
    original = fit.prior(path)
    base = doc['keyline']['parent'] if issued else doc['sha256']
    assert digest(original) == base
    secondary = read(CHECK/'Secondary.json')['cars'][CODE]
    source = dict(code=CODE, quality=quality, parent=base, current=doc['sha256'] if issued else None,
                  tool=digest(Path(__file__)), chart=digest(BOARD), authors=fit.authors(CODE),
                  film=fit.finish(CODE).identity(), support=digest(HERE/'support_views.json'),
                  lens=digest(HERE/'forebody_tip_lens.py'), trace=digest(CHECK/'WheelTrace.json'),
                  wheel=digest(CHECK/'WheelCamera.json'), reverse=secondary['lens'])
    if note.exists():
        result = read(note)
        if result['sources'] == source:
            assert result['sha256'] == digest(work/'audit'/result['file'])
            return
    shots = {}
    link = root/('.'+CODE+'-Keyline.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                if issued:
                    layer=doc['keyline']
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
