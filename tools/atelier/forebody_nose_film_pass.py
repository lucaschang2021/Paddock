"""Install a calibrated coating without editing any of the nose control points."""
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
from forebody_front_field import hasharr,coordinates,indices,corner,normal_stamp
from forebody_fairing_pass import open_scene
from forebody_wall_pass import scene_check
import forebody_nose_film as film


def prior(path):
    assert '-Surface.' in safe(path).name
    code,suffix=path.name.split('-Surface.')
    assert code in film.CODES and suffix in ('json','blend')
    return safe(before/(code+'-BeforeNoseFilm.'+suffix))


def retain(path):
    stored=prior(path)
    if not stored.exists():
        os.link(path,stored)
    assert stored.samefile(path)
    return stored


def references(code):
    ref=work.parent/'shared/reference'
    side=read(work/'checks/WheelTrace.json')['cars'][code]
    second=read(work/'checks/Secondary.json')['cars'][code]
    refs={}
    for s in (side,second):
        p=ref/s['file']
        assert digest(p)==s['sha256']
        refs[s['file']]=s['sha256']
    name=film.PHOTOS[code]
    refs[name]=digest(ref/name)
    assert len(refs)==3
    return refs


def state(scene):
    ob=film.panel(scene)
    m=ob.data
    return dict(vertices=hasharr(coordinates(m)),indices=hasharr(indices(m)),
                normals=hasharr(corner(m)),uv=normal_stamp(m),
                slots=len(ob.material_slots),triangles=len(m.polygons),objects=len(scene.objects))


def inspect(code,doc,apply=False):
    result={}
    groups={}
    cache={}
    for key in '1234':
        sc=bpy.data.scenes[doc['scenes'][key]['name']]
        ed.show(sc)
        score=state(sc)
        if apply:
            film.install(sc,code,cache)
        result[key]=state(sc)
        assert result[key]==score
        groups[key]=film.inspect(sc,code)
        assert groups[key]==groups['1']
    assert film.TAG not in bpy.data.scenes[doc['scenes']['5']['name']]
    return result,groups


def prepare(code,doc):
    assert 'noseFilm' not in doc
    scene_check(code,doc)
    states,groups=inspect(code,doc,True)
    scene_check(code,doc)
    print('Materials',code,groups['1'],flush=True)
    return states,groups


def swap(path,tmp,sha):
    assert not tmp.exists() and digest(prior(path))==sha
    os.link(prior(path),tmp)
    os.replace(tmp,path)


def run(code,action):
    assert __debug__ and action in ('trial','publish','verify','restore') and code in film.CODES
    path,ledger=safe(ed.path(code)),safe(ed.receipt(code))
    old=digest(ledger)
    doc=read(ledger) if action=='restore' else surface_deck(root,code)
    a=safe(root/('.'+code+'-NoseFilm.pending.blend'))
    b=safe(ledger.with_suffix('.pending'))
    assert not a.exists() and not b.exists()
    if 'noseFilm' in doc:
        branch=doc['noseFilm']
        assert digest(prior(path))==branch['parent'] and digest(prior(ledger))==branch['record']
        if action=='restore':
            assert digest(path)==doc['sha256'] and digest(ledger)==old
            swap(path,a,branch['parent'])
            swap(ledger,b,branch['record'])
            assert surface_deck(root,code)==read(prior(ledger))
            return
        assert action in ('publish','verify') and branch['references']==references(code)
        open_scene(path)
        scene_check(code,doc)
        assert inspect(code,doc)==(branch['locked'],branch['groups'])
        print('Verified',code,branch['film'][:12],flush=True)
        return
    assert action in ('trial','publish')
    for f in (path,ledger):
        retain(f)
    provenance=references(code)
    open_scene(path)
    locked,expected=prepare(code,doc)
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(a)
            open_scene(a)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        scene_check(code,doc)
        assert inspect(code,doc)==(locked,expected)
        assert digest(path)==digest(prior(path))==doc['sha256']
        assert digest(ledger)==digest(prior(ledger))==old
        if action=='trial':
            print('Round trip',code,flush=True)
            return
        layer=dict(parent=doc['sha256'],record=old,groups=expected,locked=locked,
                   inputs=film.inputs(),references=provenance,film=film.signature(code))
        release=dict(doc,noseFilm=layer,sha256=digest(a))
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
