"""Fit a matched entry return by face sets. The white model and its normals stay fixed."""
from pathlib import Path
import json
import os
import sys

import bpy

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from forebody_nose_pass import ed,before,safe
from forebody_surface import root, work, read, digest
from forebody_installation import surface_deck
from forebody_fairing_pass import open_scene
from forebody_wall_pass import scene_check
import forebody_lip_band as lip


def prior(path):
    assert '-Surface.' in safe(path).name
    code,suffix=path.name.split('-Surface.')
    assert code in lip.SCHEDULE and suffix in ('json','blend')
    return safe(before/(code+'-BeforeLip.'+suffix))


def retain(path):
    stored=prior(path)
    if not stored.exists():
        os.link(path,stored)
    assert stored.samefile(path)
    return stored


def inspect(code,doc,apply=False):
    cache={}
    rows={}
    for key in '1234':
        sc=bpy.data.scenes[doc['scenes'][key]['name']]
        ed.show(sc)
        if apply:
            lip.fit(sc,code,cache,ed.replace)
        rows[key]=lip.inspect(sc,code)
        assert rows[key]==rows['1']
    assert lip.TAG not in bpy.data.scenes[doc['scenes']['5']['name']]
    return rows


def prepare(code,doc):
    assert 'entryLip' not in doc
    scene_check(code,doc)
    if code=='VF-26':
        assert 'duct' in doc
    groups=inspect(code,doc,True)
    scene_check(code,doc)
    print('Entry',code,groups['1']['painted'],flush=True)
    return groups


def swap(path,tmp,sha):
    assert not tmp.exists() and digest(prior(path))==sha
    os.link(prior(path),tmp)
    os.replace(tmp,path)


def run(code,action):
    assert __debug__ and action in ('trial','publish','verify','restore') and code in lip.SCHEDULE
    path,ledger=safe(ed.path(code)),safe(ed.receipt(code))
    old=digest(ledger)
    doc=read(ledger) if action=='restore' else surface_deck(root,code)
    a=safe(root/('.'+code+'-Lip.pending.blend'))
    b=safe(ledger.with_suffix('.pending'))
    assert not a.exists() and not b.exists()
    if 'entryLip' in doc:
        branch=doc['entryLip']
        assert digest(prior(path))==branch['parent'] and digest(prior(ledger))==branch['record']
        if action=='restore':
            assert digest(path)==doc['sha256'] and digest(ledger)==old
            swap(path,a,branch['parent'])
            swap(ledger,b,branch['record'])
            assert surface_deck(root,code)==read(prior(ledger))
            return
        assert action in ('publish','verify')
        open_scene(path)
        scene_check(code,doc)
        assert inspect(code,doc)==branch['groups']
        print('Verified',code,branch['recipe'][:12],flush=True)
        return
    assert action in ('trial','publish')
    for f in (path,ledger):
        retain(f)
    open_scene(path)
    expected=prepare(code,doc)
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(a)
            open_scene(a)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        scene_check(code,doc)
        assert inspect(code,doc)==expected
        assert digest(path)==digest(prior(path))==doc['sha256']
        assert digest(ledger)==digest(prior(ledger))==old
        if action=='trial':
            print('Round trip',code,flush=True)
            return
        layer=dict(parent=doc['sha256'],record=old,groups=expected,recipe=lip.signature(code))
        release=dict(doc,entryLip=layer,sha256=digest(a))
        with b.open('x',encoding='utf8') as stream:
            json.dump(release,stream,ensure_ascii=False,indent=1,allow_nan=False)
        assert read(b)==release
        os.replace(a,path)
        try:
            os.replace(b,ledger)
            assert surface_deck(root,code)==release
        except BaseException:
            swap(path,a,layer['parent'])
            if digest(ledger)!=old:
                swap(ledger,b,old)
            raise
        print('Released',code,release['sha256'][:16],flush=True)
    finally:
        for temp in (a,b):
            if safe(temp).is_file():
                temp.unlink()


if __name__=='__main__':
    action,*codes=ed.args[2:]
    assert codes
    for code in codes:
        run(code,action)
