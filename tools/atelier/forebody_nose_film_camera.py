"""Paired exposures of the nose lacquer in two measured camera projections."""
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
import forebody_nose_film_pass as fit
from forebody_nose_film_pass import ed, surface_deck
from forebody_fairing_camera import record, lens
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_nose_film_chart.py'
PROOF = work/'profile'


from forebody_elevation_camera import registered

CHECK = work/'checks'
REF = work.parent/'shared'/'reference'
CROPS = {
    'VCARB-03': (1980, 1164, 2756, 1552),
    'MCL40':    (2392, 1162, 3192, 1562),
    'MAC-26':   (390, 539, 930, 809),
    'FW48':     (465, 655, 921, 883),
    'AMR26':    (2712, 1287, 3192, 1527),
}


def point(code, key, width, high, secondary):
    sc=bpy.data.scenes[ed.title(code,1)]
    show(sc)
    if key=='Side':
        photo,job=registered(code)
        _,camera,_,name,offset=job
        top=round(photo['front'][1])-76
        box=(934,top,1190,top+128)
        assert 0<=top and box[-1]<=photo['frame'][1]
        measure=('under',camera,box,name,offset)
    else:
        t=np.array(secondary['lens'],float)
        t[4:]*=secondary['size'][0]/secondary['width']
        name,offset=secondary['file'],(0,0)
        box=CROPS[code]
        measure=('reverse',t,box,name,offset)
    origin=digest(REF/name)
    eye=lens.camera(sc,measure,width)
    if key!='Side' and t[3]>10.:
        eye.data.clip_start=float(t[3])-5.
    sc.cycles.samples=108 if high else 12
    sc.cycles.seed=663
    sc.cycles.use_denoising=True
    sc.cycles.use_adaptive_sampling=high
    sc.cycles.max_bounces=5
    return sc,dict(file=name,sha256=origin,rect=[a+b for a,b in zip(box,offset*2,strict=True)])


def expose(side, source, shots, device, secondary):
    code = source['code']
    high = source['quality'] == 'print'
    width = 1408 if high else 832
    for key in ('Side','Angle'):
        sc, extras = point(code,key, width, high, secondary)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width'] == 2*settings['height'] == width
        frame = PROOF/f'NoseFilm-{key}-{side}.png'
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
    path=ed.path(code)
    doc=surface_deck(root,code)
    issued='noseFilm' in doc
    note=CHECK/(code+'-NoseFilm'+('Study.json' if quality=='print' else 'Trial.json'))
    if not issued:
        assert quality=='test'
        for f in (path,ed.receipt(code)):
            fit.retain(f)
    original=fit.prior(path)
    base=doc['noseFilm']['parent'] if issued else doc['sha256']
    assert digest(original)==base
    secondary=read(CHECK/'Secondary.json')['cars'][code]
    source=dict(code=code,quality=quality,parent=base,current=doc['sha256'] if issued else None,
                tool=digest(Path(__file__)),chart=digest(BOARD),film=fit.film.signature(code),
                references=fit.references(code),context=fit.film.PHOTOS[code],
                lens=digest(HERE/'forebody_tip_lens.py'),trace=digest(CHECK/'WheelTrace.json'),
                wheel=digest(CHECK/'WheelCamera.json'),reverse=secondary['lens'])
    if note.exists():
        result=read(note)
        if result['sources']==source:
            assert result['sha256']==digest(work/'audit'/result['file'])
            return
    shots={}
    link=root/('.'+code+'-NoseFilm.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve()==link
    try:
        os.link(original,link)
        for side in (0,1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                if issued:
                    layer=doc['noseFilm']
                    assert fit.inspect(code,doc)==(layer['locked'],layer['groups'])
                else:
                    fit.prepare(code,doc)
            expose(side,source,shots,device,secondary)
    finally:
        if link.is_file() and not link.is_symlink() and link.samefile(original):
            link.unlink()
    assert digest(original)==base and digest(path)==doc['sha256']
    payload=dict(sources=source,shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(BOARD),str(root),str(work)],
                   input=json.dumps(payload,allow_nan=False).encode('utf8'),
                   check=True,cwd=HERE.parents[1])
    assert read(note)['sources']==source


if __name__=='__main__':
    mode,engine,*codes=ed.args[2:]
    assert __debug__ and mode in ('test','print') and engine in ('CPU','OPTIX') and codes
    for code in codes:
        assert code in fit.film.CODES
        evaluate(code,mode,engine)
