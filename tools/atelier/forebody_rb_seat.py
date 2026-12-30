"""Re-use the three calibrated RB22 lenses. Evaluate the real printed pixels."""
from pathlib import Path
import sys
import os
import json
import subprocess

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
CODE='RB22'
BOARD=HERE/'forebody_rb_exposure.py'
CROPS={'Side':(386,95,668,236),'China':(1020,937,1772,1313),'Reverse':(726,704,1358,1020)}


def evaluate(quality, device):
    import bpy
    import forebody_rb_film as fit
    import forebody_vf_keyline as lens
    from forebody_surface import root,work,digest,read
    from forebody_rb_film import ed,surface_deck
    from forebody_rb_register import authors,DIE,INK
    CHECK=work/'checks'
    assert lens.CODE==CODE and lens.TEAM=='redbull'
    lens.CROPS=CROPS
    lens.OVERHEAD='China'
    path = ed.path(CODE)
    doc = surface_deck(root, CODE)
    issued = 'register' in doc
    note=CHECK/('RB22-RegisterStudy.json' if quality=='print' else 'RegisterTest.json')
    if not issued:
        assert quality=='test'
        for f in (path, ed.receipt(CODE)):
            fit.retain(f)
    original = fit.prior(path)
    base = doc['register']['parent'] if issued else doc['sha256']
    assert digest(original) == base
    secondary = read(CHECK/'Secondary.json')['cars'][CODE]
    source = dict(code=CODE, quality=quality, parent=base, current=doc['sha256'] if issued else None,
                  tool=digest(Path(__file__)), chart=digest(BOARD), authors=authors(),
                  film=INK, die=DIE, camera=digest(HERE/'forebody_vf_keyline.py'), support=digest(HERE/'support_views.json'),
                  lens=digest(HERE/'forebody_tip_lens.py'), trace=digest(CHECK/'WheelTrace.json'),
                  wheel=digest(CHECK/'WheelCamera.json'), reverse=secondary['lens'])
    if note.exists():
        result = read(note)
        if result['sources'] == source:
            assert result['sha256'] == digest(work/'audit'/result['file'])
            return
    shots = {}
    link = root/('.'+CODE+'-Register.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                if issued:
                    layer=doc['register']
                    assert fit.inspect(doc) == layer['groups']
                else:
                    fit.inspect(doc,True)
            lens.expose(side, source, shots, device, secondary)
    finally:
        if link.is_file() and not link.is_symlink() and link.samefile(original):
            link.unlink()
    assert digest(original) == base and digest(path) == doc['sha256']
    payload = dict(sources=source, shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(BOARD), str(root), str(work)],
                   input=json.dumps(payload, allow_nan=False).encode('utf8'),
                   check=True, cwd=HERE.parents[1])
    assert read(note)['sources'] == source


if __name__=='__main__':
    from forebody_rb_film import ed
    mode,engine,car=ed.args[2:]
    assert car==CODE and mode in ('test','print') and engine in ('CPU','OPTIX')
    evaluate(mode,engine)
