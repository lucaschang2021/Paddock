"""Attach the R26 side bracket above the camera edits."""
from pathlib import Path
from forebody_index import read,digest
from forebody_fixture_bind import apply as geometry,inspect as topology
from forebody_pickup_finish import surface

HERE=Path(__file__).resolve().parent
MODELS={'R26':('Pickup',{'5-0'})}


def title(code):
    return MODELS[code][0]


def label(code):
    return code+'-'+title(code)


def authors():
    return {p.name:digest(p) for p in (Path(__file__), HERE/'forebody_pickup_pass.py',
                                                     HERE/'forebody_pickup_finish.py',HERE/'forebody_fixture_bind.py')}


def jobs(root,plan):
    code=plan['code']
    assert code=='R26'
    from forebody_pickup import IDS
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
    layer=deck['pickup']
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


def apply(scene,rules,replace,cache):
    geometry(scene,rules,replace,cache)
    surface(scene,rules,cache)


def inspect(scene,rules):
    report=topology(scene,rules)
    report['5-0']['brush']=surface(scene,rules)
    return report


def install(scene,root,deck,replace):
    layer=deck['pickup']
    rules=fields(root,layer['packet'])
    apply(scene,rules,replace,{})
    assert inspect(scene,rules)==layer['groups']['1']
