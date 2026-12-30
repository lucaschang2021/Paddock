"""Release the small rolled Halo entry with a reversible, single-mesh edit.

No parent library is writable. The STEP is independently opened outside
Blender. One local datum feeds the four photographic scenes and the clay
inspection. Check the other registered meshes across the save/reopen.
"""
from pathlib import Path
from hashlib import sha256
import io
import json
import os
import subprocess
import sys

import bpy
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_nose_pass import ed, before, safe, brow
from forebody_wall_pass import scene_check
from forebody_front_field import coordinates, indices, hasharr
from forebody_installation import surface_deck

TAG = 'Fairing entry'
SCRIPT = Path(__file__).with_name('forebody_fairing_packet.py')
PART = 'Halo fairing'


def authors():
    return {p.name: ed.digest(p) for p in (SCRIPT, Path(__file__),
            ed.tree/'forebody_fairing.py', ed.tree/'forebody_fairing_fit.py',
            ed.tree/'forebody_joint_mesh.py', ed.tree/'forebody_fairing_side.json')}


def prior(path):
    assert '-Surface.' in safe(path).name
    return safe(before/path.name.replace('-Surface.', '-BeforeFairing.'))


def retain(path):
    stored = prior(path)
    if not stored.exists():
        os.link(path, stored)
    assert stored.samefile(path)
    return stored


def unchanged(code, exclude):
    """All other hidden, registered source vertices and faces plus their seats."""
    h = sha256()
    sources = {o[brow.joint.TAG]: o for o in bpy.data.objects
               if not o.library and brow.joint.TAG in o}
    register = ed.read(ed.register(code))
    assert exclude in sources and set(sources) == {r['id'] for r in register['jobs']}
    for key in sorted(set(sources)-{exclude}):
        o = sources[key]
        assert not o.users_collection and o.hide_render and o.data.has_custom_normals
        h.update(str(key).encode())
        h.update(np.asarray(o.matrix_world, dtype='<f').tobytes())
        h.update(coordinates(o.data).tobytes())
        h.update(indices(o.data).tobytes())
    return h.hexdigest()


def overlay(code, old):
    task = [os.environ['ATELIER_FIT_PY'], '-B', str(SCRIPT), str(ed.root), code]
    result = subprocess.run(task, stdout=subprocess.PIPE, check=True, cwd=SCRIPT.parents[2], timeout=470)
    with np.load(io.BytesIO(result.stdout), allow_pickle=False) as packet:
        assert set(packet.files) == {'manifest', 'v', 'f', 'n'}
        plan = json.loads(packet['manifest'].tobytes())
        row, = plan['jobs']
        assert row['part'] == PART and row['group'] == 6 and row['id'] == old['jobs'][1]['id']
        obj = brow.anchor(code, row['id'])
        parent = obj.data
        assert parent.users == 1 and not parent.library and parent.has_custom_normals
        assert parent[brow.STAMP] == old['source'] and TAG not in parent
        assert len(parent.materials) == 1 and brow.joint.CHART not in parent.attributes
        assert obj['Facets'] == len(parent.polygons) == old['jobs'][1]['triangles']
        row.update(previous=obj['Facets'], datum=list(obj['Centre (mm)']))
        plan['protected'] = unchanged(code, row['id'])
        v, f, n = (packet[k] for k in 'vfn')
        assert f.shape == (row['triangles'], 3) and len(v) == row['vertices']
        assert n.size == f.size*3 and f.min() == 0 and f.max() == len(v)-1
        data = bpy.data.meshes.new(code+' / Fairing / STEP')
        data.vertices.add(len(v))
        data.loops.add(f.size)
        data.polygons.add(len(f))
        v = (v+np.array(row['origin'])-row['datum'])*.001
        data.vertices.foreach_set('co', np.ascontiguousarray(v, dtype='f').ravel())
        data.loops.foreach_set('vertex_index', np.ascontiguousarray(f, dtype='i').ravel())
        data.polygons.foreach_set('loop_start', np.arange(len(f), dtype='i')*3)
        data.polygons.foreach_set('use_smooth', np.ones(len(f), bool))
        data.materials.append(parent.materials[0])
        data.update(calc_edges=True)
        assert not data.validate(clean_customdata=False) and np.isfinite(v).all()
        data.normals_split_custom_set((n.reshape(-1, 3).astype('f')/32767.).tolist())
        data[brow.STAMP] = old['source']
        data[TAG] = plan['source']
        data.update()
        row.update(position=hasharr(coordinates(data)), index=hasharr(indices(data)))
        obj.data = data
        obj['Facets'] = row['triangles']
        obj['Enclosed (mm3)'] = row['exact']
        assert not parent.users
        bpy.data.meshes.remove(parent)
    bpy.context.view_layer.update()
    return plan


def clay_seat(scene, row, base, seal, change):
    clay = brow.clay
    obj, = [o for o in scene.objects if o.get(clay.ID) == row['id']]
    assert obj[brow.STAMP] == base and len(obj.modifiers) == 2
    raw, roll = obj.modifiers
    assert raw.name == clay.GEAR and roll.type == 'BEVEL' and roll.show_viewport and roll.show_render
    if change:
        assert obj['Source facets'] == row['previous'] and obj['Clay source'] == 'Brow'
        assert TAG not in obj
        roll.show_viewport = False
        try:
            bpy.context.view_layer.update()
            ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            assert len(ev.data.polygons) == row['triangles'] and ev.data.has_custom_normals
            p = clay.bounds(coordinates(ev.data))
            world = np.array(ev.matrix_world)[:3, 3]
            obj['Reference bounds'] = p.ravel().tolist()
            obj['World seat'] = (p+world).ravel().tolist()
            obj['Revised volume (mm3)'] = row['exact']
            obj['Source facets'] = row['triangles']
            obj['Clay source'] = 'Fairing'
            obj[TAG] = seal
        finally:
            roll.show_viewport = True
            bpy.context.view_layer.update()
    assert obj[TAG] == seal and obj['Clay source'] == 'Fairing'
    assert obj['Revised volume (mm3)'] == row['exact'] and obj['Source facets'] == row['triangles']
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    count = len(evaluated.data.polygons)
    assert evaluated.data.has_custom_normals and obj.active_material and count >= row['triangles']
    edge = [count, round(roll.width*1000., 3)]
    if change:
        row['edge'] = edge
    assert edge == row['edge'] and edge[1] == .18
    return count


def inspect(code, doc, plan, change=False):
    old = doc['tip']['brow']
    row, = plan['jobs']
    assert plan['code'] == code and plan['script'] == ed.digest(SCRIPT)
    assert plan['source'] == ed.digest(ed.root/(code+'-Fairing.step'))
    assert plan['checks'] == ed.digest(ed.CHECKS/(code+'-Fairing.json'))
    assert row['part'] == PART and row['id'] == old['jobs'][1]['id']
    for q in [old['jobs'][0], row]:
        obj = brow.anchor(code, q['id'])
        assert obj.data[brow.STAMP] == old['source']
        assert obj.data.users == 1 and not obj.data.library and obj.data.has_custom_normals
        assert len(obj.data.materials) == 1 and obj['Enclosed (mm3)'] == q['exact']
        assert obj['Facets'] == len(obj.data.polygons) == q['triangles']
        assert 2*len(obj.data.edges) == 3*q['triangles']
        assert list(obj['Centre (mm)']) == q['datum']
        if q is row:
            assert obj.data[TAG] == plan['source']
            assert row['position'] == hasharr(coordinates(obj.data))
            assert row['index'] == hasharr(indices(obj.data))
        else:
            assert TAG not in obj.data
    groups = {}
    for i in range(1, 6):
        sc = bpy.data.scenes[ed.title(code, i)]
        ed.show(sc)
        if change:
            assert TAG not in sc
            sc[TAG] = plan['source']
        assert sc[TAG] == plan['source']
        if i == 5:
            n = clay_seat(sc, row, old['source'], plan['source'], change)
        else:
            body, = [o for o in sc.objects if o.get(brow.joint.KEY) == brow.PAINT]
            assert body[brow.STAMP] == old['source']
            if change:
                assert TAG not in body
                body['Installed facets'] += row['triangles']-row['previous']
                body[TAG] = plan['source']
            assert body[TAG] == plan['source']
            bpy.context.view_layer.update()
            mesh = body.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            n = len(mesh.polygons)
            assert mesh.has_custom_normals and body.active_material
            assert n == body['Input facets']-body['Replaced facets']+body['Installed facets']
        groups[str(i)] = dict(id=row['id'], triangles=row['triangles'], assembly=n)
    assert all(groups[str(i)] == groups['1'] for i in (2, 3, 4))
    assert plan['protected'] == unchanged(code, row['id'])
    assert all(not lib.is_missing for lib in bpy.data.libraries)
    assert all(not im.is_missing for im in bpy.data.images)
    if change:
        brow.counts(doc['scenes'], plan)
    return groups


def open_scene(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)


def prepare(code, doc):
    assert 'wall' in doc and 'fairing' not in doc
    brow.verify(ed.root, code, doc['tip']['brow'])
    for i in range(1, 6):
        sc = bpy.data.scenes[ed.title(code, i)]
        ed.show(sc)
        assert brow.place(sc, doc['tip']['brow'], i == 5) == doc['tip']['groups'][str(i)]['brow']
    plan = overlay(code, doc['tip']['brow'])
    groups = inspect(code, doc, plan, True)
    ed.show(bpy.data.scenes[ed.title(code, 1)])
    return plan, groups


def swap(path, tmp, sha):
    assert not tmp.exists() and ed.digest(prior(path)) == sha
    os.link(prior(path), tmp)
    os.replace(tmp, path)
    assert ed.digest(path) == sha


def run(code, action):
    assert __debug__ and action in ('trial', 'publish', 'verify', 'restore')
    path, ledger = safe(ed.path(code)), safe(ed.receipt(code))
    doc, old = surface_deck(ed.root, code), ed.digest(ledger)
    b = safe(ledger.with_suffix('.pending'))
    a = safe(ed.root/('.'+code+'-Fairing.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'fairing' in doc:
        layer = doc['fairing']
        assert ed.digest(prior(path)) == layer['parent']
        assert ed.digest(prior(ledger)) == layer['record']
        if action == 'restore':
            assert ed.digest(path) == doc['sha256'] and ed.digest(ledger) == old
            swap(path, a, layer['parent'])
            swap(ledger, b, layer['record'])
            return
        assert action in ('publish', 'verify') and layer['authors'] == authors()
        open_scene(path)
        assert inspect(code, doc, layer['packet']) == layer['groups']
        scene_check(code, doc)
        print('Verified fairing', code, doc['sha256'][:16], flush=True)
        return
    assert action in ('trial', 'publish')
    for p in (path, ledger):
        retain(p)
    open_scene(path)
    plan, expected = prepare(code, doc)
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(a)
            open_scene(a)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        scene_check(code, doc)
        assert inspect(code, doc, plan) == expected
        assert ed.digest(path) == ed.digest(prior(path)) == doc['sha256']
        assert ed.digest(ledger) == ed.digest(prior(ledger)) == old
        if action == 'trial':
            print('Fairing trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, packet=plan, groups=expected, authors=authors())
        release = dict(doc, fairing=record, sha256=ed.digest(a))
        with b.open('x', encoding='utf8') as f:
            json.dump(release, f, ensure_ascii=False, indent=1, allow_nan=False)
        assert ed.read(b) == release
        os.replace(a, path)
        try:
            os.replace(b, ledger)
        except BaseException:
            swap(path, a, record['parent'])
            raise
        assert surface_deck(ed.root, code) == release
        print('Issued fairing', code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    assert codes
    for code in codes:
        run(code, action)
