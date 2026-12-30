"""Reference the A526 replacement datums without modifying linked sources.

All meshes are local to A526-Surface.blend. Each of the four painted
scenes and the clean clay scene references the same new machined parts.
The prior source objects stay unlinked, available for the earlier stages
of the mobile camera rig and for change verification.
"""
from pathlib import Path
import io
import os
import subprocess
import json
import numpy as np
import bpy

import forebody_cockpit_bind as joint
import forebody_clay_bind as clay
import forebody_front_field as field
import forebody_sill_bind as saddle
import forebody_under_bind as cover

STAMP = 'A526 fitted front'
ROLE = 'A526 transfer carrier'
REF = 'A526 fitted item'
SCRIPT = Path(__file__).with_name('forebody_datum_packet.py')
JOINT = (692, 700, 701, 708, 718, 719)
DIRECT = (1826, 1827, 1830)


PRINT = 'A526 developed return'


def insert(geo, offsets):
    assert PRINT not in geo.attributes and offsets.shape == (len(geo.vertices), 3)
    attr = geo.attributes.new(PRINT, 'FLOAT_VECTOR', 'POINT')
    attr.data.foreach_set('vector', np.ascontiguousarray(offsets, dtype='f').ravel())
    geo.update()
    assert np.array_equal(displacement(geo), offsets)


def displacement(geo):
    attr = geo.attributes[PRINT]
    assert attr.domain == 'POINT' and attr.data_type == 'FLOAT_VECTOR'
    a = np.empty((len(geo.vertices), 3), 'f')
    attr.data.foreach_get('vector', a.ravel())
    assert np.isfinite(a).all()
    return a


def develop(material, name, first, token):
    """Give a local copy of the original print group a rest-space input."""
    assert not material.library and material.use_nodes
    group, = [p for p in material.node_tree.nodes if p.label == name]
    if first and PRINT not in material:
        group.node_tree = group.node_tree.copy()
        group.node_tree.name += ' / Datum'
        material[PRINT] = token
    assert material[PRINT] == token and not group.node_tree.library
    return group.node_tree


def heel(tree, write):
    """Keep the new die on the revised post, perpendicular to its flank.

    The pink layer still uses its developed coordinate. The dark bird is a
    separately applied decal with its own photographic station and width.
    Change both the alpha window and texture sampling coordinates.
    """
    from forebody_enamel import Coat
    from forebody_datum_livery import HEEL
    stamp = 'Post film position (mm)'
    centre, height, width, depth = HEEL
    point, = [q for q in tree.nodes if q.label == 'Develop / oak']
    if write and stamp not in tree:
        draw = object.__new__(Coat)
        draw.g = tree
        source = draw.node('TexCoord', 'Position on new post')
        x, y, h = draw.xyz(source.outputs['Object'])
        sign = draw.calc('SIGN', y)
        u = draw.plus(draw.mul(sign, draw.add(x, centre*.001)), -1000./width, .5)
        v = draw.plus(h, -1000./depth, .5+height/depth)
        for key, value in zip((0, 1), (u, v), strict=True):
            scale = point.inputs[key].links[0].from_node
            assert scale.operation == 'MULTIPLY_ADD'
            pin = scale.inputs[0].links[0].from_socket
            assert pin.node.operation == 'MULTIPLY_ADD' and len(pin.links) == 3
            for outlet in [q.to_socket for q in pin.links]:
                tree.links.new(value, outlet)
            value.node.label = 'Heel register / '+'UV'[key]
        tree[stamp] = list(HEEL)
        draw.layout(next(q for q in tree.nodes if q.type == 'GROUP_OUTPUT'))
    assert list(tree[stamp]) == list(HEEL)
    for key in range(2):
        scale = point.inputs[key].links[0].from_node
        node = scale.inputs[0].links[0].from_node
        assert node.label == 'Heel register / '+'UV'[key] and len(node.outputs[0].links) == 3


def advance(tree, label, write, token):
    original, = [p for p in tree.nodes if p.type == 'TEX_COORD' and p.label == label]
    port = original.outputs['Object']
    if write and PRINT not in tree:
        targets = [key.to_socket for key in port.links]
        assert len(targets) == 1
        shift = tree.nodes.new('ShaderNodeAttribute')
        shift.attribute_type = 'GEOMETRY'
        shift.attribute_name = PRINT
        shift.label = 'Rest offset / metres'
        combine = tree.nodes.new('ShaderNodeVectorMath')
        combine.operation = 'ADD'
        combine.label = PRINT
        combine.location = original.location
        original.location.x -= 300.
        shift.location = original.location.x, original.location.y-410.
        tree.links.new(port, combine.inputs[0])
        tree.links.new(shift.outputs['Vector'], combine.inputs[1])
        tree.links.new(combine.outputs['Vector'], targets[0])
        tree[PRINT] = token
    assert tree[PRINT] == token and not tree.library
    add, = [p for p in tree.nodes if p.label == PRINT]
    assert add.operation == 'ADD' and add.inputs[0].links[0].from_socket == port
    assert add.inputs[1].links[0].from_node.attribute_name == PRINT and add.outputs[0].is_linked


def printing(scene, plan, write):
    import forebody_brow_paint as plate
    import forebody_nose_finish as front
    if 'Panel lacquer' not in scene:
        return
    token = plan['source']
    arch = plate.rail.arch(scene)
    tree = develop(arch, plate.rail.TAG, write, token)
    group, = [p for p in tree.nodes if p.label == plate.TAG]
    if write and PRINT not in tree:
        group.node_tree = group.node_tree.copy()
        group.node_tree.name += ' / Datum'
    advance(tree, 'Car axes', write, token)
    advance(group.node_tree, 'Chassis metres', write, token)
    heel(group.node_tree, write)
    nose = {o.active_material for o in scene.objects
            if 'Original finish' in o and o.active_material.get('Finish') == 'Nose'}
    assert nose
    for material in nose:
        advance(develop(material, front.TAG, write, token), 'Local metres', write, token)
    if write:
        bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    for key, minimum in (('0-paint', 1000), ('6-paint', 30000)):
        target, = [o for o in scene.objects if o.get(ROLE) == key]
        mesh = target.evaluated_get(graph).data
        moves = displacement(mesh)
        assert np.sum(moves[:, 2] < -.00001) > minimum
        assert moves[:, 2].min() < -.0439 and np.max(abs(moves)) < .055
        if key == '6-paint':
            assert target.active_material == arch and moves[:, 0].max() > .025
        else:
            assert target.active_material in nose
        attr = mesh.attributes['Paint']
        assert attr.domain == 'CORNER' and attr.data_type == 'FLOAT2'
        ink = np.empty(len(mesh.loops)*2, 'f')
        attr.data.foreach_get('vector', ink)
        assert np.isfinite(ink).all() and np.ptp(ink) > .01


def title(i):
    return 'A526 / Registered / %04d' % i


def terms(path, plan):
    assert path.name == 'A526-DatumPatch.npz' and field.digest(path) == plan['patch']
    rules = {}
    with np.load(path, allow_pickle=False) as z:
        for key in z.files:
            name, col = key.split('_')
            q = rules.setdefault(name, dict(name=name, key=name, digest=plan['patch']))
            q[col] = z[key].tolist() if col == 'dims' else z[key]
    assert all(k.startswith(('0-', '6-')) for k in rules)
    return rules


def transfer(root):
    task = [os.environ['ATELIER_FIT_PY'], '-B', str(SCRIPT), str(root), 'A526']
    if os.environ.get('ATELIER_DATUM_PROOF'):
        file = Path(os.environ['ATELIER_WORK_ROOT'])/'latest/profile/A526-Install.npz'
        assert file.resolve() == file and field.digest(file) == os.environ['ATELIER_DATUM_PROOF']
        source = file
    else:
        proc = subprocess.run(task, cwd=SCRIPT.parents[2], stdout=subprocess.PIPE, timeout=680, check=True)
        source = io.BytesIO(proc.stdout)
    with np.load(source, allow_pickle=False) as z:
        plan = json.loads(z['manifest'].tobytes())
        arrays = {k: z[k] for k in z.files if k != 'manifest'}
    assert plan['script'] == field.digest(SCRIPT) and plan['code'] == 'A526'
    assert plan['ink'] == field.digest(SCRIPT.with_name('forebody_datum_ink.py'))
    assert plan['source'] == field.digest(root/'A526-Datum.step')
    assert plan['checks'] == field.digest(root/'Checks'/'A526-Datum.json')
    assert len(plan['jobs']) == 9 and len(plan['white']) == 18
    return plan, arrays


def generate(plan, arrays):
    result = {}
    for row in plan['jobs']:
        i = row['id']
        direct = i in DIRECT
        if direct:
            prior, = {o.data for sc in bpy.data.scenes if not sc.library for o in sc.objects
                      if o.get(saddle.MARK, o.get(cover.MARK, -1)) == i}
            centre = np.zeros(3)
            if not prior.library:
                prior.use_fake_user = True
        else:
            assert i in JOINT
            base = bpy.data.objects[joint.marker('A526', i)]
            assert base[joint.TAG] == i and not base.library and not base.users_collection
            assert joint.ROLE not in base and 'Surface chart' not in base, (i, list(base.keys()))
            base.use_fake_user = True
            prior = base.data
            centre = np.array(base['Centre (mm)'])
        assert len(prior.materials) == 1
        row.update(previous=len(prior.polygons), datum=centre.tolist())
        v, f, n = (arrays[str(i)+key] for key in 'vfn')
        assert len(v) == row['vertices'] and f.shape == (row['triangles'], 3)
        assert f.min() == 0 and f.max() == len(v)-1 and n.size == f.size*3
        xyz = (v+np.asarray(row['origin'])-centre)*.001
        mesh = bpy.data.meshes.new(title(i))
        assert mesh.name == title(i)
        mesh.vertices.add(len(v))
        mesh.loops.add(f.size)
        mesh.polygons.add(len(f))
        mesh.vertices.foreach_set('co', np.ascontiguousarray(xyz, dtype='f').ravel())
        mesh.loops.foreach_set('vertex_index', np.ascontiguousarray(f, dtype='i').ravel())
        mesh.polygons.foreach_set('loop_start', np.arange(len(f), dtype='i')*3)
        mesh.polygons.foreach_set('use_smooth', np.ones(len(f), bool))
        mesh.materials.append(prior.materials[0])
        mesh.update(calc_edges=True)
        assert not mesh.validate(clean_customdata=False)
        mesh.normals_split_custom_set((n.reshape(-1, 3).astype('f')/32767.).tolist())
        if i in DIRECT[:2]:
            assert prior.attributes['Heel'].domain == 'POINT'
            mesh.attributes.new('Heel', 'FLOAT', 'POINT')
            mesh.attributes['Heel'].data.foreach_set('value', np.ones(len(v), 'f'))
        if 'ink' in row:
            warp = arrays[str(i)+'warp']
            insert(mesh, warp)
            row['ink']['hash'] = field.hasharr(warp)
        mesh[STAMP] = plan['source']
        mesh[REF] = i
        mesh.update()
        assert 2*len(mesh.edges) == f.size and mesh.has_custom_normals
        row.update(position=field.hasharr(field.coordinates(mesh)), index=field.hasharr(field.indices(mesh)))
        if direct:
            result[i] = mesh
        else:
            obj = bpy.data.objects.new(title(i), mesh)
            assert obj.name == title(i)
            obj[REF] = i
            obj['Centre (mm)'] = row['datum']
            obj['Part'] = row['part']
            obj['Facets'] = row['triangles']
            obj['Enclosed (mm3)'] = row['exact']
            obj.hide_select = obj.hide_render = True
            result[i] = obj
    return result


def anchors(root, deck):
    requested = [title(i) for i in JOINT]
    meshes = [title(i) for i in DIRECT]
    with bpy.data.libraries.load(str(root/deck['file']), link=True, relative=False) as (src, dst):
        assert set(requested) <= set(src.objects) and set(meshes) <= set(src.meshes)
        dst.objects = requested
        dst.meshes = meshes
    result = {o[REF]: o for o in [*dst.objects, *dst.meshes]}
    assert set(result) == set(JOINT+DIRECT)
    return result


def proof(plan, pool):
    for row in plan['jobs']:
        i = row['id']
        obj = pool[i]
        if i in JOINT:
            assert obj[REF] == i and not obj.users_collection and obj.hide_render
            assert list(obj['Centre (mm)']) == row['datum']
            assert obj['Facets'] == row['triangles']
            mesh = obj.data
        else:
            mesh = obj
        assert mesh[REF] == i and mesh[STAMP] == plan['source'] and mesh.has_custom_normals
        if 'ink' in row:
            assert field.hasharr(displacement(mesh)) == row['ink']['hash']
        assert field.hasharr(field.coordinates(mesh)) == row['position']
        assert field.hasharr(field.indices(mesh)) == row['index']
        assert len(mesh.polygons) == row['triangles']



def carrier(scene, rule, after):
    idx = rule['ids']
    point = rule['new' if after else 'old']
    matches = []
    for ob in scene.objects:
        if ob.type != 'MESH' or ob.hide_render or len(ob.data.vertices) <= idx.max():
            continue
        if after and ob.get(ROLE) != rule['key']:
            continue
        if np.amax(abs(field.coordinates(ob.data)[idx]-point)) < .00000042:
            matches.append(ob)
    if len(matches) != 1:
        near = [(o.name, len(o.data.vertices), len(o.data.polygons))
                for o in scene.objects if o.type == 'MESH' and
                (o.name.startswith(('Chassis', 'Halo')) or o.get(joint.KEY, '')[:1] in ('0', '6'))]
        raise ValueError((scene.name, rule['name'], rule['dims'], len(matches), near))
    return matches[0]


def visits(obj):
    for mod in obj.modifiers:
        if mod.type != 'NODES' or not mod.node_group:
            continue
        for node in mod.node_group.nodes:
            if node.bl_idname != 'GeometryNodeObjectInfo':
                continue
            socket = node.inputs['Object']
            target = socket.default_value
            if target and target.get(joint.TAG, target.get(REF)) in JOINT:
                yield mod, node.name, target


def checkpoint(scene, plan, pool, rules, blank):
    assert scene[STAMP] == plan['source']
    rows = {item['id']: item for item in plan['jobs']}
    graph = bpy.context.evaluated_depsgraph_get()
    report = {}
    for obj in scene.objects:
        i = obj.get(saddle.MARK, obj.get(cover.MARK, -1))
        if i in DIRECT:
            assert obj.data == pool[i] and obj[STAMP] == plan['source']
            assert obj['Net digest'] == rows[i]['net']
            ev = obj.evaluated_get(graph)
            assert ev.active_material and ev.data.has_custom_normals and obj.visible_get()
            assert len(ev.data.polygons) == rows[i]['triangles']
            assert str(i) not in report
            report[str(i)] = len(ev.data.polygons)
        for mod, _, target in visits(obj):
            assert REF in target and target == pool[target[REF]]
            i = target[REF]
            assert obj[STAMP] == plan['source'] and obj.visible_get()
            assert mod.show_render and mod.show_viewport and str(i) not in report
            if blank:
                assert obj[clay.ID] == i and obj['Source facets'] == rows[i]['triangles']
                assert obj['Revised volume (mm3)'] == rows[i]['exact']
            else:
                assert obj[joint.KEY].startswith(('0-', '6-'))
            ev = obj.evaluated_get(graph)
            assert ev.active_material and ev.data.has_custom_normals
            report[str(i)] = len(ev.data.polygons)
    assert set(map(int, report)) == set(rows), (scene.name, list(report))
    if blank:
        white = {}
        for row in plan['white']:
            ob = clay.component(scene, row)
            assert ob[STAMP] == plan['source'] and ob['Net digest'] == row['net']
            assert ob['Measurement'] == field.hasharr(field.coordinates(ob.data))
            assert ob['Loops'] == field.hasharr(field.indices(ob.data))
            assert len(ob.data.vertices) == row['vertices'] and ob.data.has_custom_normals
            assert abs(ob['Mesh volume (mm3)']/row['volume']-1.-row['delta']) < 1.e-8
            white[str(row['id'])] = [ob['Measurement'], ob['Loops']]
        return dict(joints=report, white=white)
    printing(scene, plan, False)
    charts = {}
    for key, rule in rules.items():
        obj = carrier(scene, rule, True)
        assert obj[STAMP] == plan['source'] and obj.visible_get()
        charts[key] = field.check(obj, rule)
        if key.endswith('paint'):
            assert obj.data.uv_layers.get('Paint')
    return dict(joints=report, charts=charts)


def white_seats(objects, rows):
    bevel = []
    for obj in objects:
        assert obj.modifiers[0].name == clay.GEAR
        for roll in list(obj.modifiers)[1:]:
            assert roll.type == 'BEVEL' and roll.show_viewport and roll.show_render
            bevel.append(roll)
    try:
        for roll in bevel:
            roll.show_viewport = False
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        for ob in objects:
            row = rows[ob[clay.ID]]
            ev = ob.evaluated_get(graph)
            assert len(ev.data.polygons) == row['triangles'] and ev.data.has_custom_normals
            assert ob['Source facets'] == row['previous']
            pos = clay.bounds(field.coordinates(ev.data))
            world = np.array(ev.matrix_world)[:3, 3]
            ob['Reference bounds'] = pos.ravel().tolist()
            ob['World seat'] = (pos+world).ravel().tolist()
            ob['Revised volume (mm3)'] = row['exact']
            ob['Source facets'] = row['triangles']
            ob['Clay source'] = 'Datum'
    finally:
        for roll in bevel:
            roll.show_viewport = True
        bpy.context.view_layer.update()


def mount(scene, plan, pool, rules, replace, reuse=None, workshop=None):
    """One selective object swap per scene. Never edit a shared node tree."""
    proof(plan, pool)
    blank = workshop is not None
    cache = {} if reuse is None else reuse
    rows = {row['id']: row for row in plan['jobs']}
    swaps, taken, seated = {}, set(), []

    def touch(old):
        if old not in swaps:
            assert STAMP not in old
            swaps[old] = old.copy()
            swaps[old][STAMP] = plan['source']
        return swaps[old]

    for old in list(scene.objects):
        i = old.get(saddle.MARK, old.get(cover.MARK, -1))
        if i in DIRECT:
            assert i not in taken
            obj = touch(old)
            field.attach(obj, pool[i])
            obj['Net digest'] = rows[i]['net']
            taken.add(i)
        paths = list(visits(old))
        if not paths:
            continue
        obj = touch(old)
        clone = {}
        for mod, key, prev in paths:
            i = prev[joint.TAG]
            assert i not in taken and prev.name == joint.marker('A526', i)
            assert prev['Facets'] == rows[i]['previous'] and not prev.users_collection
            if mod.name not in clone:
                tree = mod.node_group.copy()
                obj.modifiers[mod.name].node_group = tree
                clone[mod.name] = tree
            socket = clone[mod.name].nodes[key].inputs['Object']
            assert socket.default_value == prev and not socket.is_linked
            socket.default_value = pool[i]
            if blank:
                assert obj[clay.ID] == i and len(paths) == 1
                seated.append(obj)
            else:
                obj['Installed facets'] += rows[i]['triangles']-rows[i]['previous']
            taken.add(i)
    assert set(rows) == taken, (scene.name, set(rows)-taken)

    if blank:
        edition, arrays = workshop
        for row in plan['white']:
            old = clay.component(scene, row)
            assert old not in swaps and STAMP not in old
            ob = edition.rebuild(old, row, arrays)
            ob[STAMP] = plan['source']
            swaps[old] = ob
    else:
        for key, rule in rules.items():
            old = carrier(scene, rule, False)
            obj = touch(old)
            assert ROLE not in obj
            name = (old.data, key)
            if name not in cache:
                mesh = field.shape(old.data, rule)
                for prop in old.data.keys():
                    if prop not in mesh:
                        mesh[prop] = old.data[prop]
                if key == '0-paint':
                    warp = np.zeros((len(mesh.vertices), 3), 'f')
                    warp[rule['ids']] = rule['old']-rule['new']
                    insert(mesh, warp)
                cache[name] = mesh
            field.attach(obj, cache[name])
            obj[ROLE] = key
    for prev, obj in swaps.items():
        assert obj.active_material == prev.active_material and obj.parent == prev.parent
        assert len(obj.modifiers) == len(prev.modifiers)
    replace(scene.collection, swaps, 'A526 registered')
    assert STAMP not in scene
    scene[STAMP] = plan['source']
    bpy.context.view_layer.update()
    assert not set(scene.objects).intersection(swaps)
    if blank:
        assert len(seated) == len(JOINT)
        white_seats(seated, rows)
    else:
        printing(scene, plan, True)
    return checkpoint(scene, plan, pool, rules, blank)
