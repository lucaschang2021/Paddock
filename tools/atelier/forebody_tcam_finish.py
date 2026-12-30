"""Publish the A526 armature, blended camera ends and optical sleeves together."""
from pathlib import Path
import sys, os, json
import bpy
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))

import forebody_fixture_pass as fixture
from forebody_fixture_pass import ed, before, open_scene, surface_deck, safe, scene_check
import forebody_fixture_bind as mount
import forebody_tcam_band as band

CODE='A526'


def sleeves(packet,install):
    rules=mount.fields(ed.root,packet)
    plates=[]
    for n in range(1,5):
        scene=bpy.data.scenes[ed.title(CODE,n)]
        ed.show(scene)
        plates.append(band.measures(scene,rules,install))
    assert all(x==plates[0] for x in plates[1:]),plates
    return dict(surface=packet['source'],authors=band.authors(),recipe=plates[0])


def check(doc):
    kit=doc['fixture']
    assert kit['authors']==mount.authors()
    assert fixture.inspect(CODE,doc,kit['packet'])==kit['groups']
    assert sleeves(kit['packet'],False)==doc['cameraFinish']
    scene_check(CODE,doc)


def run(action):
    assert action in ('trial','verify','publish') and __debug__
    dest=safe(ed.path(CODE))
    ledger=safe(ed.receipt(CODE))
    old=ed.read(ledger)
    assert ed.digest(dest)==old['sha256']
    if 'cameraFinish' in old:
        assert action in ('verify','publish')
        current=surface_deck(ed.root,CODE)
        open_scene(dest)
        check(current)
        print('Reopened A526',current['sha256'],current['cameraFinish']['recipe'],flush=True)
        return
    assert action in ('publish','trial')
    if 'fixture' in old:
        for p in dest, ledger:
            snap=safe(before/('A526-BeforeCase'+p.suffix))
            assert snap.samefile(p)
        assert old['fixture']['parent']==ed.digest(fixture.prior(dest))
        assert old['fixture']['record']==ed.digest(fixture.prior(ledger))
    else:
        for p in dest, ledger: fixture.retain(p)
    parent=fixture.prior(dest)
    index=fixture.prior(ledger)
    base=ed.read(index)
    assert ed.digest(parent)==base['sha256']
    assert base==dict({k:v for k,v in old.items() if k!='fixture'},sha256=base['sha256'])
    prior=ed.digest(ledger)
    link=safe(ed.root/'.A526-End.link.blend')
    tmp=safe(ed.root/'.A526-End.pending.blend')
    tag=safe(ledger.with_suffix('.pending'))
    for p in (link,tmp,tag):assert not p.exists()
    try:
        os.link(parent,link)
        open_scene(link)
        plan,groups=fixture.prepare(CODE,base)
        ink=sleeves(plan,True)
        layer=dict(parent=base['sha256'],record=ed.digest(index),packet=plan,
                   groups=groups,authors=mount.authors())
        draft=dict(base,fixture=layer,cameraFinish=ink)
        band.validate(draft)
        for _ in range(3):
            ed.relative()
            ed.save_staged(tmp)
            open_scene(tmp)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        check(draft)
        assert old['sha256']==ed.digest(dest) and ed.digest(ledger)==prior
        if action=='trial':
            print('Trial reopened',ink['recipe'],flush=True)
            return
        draft['sha256']=ed.digest(tmp)
        with tag.open('x',encoding='utf8') as f:
            json.dump(draft,f,allow_nan=False,indent=1,ensure_ascii=False)
        assert ed.read(tag)==draft
        prev=before/'A526-BeforeCase.blend' if 'fixture' in old else parent
        old_tag=before/'A526-BeforeCase.json' if 'fixture' in old else index
        assert prev.samefile(dest) and old_tag.samefile(ledger)
        os.replace(tmp,dest)
        try:
            os.replace(tag,ledger)
            assert surface_deck(ed.root,CODE)==draft
        except BaseException:
            os.link(prev,tmp)
            os.replace(tmp,dest)
            if ed.digest(ledger)!=prior:
                os.link(old_tag,tag)
                os.replace(tag,ledger)
            raise
        print('Case fitted',draft['sha256'],ink['recipe'],flush=True)
    finally:
        for p in (link,tmp,tag):
            if safe(p).is_file():p.unlink()


if __name__=='__main__':
    run(ed.args[2])
