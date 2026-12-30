"""Install the two internal VF-26 inlet blades after re-profiling the lip. Use a reversible NTFS snapshot pair."""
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
import forebody_throat_bind as fit


def prior(path):
    assert '-Surface.' in safe(path).name
    return safe(before/path.name.replace('-Surface.', '-BeforeDuct.'))


def retain(path):
    stored = prior(path)
    if not stored.exists():
        os.link(path, stored)
    assert stored.samefile(path)
    return stored


def inspect(code,doc,plan,apply=False):
    assert code==fit.CODE==doc['code']
    bank=fit.load(ed.root,'Duct')
    assert bank['plan']==plan
    move=ed.read(ed.register(code))['shift']
    groups,cache={},{}
    for i in range(1,6):
        sc=bpy.data.scenes[ed.title(code,i)]
        ed.show(sc)
        shift=move if i==5 else None
        if apply:
            fit.apply(sc,bank,ed.replace,cache,shift,ed)
        groups[str(i)]=fit.inspect(sc,bank,shift,ed)
        print(plan['tag'],i,len(sc.objects),flush=True)
    assert all(groups[k]==groups['1'] for k in '234')
    return groups


def prepare(code,doc):
    assert 'duct' not in doc and 'inlet' in doc
    scene_check(code,doc)
    plan=fit.chart(ed.root,'Duct')
    grouped=inspect(code,doc,plan,True)
    for i in doc['scenes'].values():
        i['objects']+=2
    scene_check(code,doc)
    return plan,grouped


def swap(path, tmp, sha):
    assert not tmp.exists() and ed.digest(prior(path)) == sha
    os.link(prior(path), tmp)
    os.replace(tmp, path)
    assert ed.digest(path) == sha


def run(code, action):
    assert __debug__ and action in ('trial', 'publish', 'verify', 'restore')
    path, ledger = safe(ed.path(code)), safe(ed.receipt(code))
    doc=ed.read(ledger) if action=='restore' else surface_deck(ed.root,code)
    old=ed.digest(ledger)
    b = safe(ledger.with_suffix('.pending'))
    a = safe(ed.root/('.'+code+'-Duct.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'duct' in doc:
        layer = doc['duct']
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
        print('Verified duct', code, doc['sha256'][:16], flush=True)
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
            print('Duct trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, packet=plan, groups=expected, authors=fit.authors())
        release = dict(doc, duct=record, sha256=ed.digest(a))
        with b.open('x', encoding='utf8') as f:
            json.dump(release, f, ensure_ascii=False, indent=1, allow_nan=False)
        assert ed.read(b) == release
        os.replace(a, path)
        try:
            os.replace(b, ledger)
            assert surface_deck(ed.root,code)==release
        except BaseException:
            swap(path, a, record['parent'])
            if ed.digest(ledger)!=old:
                swap(ledger,b,record['record'])
            raise
        print('Issued duct', code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    assert len(codes) == 1 and codes[0]==fit.CODE
    for code in codes:
        run(code, action)
