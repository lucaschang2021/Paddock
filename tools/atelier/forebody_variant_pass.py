"""Install the revised intakes and dividers. Keep a reversible pair of hard links."""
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
import forebody_wall_bind as wall
import forebody_variant_bind as fit


def prior(path):
    assert '-Surface.' in safe(path).name
    code,suffix=path.name.split('-Surface.')
    return safe(before/(code+'-Before'+fit.title(code)+'.'+suffix))


def retain(path):
    stored = prior(path)
    if not stored.exists():
        os.link(path, stored)
    assert stored.samefile(path)
    return stored


def inspect(code, doc, plan, apply=False):
    assert code==plan['code']
    jobs=fit.jobs(ed.root,plan)
    rules=fit.fields(ed.root,plan)
    groups,reuse={},{}
    blank=Path(ed.args[1]).resolve()/'profile'/(fit.label(code)+'Clay.npz')
    if apply:
        assert ed.digest(blank)==plan['white']
    for i in range(1,6):
        sc=bpy.data.scenes[ed.title(code,i)]
        ed.show(sc)
        if i==5:
            result=wall.clay(sc,jobs,[blank],ed,install_now=apply)
        else:
            if apply:
                fit.apply(sc,rules,ed.replace,reuse)
            result=fit.inspect(sc,rules)
            if 'entryLip' in doc:
                assert fit.lip.inspect(sc,code)==doc['entryLip']['groups'][str(i)]
            if code=='SF-26':
                from forebody_satin import inspect as check_film
                assert check_film(sc,code)['painted']==doc['satin']['groups'][str(i)]['painted']
        groups[str(i)]=result
    assert all(groups[k]==groups['1'] for k in '234')
    return groups


def prepare(code,doc):
    assert 'induction' in doc and 'board' in doc and fit.title(code).lower() not in doc
    assert code!='SF-26' or ('vanes' in doc and 'satin' in doc)
    scene_check(code,doc)
    plan=ed.read(Path(ed.args[1]).resolve()/'checks'/(fit.label(code)+'Packet.json'))
    result=inspect(code,doc,plan,True)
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
    a = safe(ed.root/('.'+fit.label(code)+'.pending.blend'))
    assert not a.exists() and not b.exists()
    tag=fit.title(code).lower()
    if tag in doc:
        layer=doc[tag]
        assert ed.digest(prior(path)) == layer['parent']
        assert ed.digest(prior(ledger)) == layer['record']
        if action == 'restore':
            assert ed.digest(path) == doc['sha256'] and ed.digest(ledger) == old
            swap(path, a, layer['parent'])
            swap(ledger, b, layer['record'])
            return
        assert action in ('publish', 'verify') and layer['authors'] == fit.authors()
        open_scene(path)
        assert inspect(code, doc, layer['packet']) == layer['groups']
        scene_check(code, doc)
        print('Verified',tag, code, doc['sha256'][:16], flush=True)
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
            print('Intake trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, packet=plan, groups=expected, authors=fit.authors())
        release = dict(doc, sha256=ed.digest(a), **{tag:record})
        with b.open('x', encoding='utf8') as f:
            json.dump(release, f, ensure_ascii=False, indent=1, allow_nan=False)
        assert ed.read(b) == release
        os.replace(a, path)
        try:
            os.replace(b, ledger)
            assert surface_deck(ed.root, code) == release
        except BaseException:
            swap(path, a, record['parent'])
            if ed.digest(ledger)!=old:
                swap(ledger,b,old)
            raise
        print('Issued',tag, code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    assert codes and all(c in fit.MODELS for c in codes)
    for code in codes:
        run(code, action)
