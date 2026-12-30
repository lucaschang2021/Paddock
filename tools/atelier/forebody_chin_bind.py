"""Re-seat the compact A526 adjuster and preserve the developed nose graphics."""
from pathlib import Path
import numpy as np

from forebody_index import read,digest

HERE = Path(__file__).resolve().parent
MODELS = {'A526':('Chin',{'0-paint','0-8','0-6'})}
STAMP = 'Terminal surface'


def title(code):
    return MODELS[code][0]


def label(code):
    return code+'-'+title(code)


def authors():
    return {p.name:digest(p) for p in (Path(__file__), HERE/'forebody_chin_pass.py',
                                                     HERE/'forebody_front_field.py',HERE/'forebody_datum_bind.py')}


def jobs(root,plan):
    code=plan['code']
    assert code=='A526'
    ids = (0, 13, 14, 975, 978, 992)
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
    layer=deck['chin']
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
    import bpy
    import forebody_datum_bind as prior
    field=prior.field
    swaps={}
    for name,rule in rules.items():
        old=prior.carrier(scene,rule,False)
        assert old.get(prior.ROLE)==name and STAMP not in old
        obj=old.copy()
        key=(old.data,name)
        if key not in cache:
            mesh=field.shape(old.data,rule)
            for prop in old.data.keys():
                if prop not in mesh:
                    mesh[prop]=old.data[prop]
            if name=='0-paint':
                # The Datum livery reads a rest-position field. Accumulate
                # the incremental shift before re-linking the new geometry.
                original=prior.displacement(old.data)
                warp=original.copy()
                warp[rule['ids']]+=rule['old']-rule['new']
                if prior.PRINT in mesh.attributes:
                    mesh.attributes.remove(mesh.attributes[prior.PRINT])
                prior.insert(mesh,warp)
                error=np.abs((field.coordinates(mesh)+warp)-(field.coordinates(old.data)+original))
                assert float(error.max()) < .0000007
            cache[key]=mesh
        field.attach(obj,cache[key])
        obj[STAMP]=name
        assert old.active_material==obj.active_material and old not in swaps
        assert obj.parent==old.parent and len(obj.modifiers)==len(old.modifiers)
        swaps[old]=obj
    replace(scene.collection,swaps,'A526 terminal seats')
    bpy.context.view_layer.update()
    assert not set(swaps).intersection(scene.objects)


def inspect(scene,rules):
    import forebody_datum_bind as prior
    status={}
    for name,rule in rules.items():
        ob=prior.carrier(scene,rule,True)
        assert ob[STAMP]==name and not ob.library
        r=prior.field.check(ob,rule)
        row=dict(n=r['vertices'],faces=r['triangles'],uv=r['uv'],wiring=r['wiring'],
                 points=prior.field.hasharr(prior.field.coordinates(ob.data)))
        if name=='0-paint':
            assert ob.data.uv_layers.get('Paint')
            row['offsets']=prior.field.hasharr(prior.displacement(ob.data))
        status[name]=row
    return status


def install(scene,root,deck,replace):
    layer=deck['chin']
    rules=fields(root,layer['packet'])
    apply(scene,rules,replace,{})
    expected=layer['groups']['1']
    result=inspect(scene,rules)
    for key,row in result.items():
        # Independent phone lenses may bake a different optical housing
        # into the tail of these meshes. The measured spans must agree.
        for column in ('n','faces','offsets'):
            assert row.get(column)==expected[key].get(column),(scene.name,key,column)
