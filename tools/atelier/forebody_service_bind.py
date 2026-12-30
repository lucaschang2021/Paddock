"""Non-destructive VCARB shoulder access kit. Keep both registered source
objects. Reuse their UV transfer, material remaps, chassis and axle datums.
The gallery can link directly to the same ten objects as the studio.
"""
from pathlib import Path
import copy
import numpy as np
from forebody_index import read, digest

HERE=Path(__file__).resolve().parent
CODE='VCARB-03'
TITLE='Service'
BASE=CODE+'-'+TITLE
TAG='Access joint'
SOURCE='Machined shoulder'
PIN='Access solid'
RAILS=(776,849)
HARDWARE=tuple(range(1807,1815))
DATUM='Shoulder datum'


def authors():
    return {p.name:digest(p) for p in (Path(__file__), HERE/'forebody_service_pass.py')}


def registration(rows,packet):
    """The only expected differences in the existing scene receipts."""
    result=copy.deepcopy(rows)
    for i,scene in result.items():
        scene['objects']+=len(HARDWARE)
        for row in packet['jobs'][:2]:
            k=str(row['id'])
            if i=='5':
                cells=scene['clay']['source']
                assert cells[k]==row['previous']
                cells[k]=row['triangles']
            else:
                entry=scene['seats'][str(row['group'])+'-paint']
                assert entry['inserted']==row['previous']
                entry['inserted']=row['triangles']
                entry['facets']+=row['triangles']-row['previous']
    return result


def validate(root,deck):
    if deck['code']=='W17':
        from forebody_blade_bind import validate as aerials
        return aerials(root,deck)
    if deck['code']!=CODE:
        from forebody_optic_bind import validate as lenses
        return lenses(root,deck)
    layer=deck['service']
    plan=layer['packet']
    assert deck['code']==plan['code']==CODE and layer['authors']==authors()
    assert 'fixture' in deck and deck['fixture']['parent']!=layer['parent']
    base=root/'Checks'/(BASE+'.json')
    raw=read(base)
    assert digest(base)==plan['checks'] and raw['file']==BASE+'.step'
    assert digest(root/raw['file'])==plan['source']==raw['sha256']
    for table in (raw,plan):
        for name,stamp in table['authors'].items():
            assert Path(name).name==name and digest(HERE/name)==stamp,name
    assert [r['id'] for r in plan['jobs']]==list(RAILS+HARDWARE)
    for q,p in zip(plan['jobs'],raw['items'],strict=True):
        assert all(q[k]==p[k] for k in ('id','local','part','group','material','replace'))
        assert abs(q['exact']/p['volume']-1.)<.0000021
        assert q['error']<.00155 and q['section']==0 and q['fallbackMM2']<.002
        if q['replace']:
            assert 'map' in q and q['part']=='Cockpit shoulder rail'
            assert abs(q['stock']-q['machined']-q['removed'])<.06
            assert abs(q['machined']-p['volume'])<.06 and q['removed']>0
    groups=layer['groups']
    assert set(groups)==set('12345') and all(groups[k]==groups['1'] for k in '234')
    assert set(groups['1'])==set(groups['5'])=={str(k) for k in RAILS+HARDWARE}


def name(r):
    return CODE+' / Access / '+str(r['id'])+' '+r['part']


def geometry(ob,job,plan):
    from forebody_front_field import indices,coordinates,hasharr
    mesh=ob.data
    assert mesh[TAG]==plan['source'] and mesh.has_custom_normals
    assert mesh.polygons and len(mesh.polygons)==job['triangles'] and len(mesh.vertices)==job['vertices']
    assert 2*len(mesh.edges)==3*job['triangles']
    assert job['position']==hasharr(coordinates(mesh)) and job['index']==hasharr(indices(mesh))
    assert ob[PIN]==job['id'] and ob['Part']==job['part']
    assert ob['Enclosed (mm3)']==job['exact'] and ob['Facets']==job['triangles']
    if job['replace']:
        from forebody_cockpit_bind import TAG as INPUT, CHART
        assert not ob.users_collection and ob.hide_render and ob[DATUM][INPUT]==job['id']
        assert list(ob[DATUM]['Centre (mm)'])==job['datum']==list(ob['Centre (mm)'])
        assert job['previous']==len(ob[DATUM].data.polygons)
        assert abs(ob[DATUM]['Enclosed (mm3)']-job['beforeStudio'])<.06
        ink=mesh.attributes[CHART]
        assert ink.domain=='CORNER' and len(ink.data)==len(mesh.loops)
        uv=np.empty(3*len(ink.data),'f')
        ink.data.foreach_get('vector',uv)
        assert hasharr(uv)==job['chart']
    else:
        assert not ob.hide_render and len(ob.material_slots)==1 and ob.active_material
        assert ob.active_material[TAG]==job['material'] and ob.active_material.use_nodes
        assert ob['Group']==job['group'] and not ob.parent


def binding(scene,job,clay):
    from forebody_clay_bind import ID
    from forebody_cockpit_bind import KEY
    if clay:
        key=ID
        value=job['id']
    else:
        key=KEY
        value=str(job['group'])+'-paint'
    obj,=[o for o in scene.objects if o.get(key)==value]
    nodes=[n for m in obj.modifiers if m.type=='NODES' for n in m.node_group.nodes
           if n.bl_idname=='GeometryNodeObjectInfo' and n.label==job['part']]
    node,=nodes
    return obj,node.inputs['Object']


def replace(scene,plan,pool,clay):
    import bpy
    from forebody_cockpit_bind import TAG as INPUT
    from forebody_front_field import coordinates
    from forebody_clay_bind import bounds
    for job in plan['jobs'][:2]:
        obj,slot=binding(scene,job,clay)
        fresh=pool[job['id']]
        old=slot.default_value
        assert not obj.library and old[INPUT]==job['id'] and fresh[DATUM].original==old.original
        assert old['Facets']==job['previous'] and SOURCE not in obj
        assert list(old['Centre (mm)'])==job['datum']
        assert len(old.data.materials)==len(fresh.data.materials)==1
        assert old.data.materials[0].original==fresh.data.materials[0].original
        slot.default_value=fresh
        obj[SOURCE]=plan['source']
        if clay:
            assert len(obj.modifiers)==1 and obj['Source facets']==job['previous']
            bpy.context.view_layer.update()
            ev=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            p=bounds(coordinates(ev.data))
            assert max(abs(p.ravel()-np.array(obj['Reference bounds'])))<.00012
            obj['Reference bounds']=p.ravel().tolist()
            obj['World seat']=(p+np.array(ev.matrix_world)[:3,3]).ravel().tolist()
            obj['Source facets']=job['triangles']
            obj['Clay source']=TITLE
            obj['Revised volume (mm3)']=job['exact']
        else:
            assert obj['Installed facets']==job['previous'] and obj['UV transfer']
            obj['Installed facets']=job['triangles']
    bpy.context.view_layer.update()

def install(scene,plan,pool,clay=False):
    import bpy
    replace(scene,plan,pool,clay)
    if clay:
        collection=scene.collection
    else:
        roots=[g for g in scene.collection.children if g.name.endswith(' • Vehicle')]
        if len(roots)==1:
            collection=roots[0]
        else:
            # Temporary film scenes are grouped per exposure.
            assert scene.name!=CODE+' / 01  Course'
            collection=scene.collection
    assert not collection.library
    for i in HARDWARE:
        ob=pool[i]
        assert ob.name not in scene.objects
        collection.objects.link(ob)
    bpy.context.view_layer.update()


def inspect(scene,plan,clay=False):
    import bpy
    bpy.context.view_layer.update()
    graph=bpy.context.evaluated_depsgraph_get()
    jobs=plan['jobs']
    pieces={ob[PIN]:ob for ob in scene.objects if PIN in ob}
    assert set(pieces)==set(HARDWARE)
    out={}
    for row in jobs:
        i=row['id']
        if row['replace']:
            obj,slot=binding(scene,row,clay)
            ob=slot.default_value
            assert obj[SOURCE]==plan['source'] and obj.visible_get()
            mesh=obj.evaluated_get(graph).data
            assert mesh.has_custom_normals and ob.name==name(row)
            if clay:
                assert obj['Revised volume (mm3)']==row['exact'] and obj['Clay source']==TITLE
                assert len(mesh.polygons)==obj['Source facets']==row['triangles']
            else:
                assert obj['Installed facets']==row['triangles'] and obj['UV transfer']
                assert len(mesh.polygons)==obj['Input facets']-obj['Replaced facets']+row['triangles']
                assert mesh.attributes['Paint'].domain=='CORNER'
        else:
            ob=pieces[i]
            assert ob.visible_get() and not ob.hide_render
            pos=np.array(row['origin'])*.001
            if clay:
                pos[0]+=plan['shift']
            world=np.eye(4)
            world[:3,3]=pos
            assert np.max(np.abs(np.array(ob.matrix_world)-world))<.0000002,(ob.name,pos,ob.matrix_world)
            assert ob.active_material and not ob.active_material.is_missing
            ev=ob.evaluated_get(graph)
            assert ev.active_material and ev.active_material.original==ob.active_material.original
            assert ev.data.has_custom_normals and len(ev.data.polygons)==row['triangles']
        geometry(ob,row,plan)
        out[str(i)]=dict(facets=row['triangles'],index=row['index'],position=row['position'])
    return out


def linked(scene,root,deck):
    if deck['code']=='W17':
        from forebody_blade_bind import linked as aerials
        return aerials(scene,root,deck)
    if deck['code']!=CODE:
        from forebody_optic_bind import linked as lenses
        return lenses(scene,root,deck)
    import bpy
    layer=deck['service']
    packet=layer['packet']
    names=[name(q) for q in packet['jobs']]
    with bpy.data.libraries.load(str(root/deck['file']),link=True,relative=False) as (src,dst):
        assert set(names)<=set(src.objects)
        dst.objects=names
    assert all(ob.library and ob.data.library for ob in dst.objects)
    objs={ob[PIN]:ob for ob in dst.objects}
    assert set(objs)==set(RAILS+HARDWARE) and len(objs)==len(names)
    install(scene,packet,objs)
    assert inspect(scene,packet)==layer['groups']['1']
    print('Registered service rails and hardware',scene.name,len(objs),flush=True)
