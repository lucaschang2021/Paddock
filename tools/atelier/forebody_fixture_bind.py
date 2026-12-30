"""Attach STEP-correlated fixtures without changing the UV layout."""
from pathlib import Path
from forebody_index import read,digest

HERE=Path(__file__).resolve().parent
TAG='Fitted detail'
MODELS={'A526':('Tower',{'5-'+m for m in ('paint','0','8','6','7','23')}),
        'VCARB-03':('Struts',{'1-0'})}


def title(code):
    return MODELS[code][0]


def label(code):
    return code+'-'+title(code)


def authors():
    return {p.name:digest(p) for p in (Path(__file__), HERE/'forebody_fixture_pass.py')}


def jobs(root,plan):
    code=plan['code']
    if code=='A526':
        from forebody_tcam import IDS
    else:
        assert code=='VCARB-03'
        from forebody_vcarb_arch import LEGS as IDS
    rec=root/'Checks'/(label(code)+'.json')
    doc=read(rec)
    assert doc['code']==code and digest(rec)==plan['checks']
    assert doc['sha256']==plan['source']==digest(root/(label(code)+'.step'))
    assert plan['patch']==digest(root/(label(plan['code'])+'Patch.npz'))
    assert [q['id'] for q in doc['items']]==[683+i for i in IDS]
    for ledger in (doc,plan):
        for name,h in ledger['authors'].items():
            assert Path(name).name==name and digest(HERE/name)==h,name
    return doc['items']


def validate(root,deck):
    layer=deck['fixture']
    assert layer['authors']==authors() and layer['packet']['code']==deck['code']
    groups=layer['groups']
    assert set(groups)==set('12345') and all(groups[k]==groups['1'] for k in '234')
    assert set(groups['1'])==MODELS[deck['code']][1]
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
    assert set(rules)==MODELS[plan['code']][1]
    return rules


def endpoint(scene,rule,after):
    import forebody_front_field as field
    point=rule['new' if after else 'old']
    ids=rule['ids']
    choices=[]
    for ob in scene.objects:
        if ob.type!='MESH' or ob.hide_render or len(ob.data.vertices)<=ids[-1]:
            continue
        first=ob.data.vertices[int(ids[0])].co
        if max(abs(first[i]-point[0,i]) for i in range(3))>=.00000042:
            continue
        if abs(field.coordinates(ob.data)[ids]-point).max()<.00000042:
            choices.append(ob)
    assert len(choices)==1,(scene.name,rule['name'],rule['dims'],[o.name for o in choices])
    return choices[0]


def apply(scene,rules,replace,cache):
    import bpy
    import forebody_front_field as field
    swaps={}
    for name,rule in rules.items():
        old=endpoint(scene,rule,False)
        obj=old.copy()
        key=(old.data,name)
        if key not in cache:
            cache[key]=field.shape(old.data,rule)
        field.attach(obj,cache[key])
        obj[TAG]=name
        assert old.active_material==obj.active_material and old not in swaps
        swaps[old]=obj
    replace(scene.collection,swaps,'Fitted detail')
    bpy.context.view_layer.update()
    assert not set(swaps).intersection(scene.objects)


def inspect(scene,rules):
    import forebody_front_field as field
    summary={}
    for name,rule in rules.items():
        ob=endpoint(scene,rule,True)
        assert not ob.library and ob[TAG]==name
        r=field.check(ob,rule)
        summary[name]=dict(n=r['vertices'],faces=r['triangles'],uv=r['uv'],
                           wiring=r['wiring'],fingerprint=field.hasharr(field.coordinates(ob.data)))
    return summary


def install(scene,root,deck,replace):
    layer=deck['fixture']
    rules=fields(root,layer['packet'])
    apply(scene,rules,replace,{})
    assert inspect(scene,rules)==layer['groups']['1']
