"""Non-destructive, named geometry nodes for the wake vane end cuts."""
from pathlib import Path
import io
import json
import os
import subprocess
import numpy as np
import bpy
import forebody_front_field as field
from forebody_cockpit_bind import Interface, locate
from forebody_clay_bind import component
import forebody_wake_bind as wake

SRC = Path(__file__).resolve().parent
TAG = 'Wake profile'
SLOT = 'Blade address'


def label(code, i):
    return code+' / '+str(i)+' / Wake return'


def create(root, code, work):
    program = SRC/'forebody_board_packet.py'
    job = subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(program), str(root), code,
                          str(work.parent/'shared/validation')],
                         env=dict(os.environ, ATELIER_DRIVE_PASS='installed', ATELIER_BODY_PASS='surface',
                                  OPENBLAS_NUM_THREADS='1'),
                         check=True, stdout=subprocess.PIPE, cwd=SRC.parents[1], timeout=650)
    pool, uv = {}, {}
    with np.load(io.BytesIO(job.stdout), allow_pickle=False) as archive:
        plan = json.loads(archive['manifest'].tobytes())
        assert plan['source'] == field.digest(root/(code+'-Board.step'))
        assert plan['code'] == code and plan['script'] == field.digest(program)
        grey = bpy.data.materials.new('Blade / reference')
        for row in plan['jobs']:
            i = row['id']
            v, f, n = (archive[str(i)+key] for key in 'vfn')
            assert row['fallbackCount'] == 0 and row['triangles'] == len(f)
            name = label(code, i)
            mesh = bpy.data.meshes.new(name+' · '+row['part'])
            mesh.vertices.add(len(v))
            mesh.loops.add(f.size)
            mesh.polygons.add(len(f))
            mesh.vertices.foreach_set('co', (v*.001).ravel())
            mesh.loops.foreach_set('vertex_index', f.ravel())
            mesh.polygons.foreach_set('loop_start', np.arange(len(f), dtype='i')*3)
            mesh.polygons.foreach_set('use_smooth', np.ones(len(f), bool))
            mesh.materials.append(grey)
            mesh.update(calc_edges=True)
            assert not mesh.validate(clean_customdata=False)
            mesh.normals_split_custom_set((n.reshape(-1, 3).astype('f')/32767).tolist())
            mesh.update()
            assert mesh.has_custom_normals and 2*len(mesh.edges) == f.size
            if not row['rail']:
                uv[i] = (archive[str(i)+'a'], archive[str(i)+'b'])
            anchor = bpy.data.objects.new(name, mesh)
            assert anchor.name == name
            anchor[SLOT] = i
            anchor['Centre (mm)'] = row['origin']
            anchor['Part'] = row['part']
            anchor['Facets'] = len(f)
            anchor['Volume (mm3)'] = row['exact']
            anchor.hide_render = anchor.hide_select = True
            pool[i] = anchor
    return plan, pool, uv


def reference(root, deck):
    plan = deck['board']['packet']
    names = [label(plan['code'], row['id']) for row in plan['jobs']]
    with bpy.data.libraries.load(str(root/deck['file']), link=True, relative=False) as (a, b):
        assert all(k in a.objects for k in names)
        b.objects = names
    return {o[SLOT]:o for o in b.objects}


def islands(mesh, start, stop):
    chart = np.empty((len(mesh.loops), 2), 'f')
    mesh.uv_layers['Paint'].uv.foreach_get('vector', chart.ravel())
    return chart[3*start:3*stop].reshape(-1, 3, 2)


def transfer(mesh, frame, job, uv, anchor):
    # Register all three UV islands independently. Never find an adjacent
    # cap by proximity, which could also grab the back of a thin blade.
    old, new = uv
    target = islands(mesh, frame['start'], frame['end'])
    data = []
    src = dest = 0
    for count, n in zip(job['oldIslands'], job['newIslands'], strict=True):
        a = old[src:src+count].reshape(-1, 2)
        b = target[src:src+count].reshape(-1, 2)
        m = np.c_[a, np.ones(len(a))]
        t, _, rank, _ = np.linalg.lstsq(m, b, rcond=None)
        error = float(abs(m@t-b).max())
        assert rank == 3 and abs(np.linalg.det(t[:2])) > 1.e-12
        alt = new[dest:dest+n].reshape(-1, 2)
        if src == 0:
            # Some packed body strips use non-linear texel allocation.
            # Recover both monotone knot tables at every original corner.
            assignment = np.abs(t[:2]).argmax(axis=0)
            assert sorted(assignment) == [0, 1]
            result = np.empty_like(alt)
            for j, k in enumerate(assignment):
                x, indices = np.unique(a[:, k], return_index=True)
                y = b[indices, j]
                assert np.all(np.diff(y)*np.sign(t[k, j]) > 0.)
                assert abs(np.interp(a[:, k], x, y)-b[:, j]).max() < 1.e-6
                result[:, j] = np.interp(alt[:, k], x, y)
            data.append(result)
        else:
            assert error < .000003, (job['id'], error)
            data.append(np.c_[np.clip(alt, 0., 1.), np.ones(len(alt))]@t)
        src += count
        dest += n
    assert src == len(old) == len(target) and dest == len(new)
    layer = anchor.data.uv_layers.new(name='Paint', do_init=False)
    final = np.vstack(data).astype('f')
    assert len(final) == len(anchor.data.loops)
    layer.uv.foreach_set('vector', final.ravel())
    anchor.data.update()
    assert field.hasharr(final) == field.normal_stamp(anchor.data)
    anchor['Print'] = field.hasharr(final)


def recut(sc, pool, special, swaps):
    # The old red-bull assembly used CAD references. Clone its node trees
    # and change just four references. Preserve the previous object pool
    # for assembling the untouched lighting editions from source.
    done = []
    for old in sc.objects:
        if wake.NEW not in old:
            continue
        mod = old.modifiers[wake.NEW]
        def uses(group):
            for node in group.nodes:
                if node.bl_idname == 'GeometryNodeObjectInfo':
                    obj = node.inputs['Object'].default_value
                    if obj and obj.get(wake.INDEX) in special:
                        yield node, obj, obj[wake.INDEX]
        if not any(uses(mod.node_group)):
            continue
        obj = old.copy()
        tree = mod.node_group.copy()
        obj.modifiers[wake.NEW].node_group = tree
        delta = 0
        for node, legacy, i in list(uses(tree)):
            if not legacy.library:
                legacy.use_fake_user = True
            target = pool[i]
            if not target.library:
                target.data.materials[0] = legacy.data.materials[0]
            assert target.data.materials[0] == legacy.data.materials[0]
            node.inputs['Object'].default_value = target
            link, = node.outputs['Geometry'].links
            position = link.to_node.inputs['Translation']
            position.default_value = (np.array(position.default_value)+
                                      (np.array(target['Centre (mm)'])-np.array(legacy['Centre (mm)']))*.001)
            delta += target['Facets']-legacy['Facets']
            done.append(i)
        obj['Rail facets'] += delta
        swaps[old] = obj
    assert sorted(done) == sorted(special), (done, special)


def apply(sc, plan, pool, replace, white=False, uv=None):
    assert TAG not in sc
    graph = bpy.context.evaluated_depsgraph_get()
    jobs = {r['id']:r for r in plan['jobs']}
    swaps, changing = {}, {}
    if white:
        for i, row in jobs.items():
            old = component(sc, row)
            obj = old.copy()
            assert len(obj.material_slots) == 1 and obj.active_material
            frame = np.asarray(old.matrix_world)
            assert np.allclose(frame[:3, :3], np.eye(3), rtol=0., atol=1.e-7)
            off = np.array([plan['shift'], 0., 0.])-frame[:3, 3]
            for mod in list(obj.modifiers):
                assert mod.type == 'BEVEL' or mod.name == wake.NEW
                obj.modifiers.remove(mod)
            if row['rail']:
                assert old.get('Rail index') == i
                del obj[wake.NEW]
                del obj['Rail index']
                del obj['Rail facets']
            anchor = pool[i]
            unit = Interface(obj, TAG)
            blade = unit.solid(anchor, 1, 0, off)
            shade = unit.material(blade, anchor.data.materials[0], obj.active_material, 3, 0)
            unit.tie(shade, unit.result.inputs[0])
            obj['Enclosed volume (mm3)'] = row['exact']
            swaps[old] = obj
            changing[obj] = (str(i), anchor['Facets'])
    else:
        (panel, key, cuts, detached, kind), = locate(sc, plan)
        assert kind == 11 and not detached and panel.active_material
        if uv is not None:
            mesh = panel.evaluated_get(graph).data
            for frame in cuts:
                i = frame['id']
                transfer(mesh, frame, jobs[i], uv[i], pool[i])
        special = [i for i, row in jobs.items() if row['rail']]
        if special:
            recut(sc, pool, special, swaps)
            # The join places the new CAD pieces before the retained
            # paint. Their tessellation changes the retained face offsets.
            # Locate the untouched lower leaves again by full coordinate hash.
            assert panel in swaps
            for item in swaps.values():
                if item != swaps[panel]:
                    item[TAG] = item[wake.NEW]
                    item['Wake facets'] = item['Rail facets']
            replace(sc.collection, swaps, 'Wake stay')
            bpy.context.view_layer.update()
            prev = panel
            (panel, key, cuts, detached, kind), = locate(sc, plan)
            assert panel == swaps[prev] and panel != prev
            swaps = {}
            graph = bpy.context.evaluated_depsgraph_get()
        obj = panel.copy()
        unit = Interface(obj, TAG)
        # UVs are already packed by source island on the new mesh.
        count = unit.install(cuts, pool, 0, panel.active_material)
        count -= sum(cut['end']-cut['start'] for cut in cuts)
        n = len(panel.evaluated_get(graph).data.polygons)
        if special:
            assert obj['Rail facets'] == n
        changing[obj] = (key, n+count)
        swaps[panel] = obj
    for obj, (key, total) in changing.items():
        obj[TAG] = key
        obj['Wake facets'] = total
    assert len(swaps) == len(changing)
    length = len(sc.objects)
    replace(sc.collection, swaps, 'Wake return')
    bpy.context.view_layer.update()
    assert not set(swaps).intersection(sc.objects) and len(sc.objects) == length
    sc[TAG] = plan['source']


def examine(sc, plan, white=False):
    assert sc[TAG] == plan['source']
    graph = bpy.context.evaluated_depsgraph_get()
    jobs = {r['id']:r for r in plan['jobs']}
    groups = {}
    found = {}
    for ob in sc.objects:
        if TAG not in ob:
            continue
        key = ob[TAG]
        ev = ob.evaluated_get(graph)
        mesh = ev.data
        size = len(mesh.polygons)
        assert size == ob['Wake facets'], (ob.name, key, size, ob['Wake facets'])
        assert ob.visible_get() and ev.active_material and mesh.has_custom_normals, (ob.name, key)
        pts = field.coordinates(mesh)
        assert np.isfinite(pts).all() and key not in groups
        offset = np.asarray(ob.matrix_world)[:3, 3] if white else np.zeros(3)
        probes = []
        for mod in ob.modifiers:
            if mod.type != 'NODES':
                continue
            for node in mod.node_group.nodes:
                if node.bl_idname != 'GeometryNodeObjectInfo':
                    continue
                obj = node.inputs['Object'].default_value
                if not obj or SLOT not in obj:
                    continue
                i = obj[SLOT]
                assert i in jobs and i not in found and obj['Facets'] == jobs[i]['triangles']
                row = jobs[i]
                actual = field.coordinates(obj.data)
                assert len(actual) == row['vertices']
                if not row['rail']:
                    assert field.normal_stamp(obj.data) == obj['Print']
                xyz = actual[np.linspace(0, len(actual)-1, 13, dtype=int)].astype(float)
                xyz += np.array(row['origin'])*.001-offset
                if white:
                    xyz[:, 0] += plan['shift']
                probes.extend(xyz)
                found[i] = key
        assert probes
        for target in probes:
            keep = pts[abs(pts[:, 0]-target[0]) < 1.e-6]
            assert len(keep) and abs(keep-target).max(axis=1).min() < 1.e-6, (key, target)
        if key == '7-paint':
            assert mesh.uv_layers.get('Paint')
        if white:
            frame = (pts+offset-[plan['shift'], 0., 0.])*1000.
            delta = np.abs(np.array([frame.min(0), frame.max(0)])-jobs[int(key)]['bounds'])
            assert delta.max() < .2, (key, delta)
        groups[key] = dict(facets=size, probes=len(probes),
                           parts=sorted(i for i, k in found.items() if k == key))
    assert set(found) == set(jobs), (found, jobs.keys())
    return groups
