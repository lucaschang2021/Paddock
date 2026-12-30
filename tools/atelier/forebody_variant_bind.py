"""Fit the ceramic and livery intakes without moving the cameras or changing UVs."""
from pathlib import Path
import forebody_front_field as field
import forebody_lip_band as lip
from forebody_fixture_bind import endpoint
from forebody_index import read,digest

HERE=Path(__file__).resolve().parent
MODELS={'SF-26':(194,251,253),'VCARB-03':(196,254,255)}
SLOTS={'SF-26':{'5-0'},'VCARB-03':{'5-paint','5-8','5-0'}}
STAMP='Lower attachments'


def title(code):
    return {'SF-26':'Span','VCARB-03':'Radius'}[code]


def label(code):
    return code+'-'+title(code)


def authors():
    return {p:digest(HERE/p) for p in (
        'forebody_variant_bind.py','forebody_variant_pass.py','forebody_front_field.py',
        'forebody_lip_band.py','forebody_fixture_bind.py')}


def jobs(root,plan):
    code=plan['code']
    ids = MODELS[code]
    rec=root/'Checks'/(label(code)+'.json')
    doc=read(rec)
    assert doc['code']==code and digest(rec)==plan['checks']
    assert doc['sha256']==plan['source']==digest(root/(label(code)+'.step'))
    assert plan['patch']==digest(root/(label(plan['code'])+'Patch.npz'))
    assert [q['id'] for q in doc['items']]==[683+i for i in ids]
    for ledger in (doc,plan):
        for name,h in ledger['authors'].items():
            assert Path(name).name==name and digest(HERE/name)==h,name
    return doc['items']


def validate(root,deck):
    layer=deck[title(deck['code']).lower()]
    assert layer['authors']==authors() and layer['packet']['code']==deck['code']
    groups=layer['groups']
    assert set(groups)==set('12345') and all(groups[k]==groups['1'] for k in '234')
    assert set(groups['1'])==SLOTS[deck['code']]
    assert set(groups['5'])=={str(q['id']) for q in jobs(root,layer['packet'])}


def fields(root,plan):
    import numpy as np
    path=root/(label(plan['code'])+'Patch.npz')
    signature=plan['patch']
    assert not path.is_symlink() and digest(path)==signature
    rules={}
    with np.load(path,allow_pickle=False) as z:
        for k in z.files:
            name,col=k.split('_')
            slot=rules.setdefault(name,dict(digest=signature,key=name,name=name))
            slot[col]=z[k].tolist() if col=='dims' else z[k]
    assert set(rules)==SLOTS[plan['code']]
    return rules


def apply(scene,rules,replace,cache):
    import bpy
    swaps={}
    for name,r in rules.items():
        old=endpoint(scene,r,False)
        assert STAMP not in old
        new=old.copy()
        key=(old.data,name)
        if key not in cache:
            mesh=field.shape(old.data,r)
            for prop in old.data.keys():
                if prop not in mesh:
                    mesh[prop]=old.data[prop]
            cache[key]=mesh
        field.attach(new,cache[key])
        new[STAMP]=name
        # End-cap topology may move; material ownership must not.
        assert len(old.material_slots)==len(new.material_slots)
        assert all(a.material==b.material for a,b in zip(old.material_slots,new.material_slots,strict=True))
        assert new.active_material==old.active_material and old not in swaps
        assert new.parent==old.parent and len(new.modifiers)==len(old.modifiers)
        swaps[old]=new
    replace(scene.collection,swaps,'Side tooling')
    bpy.context.view_layer.update()
    assert not set(swaps).intersection(scene.objects)


def inspect(scene,rules):
    status={}
    for name,r in rules.items():
        ob=endpoint(scene,r,True)
        assert ob[STAMP]==name and ob.visible_get()
        status[name]=field.check(ob,r)
    return status


def install(scene,root,deck,replace):
    rules=fields(root,deck[title(deck['code']).lower()]['packet'])
    apply(scene,rules,replace,{})
    status=inspect(scene,rules)
    if lip.TAG in scene:
        assert lip.inspect(scene,deck['code'])==deck['entryLip']['groups']['1']
    for key,row in status.items():
        expected=deck[title(deck['code']).lower()]['groups']['1'][key]
        assert all(row[k]==expected[k] for k in ('vertices','triangles'))
