"""Restore the R26 Bahrain geometry attributes lost in two display copies.

The removable film and the alternate mould live in the original linked
angle master. Require identical vertex positions, loop order and corner
ownership before using these addresses. Never revive the earlier material
assignments, and never edit the donor meshes or write back to that file.
"""
import json
from pathlib import Path
import numpy as np
import bpy
from track_r26_kit import SWITCH,POINT,NORMAL
from forebody_front_field import coordinates,indices,digest
FLAG='Bahrain recovery'
MORPH='R26 • Bahrain'


def donor(root):return root.parent/'Track/Studio/R26-angle.blend'


def members(sc):
    return [o for o in sc.objects if o.type=='MESH'and not o.hide_render and MORPH in o.modifiers]


def attr(m,k):
    a=m.attributes[k]
    assert a.data_type=='FLOAT_VECTOR'and a.domain=='POINT'
    v=np.empty((len(m.vertices),3),'f')
    a.data.foreach_get('vector',v.ravel())
    assert np.isfinite(v).all()
    return v


def film(m):
    a=m.uv_layers['Paint']
    uv=np.empty((len(m.loops),2),'f')
    a.data.foreach_get('uv',uv.ravel())
    return uv


def library(root,missing):
    # The angle scene may only have brought in six out of ten blocks.
    ready={}
    source=donor(root)
    names={obj.data.name for obj in missing}
    assert len(names)==len(missing)==4
    with bpy.data.libraries.load(str(source),link=True,relative=False)as(data,dst):
        assert names<=set(data.meshes),(names,data.meshes[:12])
        dst.meshes=sorted(names)
    for m in dst.meshes:
        assert m.library and Path(bpy.path.abspath(m.library.filepath)).resolve()==source.resolve()
        assert all(k in m.attributes for k in (POINT,NORMAL))
        ready[m.name]=m
    return ready


def retarget(q,sc):
    drivers=q.animation_data.drivers
    count=0
    for f in drivers:
        if MORPH not in f.data_path:continue
        drv=f.driver
        for v in drv.variables:
            t=v.targets[0]
            assert t.id_type=='SCENE' and t.data_path=='["'+SWITCH+'"]'
            t.id=sc
            count+=1
    assert count==2,(q.name,count)


def prepare(sc,root,replace):
    objects=members(sc)
    assert len(objects)==10 and FLAG not in sc
    missing=[o for o in objects if POINT not in o.data.attributes]
    ready=library(root,missing)
    placed={};changed=[]
    sc[SWITCH]=True
    sc.id_properties_ui(SWITCH).update(default=True,description='Bahrain clamshells and matching fasteners')
    for old in objects:
        q=old.copy()
        if old in missing:
            src=ready[old.data.name];ref=old.data
            assert np.array_equal(coordinates(src),coordinates(ref))
            assert np.array_equal(indices(src),indices(ref))
            assert not any(k in ref.attributes for k in (POINT,NORMAL))
            m=q.data=ref.copy()
            for k in (POINT,NORMAL):
                a=m.attributes.new(k,'FLOAT_VECTOR','POINT')
                a.data.foreach_set('vector',attr(src,k).ravel())
            moves=np.linalg.norm(coordinates(m)-attr(m,POINT),axis=1)
            assert np.allclose(np.linalg.norm(attr(m,NORMAL),axis=1),1,atol=.00003)
            num=int((moves>1.e-7).sum())
            assert num>0 and moves.max()<.18
            transfers=0
            if ref.uv_layers:
                f=indices(ref).ravel()
                band=(f>=11*73)&(f<(11+122)*73)
                before=film(ref);target=film(src)
                transfers=int(np.unique(f[band & np.any(before!=target,axis=1)]).size)
                assert transfers<=int(old['R26 transfer vertices'])
                before[band]=target[band]
                m.uv_layers['Paint'].data.foreach_set('uv',before.ravel())
            m.update()
            assert not m.validate(clean_customdata=False)
            changed.append(dict(mesh=ref.name,vertices=len(m.vertices),moved=num,
                                amplitudeMm=round(float(moves.max()*1000),5),film=transfers))
        retarget(q,sc)
        placed[old]=q
    replace(sc.collection,placed,'Bahrain')
    bpy.context.view_layer.update()
    assert all(q in set(sc.objects)for q in placed.values())
    result=dict(donor=digest(donor(root)),meshes=changed,panels=len(objects))
    # Check ON and OFF on the isolated copy before any machining.
    for state in (False,True):
        switch(sc,state)
        for ob in members(sc):
            own=ob.data
            geom=ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            expected=attr(own,POINT)if state else coordinates(own)
            assert np.max(abs(expected-coordinates(geom)))<1.e-6,ob.name
    sc[FLAG]=json.dumps(result,sort_keys=True)
    print('Clamshells',changed,flush=True)
    return result


def switch(sc,state):
    sc[SWITCH]=state
    sc.update_tag()
    bpy.context.view_layer.update()
    grp=bpy.context.evaluated_depsgraph_get()
    for ob in members(sc):
        inst=ob.evaluated_get(grp)
        mod=inst.modifiers[MORPH]
        assert mod.show_viewport==mod.show_render==state,(ob.name,mod.show_viewport,state)
        verts=coordinates(inst.data)
        assert np.isfinite(verts).all()and np.ptp(verts,axis=0).max()>.01
        assert not (np.max(abs(verts),axis=1)<1e-8).any(),ob.name


def verify(sc,root):
    note=json.loads(sc[FLAG])
    assert note['donor']==digest(donor(root))
    assert sc[SWITCH]and len(members(sc))==note['panels']==10
    # Compare both poses even after the two socket inserts have run.
    previous={}
    for state in (False,True):
        switch(sc,state)
        grp=bpy.context.evaluated_depsgraph_get()
        for ob in members(sc):
            m=ob.evaluated_get(grp).data
            xyz=coordinates(m)
            if not state:previous[ob.name]=xyz
            else:
                delta=np.linalg.norm(xyz-previous[ob.name],axis=1)
                expected=np.linalg.norm(attr(ob.data,POINT)-coordinates(ob.data),axis=1)
                assert abs(float(delta.max()-expected.max()))<1e-6,(ob.name,delta.max(),expected.max())
    return note
