"""Paired, wheel-registered inlet crops and three immutable tooling views."""
from pathlib import Path
import json
import os
import subprocess
import sys
import bpy
import numpy as np

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import forebody_lip_camera as studio
from forebody_lip_camera import ed,digest,root,work,read,surface_deck,IMAGES,SCOPE,CHECK,REF
BOARD=HERE/'forebody_induction_chart.py'


def evaluate(code,quality,device):
    if code=='SF-26':
        import forebody_sf_pass as fit
        boxes=[(1740,299,2100,539),(1652,248,2072,528)]
    else:
        import forebody_opening_pass as fit
        boxes=None
    path,receipt=ed.path(code),ed.receipt(code)
    doc=surface_deck(root,code)
    parent=doc['induction']['parent']
    original=fit.prior(path)
    label=code+'-Induction'+('Study' if quality=='print' else 'Trial')
    check=CHECK/(label+'.json')
    mark=ed.CHECKS/(code+'-Induction.json')
    data=read(mark)
    job=doc['induction']['packet']
    assert digest(original)==parent and data['sha256']==digest(root/data['file'])==job['source']
    assert digest(mark)==job['checks']
    sources=dict(code=code,quality=quality,parent=parent,current=doc['sha256'],step=job['source'],
                 checks=job['checks'],tool=digest(Path(__file__)),chart=digest(BOARD),
                 lens=digest(HERE/'forebody_tip_lens.py'),register=digest(ed.register(code)),
                 studio=digest(Path(studio.__file__)),photos={})
    jobs={}
    for i,(key,photo) in enumerate(zip(IMAGES,data['photos'],strict=True)):
        name=photo['file']
        assert digest(REF/name)==photo['sha256']
        sources['photos'][name]=photo['sha256']
        box=boxes[i] if boxes else photo['box']
        assert (box[2]-box[0])*2==(box[3]-box[1])*3
        jobs[key]=('entry',np.asarray(photo['lens'],float),tuple(box),name,(0,0))
    if check.is_file():
        prior = read(check)
        if prior['sources'] == sources:
            assert digest(work/'audit'/prior['file']) == prior['sha256']
            print('Current', label, flush=True)
            return
    shots = {}
    link = root/('.'+code+'-Induction.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        # The link shares the snapshot bytes and gives the relative
        # libraries the same parent folder for this one comparison.
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                assert fit.inspect(code, doc, job) == doc['induction']['groups']
            else:
                assert fit.prior(receipt).is_file() and digest(fit.prior(receipt)) == doc['induction']['record']
                assert read(fit.prior(receipt))['sha256'] == parent
            studio.expose(side,sources,shots,device,jobs,IMAGES+SCOPE)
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
