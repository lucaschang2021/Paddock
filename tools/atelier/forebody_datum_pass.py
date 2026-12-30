"""A526. Commit a single verified datum layer to the five local scenes.

Restore uses the original pair of NTFS links. The original and every
sibling stay readable while the new layer is saved and reopened.
"""
from pathlib import Path
from hashlib import sha256
import json
import os
import sys

import bpy
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_nose_pass import ed, before, safe
from forebody_wall_pass import scene_check
from forebody_fairing_pass import open_scene
from forebody_installation import surface_deck
import forebody_datum_bind as fit


def authors():
    modules = ('forebody_datum_pass.py', 'forebody_datum_bind.py', 'forebody_datum_packet.py',
               'forebody_front_package.py', 'forebody_wall_packet.py', 'forebody_datum_ink.py',
               'forebody_datum_livery.py')
    signed = ed.read(ed.CHECKS/'A526-Datum.json')['authors']
    assert all(ed.digest(ed.tree/t) == v for t, v in signed.items())
    return dict(signed, **{q: ed.digest(ed.tree/q) for q in modules})


def prior(path):
    assert '-Surface.' in safe(path).name
    return safe(before/path.name.replace('-Surface.', '-BeforeDatum.'))


def retain(path):
    stored = prior(path)
    if not stored.exists():
        os.link(path, stored)
    assert stored.samefile(path)
    return stored


def inventory():
    # Capture all prior registered meshes. Even the previous set of Halo
    # beams and foot seats must survive byte-for-byte in the hidden bank.
    h = sha256()
    sources = {o[fit.joint.TAG]: o for o in bpy.data.objects if not o.library and fit.joint.TAG in o}
    assert set(sources) == {r['id'] for r in ed.read(ed.register('A526'))['jobs']}
    for key in sorted(sources):
        obj = sources[key]
        assert not obj.users_collection and obj.hide_render and obj.data.has_custom_normals
        h.update(str(key).encode())
        h.update(np.asarray(obj.matrix_world, dtype='<f').tobytes())
        h.update(fit.field.coordinates(obj.data).tobytes())
        h.update(fit.field.indices(obj.data).tobytes())
    return h.hexdigest()


def inspect(code, doc, plan, arrays=None):
    change = arrays is not None
    rules = fit.terms(ed.root/'A526-DatumPatch.npz', plan)
    if change:
        pool = fit.generate(plan, arrays)
    else:
        pool = {i: bpy.data.objects[fit.title(i)] for i in fit.JOINT}
        pool.update({i: bpy.data.meshes[fit.title(i)] for i in fit.DIRECT})
    fit.proof(plan, pool)
    groups, reuse = {}, {}
    for i in range(1, 6):
        sc = bpy.data.scenes[ed.title(code, i)]
        ed.show(sc)
        if change:
            workshop = (ed.edition, arrays) if i == 5 else None
            row = fit.mount(sc, plan, pool, rules, ed.replace, reuse, workshop)
        else:
            row = fit.checkpoint(sc, plan, pool, rules, i == 5)
        groups[str(i)] = row
        print('Upper skin', sc.name, list(row), flush=True)
    assert all(groups[str(i)] == groups['1'] for i in (2, 3, 4))
    assert plan['protected'] == inventory()
    assert not any(im.is_missing for im in bpy.data.images)
    ed.show(bpy.data.scenes[ed.title(code, 1)])
    return groups


def prepare(code, doc):
    assert code == 'A526' and 'fairing' in doc and 'datum' not in doc
    scene_check(code, doc)
    plan, arrays = fit.transfer(ed.root)
    plan['protected'] = inventory()
    plan['previousSeats'] = doc['scenes']['1']['seats']
    groups = inspect(code, doc, plan, arrays)
    _, reg, _, _, src = ed.inventory(code)
    assert src == doc['sources']
    result = ed.inspect(code, reg, None, None)
    touched = set(map(str, fit.JOINT))
    for n, group in result.items():
        prior = doc['scenes'][n]
        for k, value in group.items():
            if k == 'clay':
                for stage, pieces in value.items():
                    labels = prior[k][stage]
                    assert set(pieces) == set(labels)
                    assert all(pieces[t] == labels[t] for t in set(pieces)-touched)
                    if stage == 'bevel':
                        assert all(pieces[t][1] == labels[t][1] for t in pieces)
            elif k == 'seats':
                assert set(value) == set(prior[k])
                for tag in value:
                    if tag.startswith(('0-', '6-')):
                        a, b = value[tag], prior[k][tag]
                        assert a['inserted']-b['inserted'] == a['facets']-b['facets']
                    else:
                        assert value[tag] == prior[k][tag]
            else:
                assert value == prior[k], (n, k)
        prior.update(group)
        if n == '5':
            sc = bpy.data.scenes[ed.title(code, 5)]
            ob = fit.clay.component(sc, plan['white'][0])
            prior['shell'] = ed.edition.normals(ob.data)
        else:
            prior['skin'] = groups[n]['charts']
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
    a = safe(ed.root/('.'+code+'-Datum.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'datum' in doc:
        layer = doc['datum']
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
        print('Verified datum', code, doc['sha256'][:16], flush=True)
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
            print('Datum trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, packet=plan, groups=expected, authors=authors())
        release = dict(doc, datum=record, sha256=ed.digest(a))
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
        print('Issued datum', code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    assert codes == ['A526']
    for code in codes:
        run(code, action)
