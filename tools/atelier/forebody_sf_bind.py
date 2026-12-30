"""Fit the ceramic and livery SF-26 arch without moving the cameras or changing UVs."""
from pathlib import Path
import numpy as np
import forebody_front_field as field
import forebody_lip_band as lip
from forebody_fixture_bind import endpoint
from forebody_index import read,digest

HERE=Path(__file__).resolve().parent
MODELS={'SF-26':('Induction',{'5-paint','5-8'})}
STAMP='Induction seat'
BAND='Outside carbon lip'
STOP=25


def title(code):
    return MODELS[code][0]


def label(code):
    return code+'-'+title(code)


def authors():
    return {p:digest(HERE/p) for p in (
        'forebody_sf_bind.py','forebody_sf_pass.py','forebody_front_field.py',
        'forebody_lip_band.py','forebody_fixture_bind.py')}


def jobs(root,plan):
    code=plan['code']
    assert code=='SF-26'
    ids = (194,)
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
    layer=deck['induction']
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

def exterior(m,start):
    f=field.indices(m).reshape(-1,3)
    low=start+(20-10+1)*73
    high=start+(STOP-10+2)*73
    hits=(f.min(1)>=low)&(f.max(1)<high)
    assert hits.sum()==(STOP-20)*144,(int(hits.sum()),start)
    return hits


def trim(obj,start):
    mesh=obj.data
    assert lip.TAG in mesh and BAND not in mesh
    slot=mesh[lip.TAG]
    mask=exterior(mesh,start)
    index=np.empty(len(mesh.polygons),'i')
    mesh.polygons.foreach_get('material_index',index)
    assert not (index[mask]==slot).any() and np.unique(index[mask]).size==1
    mesh[BAND]=len(mesh.materials)
    mesh.materials.append(obj.material_slots[slot].material)
    index[mask]=mesh[BAND]
    mesh.polygons.foreach_set('material_index',index)
    mesh.update()


def apply(scene,rules,replace,cache):
    import bpy
    colour=lip.TAG in scene
    if colour:
        ref,start=lip.identify(scene,'SF-26')
    swaps={}
    for name,r in rules.items():
        old=endpoint(scene,r,False)
        assert STAMP not in old
        key=(old.data,name,colour)
        new=old.copy()
        if key not in cache:
            mesh=field.shape(old.data,r)
            field.attach(new,mesh)
            if colour and name=='5-paint':
                assert old==ref
                trim(new,start)
            cache[key]=mesh
        else:
            oldslots=[(s.link,s.material) for s in old.material_slots]
            new.data=cache[key]
            assert len(new.material_slots)==len(oldslots)+int(colour and name=='5-paint')
            for s,(link,mat) in zip(new.material_slots,oldslots):
                if link=='OBJECT':
                    s.link=link
                    s.material=mat
                assert s.material==mat
        new[STAMP]=name
        assert new.active_material==old.active_material and old not in swaps
        swaps[old]=new
    replace(scene.collection,swaps,'Induction')
    bpy.context.view_layer.update()
    assert not set(swaps).intersection(scene.objects)


def inspect(scene,rules):
    status={}
    for name,r in rules.items():
        ob=endpoint(scene,r,True)
        assert ob[STAMP]==name and ob.visible_get()
        result=field.check(ob,r)
        if name=='5-paint' and lip.TAG in scene:
            old,start=lip.identify(scene,'SF-26')
            assert ob==old
            m=ob.data
            masks=exterior(m,start)
            indices=np.empty(len(m.polygons),'i')
            m.polygons.foreach_get('material_index',indices)
            assert np.array_equal(indices==m[BAND],masks)
            assert ob.material_slots[m[BAND]].material==ob.material_slots[m[lip.TAG]].material
            result['carbon']=int(masks.sum())
            lip.inspect(scene,'SF-26')
        status[name]=result
    return status


def install(scene,root,deck,replace):
    rules=fields(root,deck['induction']['packet'])
    apply(scene,rules,replace,{})
    status=inspect(scene,rules)
    for key,row in status.items():
        expected=deck['induction']['groups']['1'][key]
        assert all(row[k]==expected[k] for k in ('vertices','triangles'))
