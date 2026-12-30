"""Mount the same exact replacement references on the articulated clay car.

The inspection rig uses the front axle datum, while the track car uses
the assembly datum. Preserve the local transforms, actuators and cameras.
Every old component remains selectable through its originating library.
"""
import bpy
import numpy as np
from forebody_cockpit_bind import Interface,coordinates,TAG

ID='Solid in clay'
GEAR='Surveyed solid'


def component(sc,row):
    i=row['id']
    code='%04d '%(i+1)
    matches=[o for o in sc.objects if o.get('Part')==row['part'] and
             (o.get('Front STEP',-10)==i or o.name.startswith(code))]
    if len(matches)!=1:
        raise ValueError((sc.name,i,row['part'],[(o.name,o.get('Front STEP'))for o in sc.objects
                                                 if o.get('Part')==row['part']or o.name.startswith(code)]))
    return matches[0]


def bounds(p):
    return np.vstack([p.min(axis=0),p.max(axis=0)])


def replace_slot(tree,solid,old):
    # Clay uses a separately coloured lip on certain panels. Sample the
    # linked part only. The original hue and the mechanic's part ID survive.
    mats=[s.material for s in old.material_slots]
    assert all(mats) and mats
    if len(mats)==1:return solid
    idx=tree.add('GeometryNodeInputMaterialIndex',1,-2,'Original index')
    nearest=tree.add('GeometryNodeSampleNearestSurface',2,-2,'Retain lining',data_type='INT')
    tree.tie(tree.input.outputs[0],nearest.inputs['Mesh'])
    tree.tie(idx.outputs['Material Index'],nearest.inputs['Value'])
    for k,m in enumerate(mats[1:],1):
        hit=tree.add('ShaderNodeMath',k+3,-2,operation='COMPARE')
        tree.tie(nearest.outputs['Value'],hit.inputs[0])
        hit.inputs[1].default_value=float(k)
        hit.inputs[2].default_value=.05
        coat=tree.add('GeometryNodeSetMaterial',k+3,0,m.name)
        coat.inputs['Material'].default_value=m
        tree.tie(solid,coat.inputs['Geometry'])
        tree.tie(hit.outputs[0],coat.inputs['Selection'])
        solid=coat.outputs['Geometry']
    return solid


def fit(sc,record,pool):
    changes={}
    for row in record['jobs']:
        i=row['id']
        obj=component(sc,row)
        anchor=pool[i]
        assert anchor[TAG]==i and obj.library is not None
        # Some shoulder rails were indexed around their own manufacturing
        # datum. Geometry Nodes inserts into object space. Carry the axle
        # offset once, then undo only this authored translation.
        frame=np.asarray(obj.matrix_world,dtype=float)
        assert np.allclose(frame[:3,:3],np.eye(3),rtol=0.,atol=1.e-7)
        shift=np.array([record['shift'],0.,0.])-frame[:3,3]
        point=np.array(anchor['Centre (mm)'])*.001+shift
        before=bounds(coordinates(obj.data))
        after=bounds(coordinates(anchor.data))+point
        delta=float(np.abs(before-after).max())
        print('Datum',record['code'],i,obj.name,round(1000*delta,4),len(obj.material_slots),
              obj.modifiers.keys(),flush=True)
        assert delta<.085,(obj.name,before,after,point)
        q=obj.copy()
        tree=Interface(q,GEAR)
        shape=tree.solid(anchor,1,0,shift)
        shape=tree.material(shape,anchor.data.materials[0],obj.active_material,3,0)
        shape=replace_slot(tree,shape,obj)
        tree.tie(shape,tree.result.inputs[0])
        if len(q.modifiers)>1:q.modifiers.move(len(q.modifiers)-1,0)
        q[ID]=i
        q['Clay source']=row['source']
        q['Revised volume (mm3)']=row['volume']
        q['Source facets']=anchor['Facets']
        q['Reference bounds']=after.ravel().tolist()
        q['World seat']=(after+frame[:3,3]).ravel().tolist()
        changes[obj]=q
    assert len(changes)==len(pool)
    return changes


def raw_geometry(sc,record):
    graph=bpy.context.evaluated_depsgraph_get()
    seen={}
    for o in sc.objects:
        if ID not in o:continue
        i=o[ID]
        assert not o.library and o.visible_get() and o.modifiers[0].name==GEAR
        ev=o.evaluated_get(graph)
        mesh=ev.data
        assert len(mesh.polygons)==o['Source facets'],(o.name,len(mesh.polygons),o['Source facets'])
        ref=np.array(o['Reference bounds'])
        p=coordinates(mesh)
        assert np.isfinite(p).all() and np.abs(bounds(p).ravel()-ref).max()<.000001
        world=np.asarray(ev.matrix_world)
        assert abs((bounds(p)+world[:3,3]).ravel()-np.array(o['World seat'])).max()<.000001
        assert mesh.has_custom_normals and ev.active_material
        assert i not in seen
        seen[i]=len(mesh.polygons)
    assert set(seen)=={j['id']for j in record['jobs']}
    return {str(k):v for k,v in sorted(seen.items())}


def check(sc,record):
    # Count the underlying trimmed CAD facets independently of the existing
    # display bevel. Restore and inspect every highlight modifier as well.
    rolls=[(o,m)for o in sc.objects if ID in o for m in list(o.modifiers)[1:]]
    assert all(m.type=='BEVEL'and m.name.startswith('Rolled edge')for o,m in rolls)
    original=[m.show_viewport for o,m in rolls]
    try:
        for o,m in rolls:m.show_viewport=False
        bpy.context.view_layer.update()
        clean=raw_geometry(sc,record)
    finally:
        for (ob,m),flag in zip(rolls,original,strict=True):m.show_viewport=flag
        bpy.context.view_layer.update()
    graph=bpy.context.evaluated_depsgraph_get()
    polished={}
    for o,m in rolls:
        ev=o.evaluated_get(graph)
        p=coordinates(ev.data)
        dev=float(abs(bounds(p).ravel()-np.array(o['Reference bounds'])).max())
        assert np.isfinite(p).all()and dev<=.00032,(o.name,m.width,dev)
        assert ev.active_material and len(ev.data.polygons)>=o['Source facets']
        polished[str(o[ID])]=[len(ev.data.polygons),round(m.width*1000.,3)]
    return dict(source=clean,bevel=polished)
