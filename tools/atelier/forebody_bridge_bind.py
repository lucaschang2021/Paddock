"""Apply the MCL40's five verified forward parts without re-importing a car."""
from pathlib import Path
import json
import bpy
import numpy as np

import forebody_wall_bind as wall
from forebody_wall_bind import field

HERE = Path(__file__).resolve().parent
TAG = 'Front bridge net'


def terms(root, plan):
    assert plan['code'] == 'MCL40'
    assert plan['script'] == field.digest(HERE/'forebody_bridge_packet.py')
    assert plan['source'] == field.digest(root/'MCL40-Bridge.step')
    assert plan['checks'] == field.digest(root/'Checks'/'MCL40-Bridge.json')
    assert plan['jobs'] == field.read(root/'Checks'/'MCL40-Bridge.json')['items']
    rules = wall.fields(root/'MCL40-BridgePatch.npz', plan['patch'])
    assert set(rules) == {'1-paint', '1-0'}
    return rules


def transfer(work):
    path = work/'profile'/'MCL40-BridgeClay.npz'
    assert path.is_file() and not path.is_symlink()
    with np.load(path, allow_pickle=False) as z:
        plan = json.loads(z['manifest'].tobytes())
        payload = {k: z[k] for k in z.files if k != 'manifest'}
    assert {int(k.split('_')[0]) for k in payload} == {p['local'] for p in plan['jobs']}
    return plan, payload


def painted(sc, rules, replace=None, cache=None):
    if replace:
        swaps = {}
        if cache is None:
            cache = {}
        for name, rule in rules.items():
            old = wall.endpoint(sc, rule, False)
            assert TAG not in old
            key = (old.data, name)
            if key not in cache:
                cache[key] = field.shape(old.data, rule)
            obj = old.copy()
            field.attach(obj, cache[key])
            assert obj.parent == old.parent and obj.active_material == old.active_material
            obj[TAG] = name
            assert old not in swaps
            swaps[old] = obj
        replace(sc.collection, swaps, 'Front bridge')
        bpy.context.view_layer.update()
        assert not set(swaps).intersection(sc.objects)
    summary = {}
    for name, rule in rules.items():
        obj = wall.endpoint(sc, rule, True)
        assert not obj.library and obj[TAG] == name
        check = field.check(obj, rule)
        summary[name] = dict(vertices=check['vertices'], facets=check['triangles'],
                             uv=check['uv'], index=check['wiring'],
                             mesh=field.hasharr(field.coordinates(obj.data)))
    return summary


def main_plane(old, job, arrays, ed):
    """Keep both planar 84-sided caps whole for the physical rim bevel."""
    assert job['local'] == 864 and job['part'] == 'Main plane'
    def get(stage, name):
        return arrays['864_'+stage+'_'+name]
    prior = old.data
    assert not prior.uv_layers and np.array_equal(field.indices(prior), get('before', 'F'))
    assert abs(field.coordinates(prior)-get('before', 'P')).max() < .00000042
    mat = np.empty(len(prior.polygons), 'i')
    prior.polygons.foreach_get('material_index', mat)
    levels, before = np.unique(get('before', 'M'), return_inverse=True)
    assert np.array_equal(before, mat)
    p, ids, normal, sizes, paint, volume = [get('now', k) for k in 'PFNSMV']
    colors, use = np.unique(paint, return_inverse=True)
    assert np.array_equal(levels, colors)
    assert set(sizes.tolist()) == {4, 84} and (sizes == 84).sum() == 2
    starts = np.cumsum(sizes, dtype='i')-sizes
    obj = old.copy()
    mesh = bpy.data.meshes.new('MCL40 / Main plane / Section')
    mesh.vertices.add(len(p))
    mesh.vertices.foreach_set('co', p.astype('f', order='C').ravel())
    mesh.loops.add(len(ids))
    mesh.loops.foreach_set('vertex_index', ids.astype('i', order='C').ravel())
    mesh.polygons.add(len(sizes))
    mesh.polygons.foreach_set('loop_start', starts)
    mesh.polygons.foreach_set('use_smooth', np.ones(len(sizes), bool))
    for slot in prior.materials:
        mesh.materials.append(slot)
    mesh.polygons.foreach_set('material_index', np.asarray(use, 'i'))
    mesh.update(calc_edges=True)
    assert not mesh.validate(clean_customdata=False)
    mesh.normals_split_custom_set(normal.tolist())
    mesh.update()
    field.attach(obj, mesh)
    assert obj.parent == old.parent and len(obj.modifiers) == len(old.modifiers)
    assert np.array_equal(field.indices(mesh), ids)
    readback = ed.edition.normals(mesh)
    x = field.coordinates(mesh)[ids].astype('d')*1000.
    x -= x[0].copy()

    def tetra(j, a, b, c):
        return (np.cross(x[j+a], x[j+b])*x[j+c]).sum(axis=-1)/6.

    q = starts[sizes == 4]
    a = tetra(q, 0, 1, 2)+tetra(q, 0, 2, 3)
    b = tetra(q, 0, 1, 3)+tetra(q, 1, 2, 3)
    measured = float(a.sum())
    bound = float(abs(a-b).sum())
    for first in starts[sizes == 84]:
        # A signed fan is an area integral only. Do not commit its
        # diagonals to the concave end surface in the Blender mesh.
        assert np.ptp(x[first:first+84, 1]) < .00005
        lane = np.arange(1, 83)
        measured += float(tetra(first, 0, lane, lane+1).sum())
    assert abs(measured-float(volume)) < max(.75, float(volume)*.000002)
    assert abs(readback['volume']-measured) <= bound+.001
    obj['Front STEP'] = job['id']
    obj['Mesh volume (mm3)'] = float(volume)
    obj['Enclosed volume (mm3)'] = job['volume']
    obj['Original part ID'] = job['title']
    obj['Net digest'] = job['net']
    obj['Measurement'] = field.hasharr(field.coordinates(mesh))
    obj['Loops'] = field.hasharr(field.indices(mesh))
    obj['Diagonal bound (mm3)'] = bound
    obj['Mesh readback (mm3)'] = measured
    return obj


def white(sc, ed, plan, arrays=None):
    if arrays is not None:
        swaps = {}
        for job in plan['jobs']:
            old = ed.clay.component(sc, job)
            new = (main_plane(old, job, arrays, ed) if job['part'] == 'Main plane'
                   else ed.edition.rebuild(old, job, arrays))
            new[TAG] = job['net']
            swaps[old] = new
        assert len(swaps) == 5
        ed.replace(sc.collection, swaps, 'Front bridge')
        bpy.context.view_layer.update()
        assert not set(swaps).intersection(sc.objects)
    summary = {}
    for job in plan['jobs']:
        obj = ed.clay.component(sc, job)
        target = plan['dense'][str(job['local'])]
        assert job['net'] == obj[TAG] == obj['Net digest']
        assert target['vertices'] == len(obj.data.vertices)
        assert obj['Measurement'] == field.hasharr(field.coordinates(obj.data))
        assert obj['Loops'] == field.hasharr(field.indices(obj.data))
        check = ed.edition.normals(obj.data)
        assert abs(check['volume']/job['volume']-1.) < .006
        summary[str(job['id'])] = dict(net=job['net'], vertices=target['vertices'],
                                      points=obj['Measurement'], index=obj['Loops'],
                                      faces=len(obj.data.polygons))
    return summary
