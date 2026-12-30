"""Second face of the MAC-26. Compare the two carbon views and a silver control."""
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
import forebody_mac_pass as fit
from forebody_mac_pass import ed, surface_deck
from forebody_fairing_camera import record, lens
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_mac_chart.py'
PROOF = work/'profile'




CHECK = work/'checks'
REF = work.parent/'shared'/'reference'
CROPS={
    "Angle": [
        "gp-cadillac-8.webp",
        [
            410,
            402,
            1010,
            802
        ]
    ],
    "Bahrain": [
        "bahrain-04-cadillac.webp",
        [
            573,
            799,
            1353,
            1319
        ]
    ],
    "Opposite": [
        "gp-cadillac-6.webp",
        [
            1260,
            855,
            2184,
            1471
        ]
    ]
}


def point(code,key,width,high,secondary):
    sc=bpy.data.scenes[ed.title(code,1)]
    show(sc)
    name,box=CROPS[key]
    if key=='Angle':
        row=secondary
        scale=row['size'][0]/row['width']
    else:
        listed='oblique.json' if key=='Opposite' else 'support_views.json'
        row=next(k for k in read(HERE/listed) if k['id']=='cadillac')
        scale=3200./768. if key=='Opposite' else 2700./row['frame'][0]
    t=np.asarray(row['lens'],float).copy()
    t[4:]*=scale
    eye=lens.camera(sc,('reverse',t,box,name,(0,0)),width)
    if t[3]>10.:
        eye.data.clip_start=float(t[3])-5.
    sc.cycles.samples=108 if high else 12
    sc.cycles.seed=663
    sc.cycles.use_denoising=True
    sc.cycles.use_adaptive_sampling=high
    sc.cycles.max_bounces=5
    return sc,dict(file=name,sha256=digest(REF/name),rect=box,lens=t.tolist())


def expose(side, source, shots, device, secondary):
    code = source['code']
    high = source['quality'] == 'print'
    width = 1512 if high else 792
    for key in CROPS:
        sc, extras = point(code,key, width, high, secondary)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width']==width and 2*width==3*settings['height']
        frame = PROOF/f'Cheek-{key}-{side}.png'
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
    issued='cheek' in doc
    note=CHECK/(code+'-Cheek'+('Study.json' if quality=='print' else 'Trial.json'))
    if not issued:
        assert quality=='test'
        for f in (path,ed.receipt(code)):
            fit.retain(f)
    original=fit.prior(path)
    base=doc['cheek']['parent'] if issued else doc['sha256']
    assert digest(original)==base
    secondary=read(CHECK/'Secondary.json')['cars'][code]
    source=dict(code=code,quality=quality,parent=base,current=doc['sha256'] if issued else None,
                tool=digest(Path(__file__)),chart=digest(BOARD),film=fit.film.signature(code),
                references=fit.references(code),context=fit.film.PHOTOS[code],
                lens=digest(HERE/'forebody_tip_lens.py'),control=digest(HERE/'oblique.json'),
                support=digest(HERE/'support_views.json'),reverse=secondary['lens'])
    if note.exists():
        result=read(note)
        if result['sources']==source:
            assert result['sha256']==digest(work/'audit'/result['file'])
            return
    shots={}
    link=root/('.'+code+'-Cheek.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve()==link
    try:
        os.link(original,link)
        for side in (0,1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                if issued:
                    layer=doc['cheek']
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
