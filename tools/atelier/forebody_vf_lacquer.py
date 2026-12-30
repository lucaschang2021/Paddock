"""Fit the VF-26 and RB22 shoulder transfers to their four painted scenes.

Restore uses the original pair of NTFS links. The original and every
sibling stay readable while the new layer is saved and reopened.
"""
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
from forebody_vf_pass import inspect as installed
def finish(code):
    if code == 'VF-26':
        import forebody_vf_paint as fit
    elif code == 'RB22':
        import forebody_rb_paint as fit
    else:
        raise KeyError(code)
    return fit


def authors(code):
    modules = ('forebody_vf_lacquer.py',Path(finish(code).__file__).name,'forebody_enamel.py')
    if code == 'VF-26':
        modules += ('forebody_vf_pass.py',)
    return {q: ed.digest(ed.tree/q) for q in modules}


def prior(path):
    assert '-Surface.' in safe(path).name
    return safe(before/path.name.replace('-Surface.', '-BeforeKeyline.'))


def retain(path):
    stored = prior(path)
    if not stored.exists():
        os.link(path, stored)
    assert stored.samefile(path)
    return stored


def inspect(code, doc, plan, apply=False):
    fit = finish(code)
    assert plan == dict(code=code, film=fit.identity())
    groups, reuse = {}, {}
    for i in range(1,6):
        sc = bpy.data.scenes[ed.title(code,i)]
        ed.show(sc)
        if i == 5:
            assert fit.TAG not in sc
            continue
        groups[str(i)] = fit.apply(sc,code,reuse) if apply else fit.inspect(sc,code)
    if code == 'VF-26':
        hardware = doc['apron']
        assert installed(code,doc,hardware['packet']) == hardware['groups']
    assert not any(im.is_missing for im in bpy.data.images)
    ed.show(bpy.data.scenes[ed.title(code,1)])
    return groups


def prepare(code,doc):
    assert 'keyline' not in doc and ('apron' if code == 'VF-26' else 'board') in doc
    fit = finish(code)
    scene_check(code,doc)
    plan = dict(code=code, film=fit.identity())
    result = inspect(code,doc,plan,True)
    scene_check(code,doc)
    return plan,result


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
    a = safe(ed.root/('.'+code+'-Keyline.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'keyline' in doc:
        layer = doc['keyline']
        assert ed.digest(prior(path)) == layer['parent']
        assert ed.digest(prior(ledger)) == layer['record']
        if action == 'restore':
            assert ed.digest(path) == doc['sha256'] and ed.digest(ledger) == old
            swap(path, a, layer['parent'])
            swap(ledger, b, layer['record'])
            return
        assert action in ('publish', 'verify') and layer['authors'] == authors(code)
        open_scene(path)
        assert inspect(code, doc, layer['packet']) == layer['groups']
        scene_check(code, doc)
        print('Verified keyline', code, doc['sha256'][:16], flush=True)
        return
    assert action in ('trial', 'publish')
    for p in (path, ledger):
        retain(p)
    open_scene(path)
    plan, expected = prepare(code, doc)
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(a)
            open_scene(a)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        scene_check(code, doc)
        assert inspect(code, doc, plan) == expected
        assert ed.digest(path) == ed.digest(prior(path)) == doc['sha256']
        assert ed.digest(ledger) == ed.digest(prior(ledger)) == old
        if action == 'trial':
            print('Keyline trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, film=finish(code).identity(), packet=plan, groups=expected, authors=authors(code))
        release = dict(doc, keyline=record, sha256=ed.digest(a))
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
        print('Issued keyline', code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    assert len(codes) == 1 and codes[0] in ('VF-26','RB22')
    for code in codes:
        run(code, action)
