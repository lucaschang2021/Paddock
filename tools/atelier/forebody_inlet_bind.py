"""Fit paired intake shells and their local hardware to the registered material islands.

Keep checksum validation usable in a standard Python process. Load all
Blender-specific modules lazily when applying the actual vertex changes.
"""
from pathlib import Path
from forebody_index import read, digest

CODES = ('VF-26','RB22')
TAG = 'Radiator return'
HERE = Path(__file__).resolve().parent


def authors():
    return {p.name:digest(p) for p in (Path(__file__), HERE/'forebody_inlet_pass.py')}


def validate(root, plan):
    code=plan['code']
    assert code in CODES
    path = root/'Checks'/(code+'-Inlet.json')
    doc = read(path)
    assert doc['code']==code and plan['checks']==digest(path)
    assert doc['sha256']==plan['source']==digest(root/(code+'-Inlet.step'))
    assert plan['patch']==digest(root/(code+'-InletPatch.npz'))
    for ledger in (doc, plan):
        for name, sha in ledger['authors'].items():
            assert Path(name).name==name and digest(HERE/name)==sha, name
    if code=='VF-26':
        assert [q['id'] for q in doc['items']]==[726,807]
    else:
        assert [q['id'] for q in doc['items'] if q['group'] in (3,4) and q['material']==2]==[725,789]
        assert len(doc['items'])==78
    return doc['items']


def verify(root, deck):
    layer=deck['inlet']
    assert layer['authors']==authors()
    groups=layer['groups']
    assert set(groups)==set('12345') and all(groups[k]==groups['1'] for k in '234')
    assert deck['code']==layer['packet']['code']
    jobs=validate(root,layer['packet'])
    assert len(groups['1'])==(6 if deck['code']=='VF-26' else 10)
    assert set(groups['5'])=={str(q['id']) for q in jobs}


def fields(root, plan):
    import numpy as np
    signature=plan['patch']
    path=root/(plan['code']+'-InletPatch.npz')
    assert not path.is_symlink() and digest(path)==signature
    rules={}
    with np.load(path,allow_pickle=False) as z:
        for k in z.files:
            name,col=k.split('_')
            slot=rules.setdefault(name,dict(digest=signature,key=name,name=name))
            slot[col]=z[k].tolist() if col=='dims' else z[k]
    kinds=('paint','0','8') if plan['code']=='VF-26' else ('paint','0','8','6','7')
    assert set(rules)=={g+'-'+m for g in '34' for m in kinds}
    return rules


def endpoint(scene, rule, after):
    import numpy as np
    import forebody_front_field as field
    target=rule['new' if after else 'old']
    ids=rule['ids']
    matches=[]
    for obj in scene.objects:
        if obj.type!='MESH' or obj.hide_render or not obj.name.startswith('Sidepod '):
            continue
        if len(obj.data.vertices)>ids[-1] and np.max(abs(field.coordinates(obj.data)[ids]-target))<.00000042:
            matches.append(obj)
    if len(matches)!=1:
        raise ValueError((scene.name,rule['name'],rule['dims'],len(matches),
                          [(o.name,len(o.data.vertices)) for o in scene.objects
                           if o.type=='MESH' and o.name.startswith('Sidepod ')][:18]))
    return matches[0]


def apply(scene, rules, replace, cache):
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
        assert old.active_material==obj.active_material and obj.parent==old.parent and old not in swaps
        swaps[old]=obj
    replace(scene.collection,swaps,'Inlet lips')
    bpy.context.view_layer.update()
    assert not set(swaps).intersection(scene.objects)


def inspect(scene, rules):
    import forebody_front_field as field
    summary={}
    for name,rule in rules.items():
        ob=endpoint(scene,rule,True)
        assert not ob.library and ob[TAG]==name
        r=field.check(ob,rule)
        summary[name]=dict(n=r['vertices'],faces=r['triangles'],uv=r['uv'],
                           wiring=r['wiring'],fingerprint=field.hasharr(field.coordinates(ob.data)))
    return summary


def install(scene, root, deck, replace):
    layer=deck['inlet']
    rules=fields(root,layer['packet'])
    apply(scene,rules,replace,{})
    assert inspect(scene,rules)==layer['groups']['1']
