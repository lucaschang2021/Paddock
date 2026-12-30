"""Apply the matched RB22 side film to the four installed views. Leave clay untouched."""
from pathlib import Path
import json
import os
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_nose_pass import ed, before, safe
from forebody_wall_pass import scene_check
from forebody_fairing_pass import open_scene
from forebody_installation import surface_deck
from forebody_inlet_pass import inspect as structure
import forebody_rb_register as film
CODE='RB22'


def prior(path):
    assert safe(path).name in ('RB22-Surface.blend','RB22-Surface.json')
    return safe(before/path.name.replace('-Surface.', '-BeforeRegister.'))


def retain(path):
    stored=prior(path)
    if not stored.exists():os.link(path,stored)
    assert stored.samefile(path)
    return stored


def inspect(doc, apply=False):
    layer=doc['inlet']
    assert structure(CODE,doc,layer['packet'])==layer['groups']
    groups,pool={},{}
    for i in range(1,5):
        sc=bpy.data.scenes[ed.title(CODE,i)]
        ed.show(sc)
        groups[str(i)]=film.apply(sc,pool) if apply else film.inspect(sc)
    assert len(pool)==int(apply)
    assert film.TAG not in bpy.data.scenes[ed.title(CODE,5)]
    assert not any(im.is_missing for im in bpy.data.images)
    ed.show(bpy.data.scenes[ed.title(CODE,1)])
    return groups


def swap(path, tmp, sha):
    assert not tmp.exists() and ed.digest(prior(path)) == sha
    os.link(prior(path), tmp)
    os.replace(tmp, path)
    assert ed.digest(path) == sha


def run(code, action):
    assert __debug__ and action in ('trial', 'publish', 'verify', 'restore')
    path, ledger = safe(ed.path(code)), safe(ed.receipt(code))
    doc, old = surface_deck(ed.root, code), ed.digest(ledger)
    b = safe(ledger.with_suffix('.pending'))
    a = safe(ed.root/('.'+code+'-Register.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'register' in doc:
        layer = doc['register']
        assert ed.digest(prior(path)) == layer['parent']
        assert ed.digest(prior(ledger)) == layer['record']
        if action == 'restore':
            assert ed.digest(path) == doc['sha256'] and ed.digest(ledger) == old
            swap(path, a, layer['parent'])
            swap(ledger, b, layer['record'])
            return
        assert action in ('publish', 'verify') and layer['authors'] == film.authors()
        open_scene(path)
        assert inspect(doc) == layer['groups']
        scene_check(code, doc)
        print('Verified register', code, doc['sha256'][:16], flush=True)
        return
    assert action in ('trial', 'publish')
    for p in (path, ledger):
        retain(p)
    open_scene(path)
    scene_check(code,doc)
    expected = inspect(doc,True)
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(a)
            open_scene(a)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        scene_check(code, doc)
        assert inspect(doc) == expected
        assert ed.digest(path) == ed.digest(prior(path)) == doc['sha256']
        assert ed.digest(ledger) == ed.digest(prior(ledger)) == old
        if action == 'trial':
            print('Register trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, groups=expected, authors=film.authors())
        release = dict(doc, register=record, sha256=ed.digest(a))
        with b.open('x', encoding='utf8') as f:
            json.dump(release, f, ensure_ascii=False, indent=1, allow_nan=False)
        assert ed.read(b) == release
        os.replace(a, path)
        try:
            os.replace(b, ledger)
        except BaseException:
            swap(path, a, record['parent'])
            raise
        assert surface_deck(ed.root, code) == release
        print('Issued register', code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__=='__main__':
    action,=ed.args[2:]
    run(CODE,action)
