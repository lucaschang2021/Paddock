"""Register local sponsor finishes without editing links, meshes or clay.

Run from Blender after retaining the signed Surface pair in v1_baseline/SideMarks.
Only the changed, already-local shader groups may be exchanged. Compare geometry,
reopen the staged file, verify its materials and publish via same-volume renames.
"""
import sys
from pathlib import Path
import json
import os
from hashlib import sha256

import bpy
import numpy as np

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from forebody_nose_pass import ed, before, safe
from forebody_fairing_pass import open_scene
from forebody_wall_pass import scene_check
from forebody_installation import surface_deck
from forebody_enamel import TARGET
import forebody_rb_register as rb
import forebody_silver_paint as mb
import forebody_crown as crown

BASE=before/'SideMarks'
LAYERS={'RB22':('register',rb),'W17':('silver',mb),
        **{code: ('crown', crown) for code in crown.DIES}}


def baseline(path):
    assert not BASE.is_symlink() and BASE.resolve()==BASE
    saved=BASE/path.name
    assert saved.is_file() and not saved.is_symlink()
    item=ed.read(BASE/'snapshot.json')[path.name]
    assert path==Path(item['path']) and item['sha256']==ed.digest(saved)
    return saved


def surfaces(code):
    """All local positions, polygon boundaries, loop indices, UVs and transforms."""
    result={}
    objects={o for sc in bpy.data.scenes if not sc.library for o in sc.objects
             if not o.library and o.type=='MESH'}
    meshes = {o.data for o in objects if not o.data.library}
    if code in crown.DIES:
        # The removable insert starts linked. Preserve its identity across
        # object-local slot overrides and include it on both sides of the test.
        for i in range(1, 5):
            sc = bpy.data.scenes[ed.title(code, i)]
            ob, seat = crown.cowling(sc, code)
            objects.discard(ob)
            meshes.add(ob.data)
            key = 'insert/'+sc.name
            stamp = sha256(ob.data.name.encode())
            stamp.update(np.ascontiguousarray(ob.matrix_basis, dtype=np.float32))
            stamp.update(bytes([seat]))
            result[key] = stamp.hexdigest()
    for m in meshes:
        stamp=sha256()
        buffers=[(m.vertices,'co',3,np.float32),(m.loops,'vertex_index',1,np.int32),
                 (m.polygons,'loop_total',1,np.int32),(m.polygons,'material_index',1,np.int32)]
        buffers.extend((uv.data,'uv',2,np.float32) for uv in m.uv_layers)
        for seq,field,dim,t in buffers:
            array=np.empty(len(seq)*dim,dtype=t)
            seq.foreach_get(field,array)
            stamp.update(array)
        result['mesh/'+m.name]=stamp.hexdigest()
    for ob in objects:
        stamp=sha256(ob.data.name.encode())
        stamp.update(np.ascontiguousarray(ob.matrix_basis,dtype=np.float32))
        result['object/'+ob.name]=stamp.hexdigest()
    return result


def signature(result):
    return sha256(json.dumps(result,sort_keys=True).encode()).hexdigest()


def revise(code,doc,prior):
    layer,paint=LAYERS[code]
    if paint is crown:
        assert layer not in prior and layer not in doc
        cache = {}
        groups = {}
        for i in range(1, 5):
            scene = bpy.data.scenes[ed.title(code, i)]
            groups[str(i)] = paint.apply(scene, code, cache, ed.replace)
        doc[layer] = dict(authors=paint.authors(), groups=groups)
        paint.validate(doc)
        return
    name=Path(paint.__file__).name
    sheet=doc[layer]
    assert sheet['authors'][name]==prior[layer]['authors'][name]
    for filename,expected in sheet['authors'].items():
        if filename!=name:
            assert ed.digest(ed.tree/filename)==expected,filename
    old=sheet['packet']['source'] if code=='W17' else sheet['authors'][name]
    sheet['authors'][name]=ed.digest(ed.tree/name)
    version=paint.identity() if code=='W17' else sheet['authors'][name]
    if code=='W17':
        sheet['packet']['source']=version
    groups,stock={},{}
    for index in range(1,5):
        sc=bpy.data.scenes[ed.title(code,index)]
        assert sc[paint.TAG]==old
        materials={o.active_material for o in sc.objects if 'Original finish' in o
                   and paint.TAG in o.active_material}
        assert materials
        for mat in materials:
            assert not mat.library
            if mat[paint.TAG]==version:
                continue
            q,=[n for n in mat.node_tree.nodes if n.label==paint.TAG]
            assert mat[paint.TAG]==q.node_tree['Application']==old
            key=mat['Finish']
            if key not in groups:
                groups[key]=paint.Transfer(code,key).g if code=='W17' else paint.graph()
            if code=='RB22':
                paint.release_session(mat.node_tree)
            elif key=='Cover':
                # The secondary mirror shader also used colour from this atlas.
                # Retire the obsolete lettering before either BSDF receives it.
                node,=[n for n in mat.node_tree.nodes if n.label=='Registered unprinted stock']
                if key not in stock:
                    stock[key]=paint.Substrate(key).g
                node.node_tree=stock[key]
            q.node_tree=groups[key]
            assert all(q.inputs[k].is_linked and q.outputs[k].is_linked for k in TARGET)
            mat[paint.TAG]=version
        sc[paint.TAG]=version
    assert paint.TAG not in bpy.data.scenes[ed.title(code,5)]
    assert set(groups)==({'Shoulder','Cover'} if code=='W17' else {'Shoulder'})
    for g in list(bpy.data.node_groups):
        if not g.library and not g.users and g.get('Application')==old:
            bpy.data.node_groups.remove(g)


def examine(code,doc,geometry):
    scene_check(code,doc)
    actual=surfaces(code)
    if isinstance(geometry,dict):
        different=[k for k in actual.keys()|geometry.keys() if actual.get(k)!=geometry.get(k)]
        assert not different,(len(geometry),len(actual),len(different),different[:8])
    else:
        assert signature(actual)==geometry
    layer,paint=LAYERS[code]
    for i in range(1,5):
        sc=bpy.data.scenes[ed.title(code,i)]
        if paint is crown:
            result = paint.inspect(sc, code)
        else:
            result=paint.check(sc,code) if code=='W17' else paint.inspect(sc)
        assert result==doc[layer]['groups'][str(i)]
    assert paint.TAG not in bpy.data.scenes[ed.title(code,5)]
    assert not any(x.is_missing for x in (*bpy.data.images,*bpy.data.libraries))
    ed.show(bpy.data.scenes[ed.title(code,1)])


def run(code,mode):
    assert __debug__ and code in LAYERS and mode in ('verify','publish','trial','restore')
    path,ledger=safe(ed.path(code)),safe(ed.receipt(code))
    original=baseline(path)
    record=baseline(ledger)
    old=ed.read(record)
    assert ed.digest(original)==old['sha256']
    a=safe(path.with_name('.'+code+'-SideMarks.pending.blend'))
    b=safe(ledger.with_suffix('.pending'))
    assert not a.exists() and not b.exists()
    current=ed.read(ledger)
    assert ed.digest(path)==current['sha256']
    if mode=='verify':
        doc=surface_deck(ed.root,code)
        open_scene(path)
        examine(code,doc,doc['sideMarks']['geometry'])
        print('Verified registration',code,doc['sha256'],flush=True)
        return
    if mode=='restore':
        assert current['sideMarks']['parent']==old['sha256']
        assert current['sideMarks']['record']==ed.digest(record)
        os.link(original,a)
        os.link(record,b)
        os.replace(a,path)
        os.replace(b,ledger)
        return
    assert current==old and ed.digest(ledger)==ed.digest(record)
    open_scene(path)
    scene_check(code,current)
    geom=surfaces(code)
    revise(code,current,old)
    current['sideMarks']=dict(parent=old['sha256'],record=ed.digest(record),geometry=signature(geom),
                              author=ed.digest(Path(__file__)))
    try:
        ed.relative()
        ed.save_staged(a)
        open_scene(a)
        examine(code,current,geom)
        assert ed.digest(path)==ed.digest(original) and ed.digest(ledger)==ed.digest(record)
        current['sha256']=ed.digest(a)
        print('Reopened',code,signature(geom),current['sha256'],flush=True)
        if mode=='trial':
            return
        with b.open('x',encoding='utf8') as handle:
            json.dump(current,handle,ensure_ascii=False,indent=1,allow_nan=False)
        assert ed.read(b)==current
        os.replace(a,path)
        try:
            os.replace(b,ledger)
            assert surface_deck(ed.root,code)==current
        except BaseException:
            os.link(original,a)
            os.replace(a,path)
            if ed.digest(ledger)!=ed.digest(record):
                assert not b.exists()
                os.link(record,b)
                os.replace(b,ledger)
            raise
        print('Published registration',code,current['sha256'],flush=True)
    finally:
        for p in a,b:
            if safe(p).is_file():
                p.unlink()


if __name__=='__main__':
    action,*cars=ed.args[2:]
    assert cars
    for car in cars:
        run(car,action)
