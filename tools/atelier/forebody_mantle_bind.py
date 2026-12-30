"""Bind the W17 shell set to the original survey seats and paint carriers.

The sleeve, white and moving views read the same three reopened solids.
UV is sampled in stock material space, not at the lowered body position.
"""
import io
import json
import os
from pathlib import Path
import subprocess

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
import forebody_front_field as field
import forebody_cockpit_bind as joint
import forebody_clay_bind as clay

PROGRAM = Path(__file__).with_name('forebody_mantle_packet.py')
LABEL = 'W17 / 0854 / Engine cover'
STAMP = 'Engine cover registration'
RAILS = (779, 840)
BANDS = (8, 0, 11)


def nearest(xyz, faces, samples):
    """Return the clamped barycentric weights on the closest stock triangles."""
    tree = BVHTree.FromPolygons(xyz.tolist(), faces.tolist(), all_triangles=True)
    hit = [tree.find_nearest(p) for p in samples]
    which = np.array([x[2] for x in hit], 'i')
    closest = np.array([tuple(x[0]) for x in hit], 'd')
    a, b, c = np.asarray(xyz, 'd')[faces[which]].transpose(1, 0, 2)
    first, second, q = b-a, c-a, closest-a
    n = np.cross(first, second)
    den = (n*n).sum(axis=1)
    assert np.all(den > 0.)
    u = (np.cross(q, second)*n).sum(axis=1)/den
    v = (np.cross(first, q)*n).sum(axis=1)/den
    values = np.clip(np.column_stack((1.-u-v, u, v)), 0., 1.)
    assert np.isfinite(values).all()
    values /= values.sum(1)[:, None]
    return which, values


def transfer(target, faces, old, new, tri):
    matched, weights = nearest(new, tri, target)
    shift = np.einsum('ni,nij->nj', weights, (old-new)[tri[matched]])
    return (target+shift)*.001


def sources(sc, reg, i):
    """Get lacquer and liner islands before the stock strips are removed."""
    if i == 854:
        ob, = [o for o in sc.objects if o.get('Recessed kit') == i]
        mesh = ob.data
        slots = np.empty(len(mesh.polygons), 'i')
        mesh.polygons.foreach_get('material_index', slots)
        assert len(ob.material_slots) == 3 and set(slots) == {0, 1, 2}
        uv = np.empty(len(mesh.loops)*2,'f')
        mesh.uv_layers['Paint'].uv.foreach_get('vector', uv)
        return (field.coordinates(mesh), field.indices(mesh).reshape(-1,3),
                np.array(BANDS, 'i')[slots], uv.reshape(-1,3,2))
    p, f, dye, ink, offset = [], [], [], [], 0
    for record in reg['panels']:
        for row in record['spans']:
            if row['id'] != i:
                continue
            role, group = record['type'], record['group']
            band = 11 if role == 'paint' else role
            ob, = [o for o in sc.objects if o.get(joint.KEY) == str(group)+'-'+str(role)]
            mesh = ob.data
            assert len(mesh.polygons) == record['faces']
            a, b = row['installed']
            strip = field.indices(mesh).reshape(-1,3)[a:b]
            pos = field.coordinates(mesh)
            p.append(pos)
            f.append(strip+offset)
            offset += len(pos)
            dye.append(np.full(b-a, band, 'i'))
            if band == 11:
                uv = np.empty(len(mesh.loops)*2, 'f')
                mesh.uv_layers['Paint'].uv.foreach_get('vector', uv)
                ink.append(uv.reshape(-1,3,2)[a:b])
            else:
                ink.append(np.zeros((b-a,3,2),'f'))
    assert len(f) == 3
    return np.vstack(p), np.vstack(f), np.concatenate(dye), np.vstack(ink)


def colour(sc, reg, i, pos, tri):
    """Assign a material once per facet and carry UV seams per loop."""
    p, f, label, ink = sources(sc, reg, i)
    assert set(label) == set(BANDS)
    tree = BVHTree.FromPolygons(p.tolist(), f.tolist(), all_triangles=True)
    pts = pos[tri]
    mean = pts.mean(1)
    roles = label[np.array([tree.find_nearest(t)[2] for t in mean], 'i')]
    assert set(roles) == set(BANDS)
    # Approach UV seam vertices from the owning triangle.
    using = roles == 11
    near = pts[using]
    corners = (.997*near+.003*mean[using,None,:]).reshape(-1,3)
    paint = label == 11
    index, weights = nearest(p, f[paint], corners)
    values = np.einsum('ni,nij->nj', weights, ink[paint][index])
    assert np.isfinite(values).all() and np.ptp(values) > .01
    uv = np.zeros((*tri.shape, 2), 'f')
    uv[using] = values.reshape(-1,3,2)
    return roles, uv.reshape(-1,2)


def make(sc, reg, row, archive):
    i = row['id']
    stem = str(i)
    v, f, n = (archive[stem+key] for key in 'vfn')
    xyz = v+np.array(row['origin'])
    source = transfer(xyz, f, *(archive[stem+k] for k in ('old','new','index')))
    roles, uv = colour(sc, reg, i, source, f)
    if i in RAILS:
        obj = bpy.data.objects[joint.marker('W17',i)]
        assert obj[joint.TAG]==i and not obj.library and not obj.users_collection
        row['previous'] = obj['Facets']
        delta = np.asarray(obj['Centre (mm)'])
        mats = [obj.data.materials[0]]
    else:
        assert i == 854
        delta = np.zeros(3)
        mats = [bpy.data.materials.new('W17 · '+k) for k in ('Liner','Structural carbon','Paint surface')]
    mesh = bpy.data.meshes.new('W17 / '+stem+' / Fitted')
    mesh.vertices.add(len(v))
    mesh.loops.add(f.size)
    mesh.polygons.add(len(f))
    mesh.vertices.foreach_set('co', np.ascontiguousarray((xyz-delta)*.001, 'f').ravel())
    mesh.loops.foreach_set('vertex_index', np.ascontiguousarray(f,'i').ravel())
    mesh.polygons.foreach_set('loop_start', np.arange(len(f),dtype='i')*3)
    mesh.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
    for m in mats:
        mesh.materials.append(m)
    mesh.update(calc_edges=True)
    assert not mesh.validate(clean_customdata=False)
    mesh.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767.).tolist())
    mesh.attributes.new(joint.ROLE, 'INT', 'FACE').data.foreach_set('value',roles)
    if i == 854:
        mesh.uv_layers.new(name='Paint', do_init=False).uv.foreach_set('vector',uv.ravel())
        slot = np.select([roles==8,roles==0],[0,1],default=2).astype('i')
        mesh.polygons.foreach_set('material_index',slot)
        obj = bpy.data.objects.new(LABEL, mesh)
        assert obj.name == LABEL
        obj.hide_render = obj.hide_select = True
        obj['Centre (mm)'] = delta.tolist()
        obj['Part'] = row['part']
    else:
        q = np.zeros((len(uv),3),'f')
        q[:,:2] = uv
        mesh.attributes.new(joint.CHART,'FLOAT_VECTOR','CORNER').data.foreach_set('vector',q.ravel())
        obj.data = mesh
        obj['Surface chart'] = 'Registered to original shoulder'
    mesh.update()
    assert mesh.has_custom_normals and len(mesh.edges)*2 == f.size
    obj[STAMP] = row['net']
    obj[joint.ROLE] = json.dumps({str(k):int((roles==k).sum()) for k in BANDS})
    row['roles'] = json.loads(obj[joint.ROLE])
    row['uv'] = field.hasharr(uv)
    row['points'] = field.hasharr(field.coordinates(mesh))
    row['indices'] = field.hasharr(field.indices(mesh))
    obj['Enclosed (mm3)'] = row['exact']
    obj['Facets'] = len(f)
    print('Rebound', i, row['roles'], flush=True)
    return obj


def prepare(root, scene, reg):
    result = subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(PROGRAM), str(root)],
                            cwd=PROGRAM.parents[2], stdout=subprocess.PIPE, timeout=750, check=True,
                            env=dict(os.environ, OPENBLAS_NUM_THREADS='1'))
    with np.load(io.BytesIO(result.stdout), allow_pickle=False) as bank:
        plan = json.loads(bank['manifest'].tobytes())
        assert plan['script'] == field.digest(PROGRAM)
        assert plan['source'] == field.digest(root/'W17-Mantle.step')
        assert plan['checks'] == field.digest(root/'Checks/W17-Mantle.json')
        plan['shift'] = reg['shift']
        pool = {row['id']:make(scene,reg,row,bank) for row in plan['jobs']}
    assert set(pool) == {*RAILS,854}
    return plan, pool


def stored(plan):
    pool = {i:bpy.data.objects[joint.marker('W17',i)] for i in RAILS}
    pool[854] = bpy.data.objects[LABEL]
    for row in plan['jobs']:
        ob = pool[row['id']]
        m = ob.data
        assert ob.hide_render and not ob.users_collection and not ob.library
        assert ob[STAMP] == row['net'] and json.loads(ob[joint.ROLE]) == row['roles']
        assert ob['Facets'] == row['triangles'] == len(m.polygons)
        assert field.hasharr(field.coordinates(m)) == row['points']
        assert field.hasharr(field.indices(m)) == row['indices']
        assert m.has_custom_normals
        if row['id']==854:
            data = np.empty((len(m.loops),2),'f')
            m.uv_layers['Paint'].uv.foreach_get('vector',data.ravel())
        else:
            data = np.empty((len(m.loops),3),'f')
            m.attributes[joint.CHART].data.foreach_get('vector',data.ravel())
        assert field.hasharr(data[:,:2]) == row['uv']
    return pool


def cage(sc, pool, plan, blank):
    """Retain the exact survey offsets in all six bands of the shoulder."""
    if blank:
        from forebody_datum_bind import white_seats
        rows = {q['id']:q for q in plan['jobs']}
        group = [ob for ob in sc.objects if ob.get(clay.ID) in RAILS]
        assert len(group)==2
        white_seats(group, rows)
        for ob in group:
            ob['Clay source'] = 'Mantle'
        return
    seen = set()
    for ob in sc.objects:
        key = ob.get(joint.KEY, '')
        if key.partition('-')[0] not in ('3','4'):
            continue
        indices = [v.inputs['Object'].default_value for m in ob.modifiers if m.type=='NODES'
                   for v in m.node_group.nodes if v.type=='OBJECT_INFO']
        found = [o for o in indices if o and o.get(joint.TAG) in RAILS]
        if not found:
            continue
        anchor, = found
        assert anchor == pool[anchor[joint.TAG]] and not ob.library
        kind = key.partition('-')[2]
        value = '11' if kind=='paint' else kind
        ob['Installed facets'] = json.loads(anchor[joint.ROLE])[value]
        seen.add(key)
        if kind != 'paint':
            continue
        mod, = [m for m in ob.modifiers if m.type=='NODES']
        graph = mod.node_group
        if not graph.get(STAMP):
            # Use the UV chart sampled before altering the rail. The old
            # nearest-surface transfer remains editable inside this tree.
            write, = [n for n in graph.nodes if n.type=='STORE_NAMED_ATTRIBUTE'
                      and n.inputs['Name'].default_value=='Paint']
            coord = graph.nodes.new('GeometryNodeInputNamedAttribute')
            coord.data_type = 'FLOAT_VECTOR'
            coord.inputs['Name'].default_value = joint.CHART
            coord.label = 'Registered shoulder UV'
            coord.location = write.location.x-205., write.location.y-95.
            graph.links.new(coord.outputs['Attribute'],write.inputs['Value'])
            graph[STAMP] = plan['source']
        assert graph[STAMP] == plan['source']
    assert seen == {g+'-'+k for g in ('3','4') for k in ('8','0','paint')}, seen


def engine(sc, plan, pool, replace, white=False):
    """Replace the original four live cutters by their exported solid."""
    anchor = pool[854]
    row, = [r for r in plan['jobs'] if r['id']==854]
    old, = [o for o in sc.objects if (o.get('Part')=='Engine cowling' if white else
                                      o.get('Recessed kit')==854)]
    obj = old.copy()
    for mod in list(obj.modifiers):
        assert mod.type=='BOOLEAN' and not white
        obj.modifiers.remove(mod)
    if white:
        assert len(obj.material_slots)==2
        surface, edge = [s.material for s in obj.material_slots]
        unit = joint.Interface(obj, STAMP)
        frame = np.asarray(obj.matrix_world)
        assert np.allclose(frame[:3,:3],np.eye(3),atol=.000001)
        offset = np.array([plan['shift'],0.,0.])-frame[:3,3]
        outside = unit.solid(anchor,1,0,offset)
        for k, dye in enumerate((edge,edge,surface)):
            outside = unit.material(outside,anchor.data.materials[k],dye,3+k,0)
        unit.tie(outside,unit.result.inputs[0])
        obj['Enclosed volume (mm3)'] = row['exact']
    else:
        assert len(obj.material_slots)==3 and len(old.modifiers)==4
        film, = [o for o in sc.objects if 'Original finish' in o and o.active_material['Finish']=='Cover']
        slots = [s.material for s in obj.material_slots]
        assert 'Livery.circuit' in slots[2].name and 'Twill carbon' in slots[1].name
        assert slots[2].name==film.active_material['Substrate']
        slots[2] = film.active_material
        obj.data = anchor.data
        for slot, dye in zip(obj.material_slots,slots,strict=True):
            slot.link = 'OBJECT'
            slot.material = dye
        obj['STEP volume'] = row['exact']
    obj[STAMP] = plan['source']
    replace(sc.collection,{old:obj},'Engine cover')
    bpy.context.view_layer.update()
    assert obj in set(sc.objects) and old not in set(sc.objects)
    sc[STAMP] = plan['source']


def inspect(sc, plan, blank):
    assert sc[STAMP] == plan['source']
    obj, = [o for o in sc.objects if STAMP in o]
    row, = [q for q in plan['jobs'] if q['id']==854]
    assert not obj.library and obj.visible_get() and not obj.hide_render
    assert obj[STAMP]==plan['source']
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    assert ev.data.has_custom_normals and len(ev.data.polygons)==row['triangles']
    if not blank:
        film, = [o for o in sc.objects if 'Original finish' in o and o.active_material['Finish']=='Cover']
        assert obj.data==bpy.data.objects[LABEL].data
        assert obj.material_slots[2].material==film.active_material
        assert obj.data.uv_layers['Paint']
    else:
        coords = field.coordinates(ev.data)+np.asarray(ev.matrix_world)[:3,3]-[plan['shift'],0.,0.]
        assert np.max(abs(coords-field.coordinates(bpy.data.objects[LABEL].data))) < 1.e-6
    return row['triangles']


def linked(sc, root, deck, replace, dress):
    """The temporary gallery cameras load one lining, one twill and one film."""
    plan = deck['silver']['mantle']
    with bpy.data.libraries.load(str(root/deck['file']),link=True,relative=False) as (src,dst):
        assert LABEL in src.objects
        dst.objects = [LABEL]
    anchor, = dst.objects
    assert anchor.library and anchor[STAMP]==plan['jobs'][-1]['net']
    old = [o for o in sc.objects if o.get('Fitted part','').startswith('0854 Engine cowling')]
    assert len(old)==3
    swaps = {}
    for carrier in old:
        ob = carrier.copy()
        label = carrier.active_material.name
        band = 11 if carrier.data.uv_layers else 8 if 'Inner lining' in label else 0
        if band==11 and dress:
            film, = [o for o in sc.objects if 'Original finish' in o and o.active_material['Finish']=='Cover']
            ob.material_slots[0].link = 'OBJECT'
            ob.material_slots[0].material = film.active_material
        unit = joint.Interface(ob, STAMP)
        shape = unit.solid(anchor,1,0)
        part = unit.strip(shape,band,3,0)
        source = anchor.data.materials[BANDS.index(band)]
        out = unit.material(part,source,ob.active_material,6,0)
        unit.tie(out,unit.result.inputs[0])
        ob[STAMP] = str(band)
        swaps[carrier] = ob
    replace(sc.collection,swaps,'Engine')
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    roles = {}
    for obj in swaps.values():
        ev = obj.evaluated_get(graph)
        m = ev.data
        assert m.has_custom_normals and (obj[STAMP]!='11' or m.uv_layers.get('Paint'))
        used = np.empty(len(m.polygons),'i')
        m.polygons.foreach_get('material_index',used)
        assert {ev.material_slots[i].material.original for i in np.unique(used)}=={obj.active_material.original}
        roles[obj[STAMP]]=len(m.polygons)
    assert roles == plan['jobs'][-1]['roles'], roles
    sc[STAMP] = plan['source']
