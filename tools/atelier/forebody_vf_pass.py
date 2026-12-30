"""Fit the VF-26 front returns to the five local scenes.

Restore uses the original pair of NTFS links. The original and every
sibling stay readable while the new layer is saved and reopened.
"""
from pathlib import Path
import json
import os
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_nose_pass import ed, before, safe
from forebody_wall_pass import scene_check
from forebody_fairing_pass import open_scene
from forebody_installation import surface_deck
import forebody_cowl_bind as fit
import forebody_board_bind as boards


def authors(code):
    modules = ('forebody_vf_pass.py', 'forebody_cowl_bind.py',
               'forebody_vf_packet.py', 'forebody_board_bind.py')
    signed = ed.read(ed.CHECKS/(code+'-Apron.json'))['authors']
    assert all(ed.digest(ed.tree/t) == v for t, v in signed.items())
    return dict(signed, **{q: ed.digest(ed.tree/q) for q in modules})


def prior(path):
    assert '-Surface.' in safe(path).name
    return safe(before/path.name.replace('-Surface.', '-BeforeApron.'))


def retain(path):
    stored = prior(path)
    if not stored.exists():
        os.link(path, stored)
    assert stored.samefile(path)
    return stored


def inspect(code, doc, plan, pool=None):
    groups = {}
    older = doc['tip']['cowl']
    previous = doc['board']
    if pool is not None:
        old = bpy.data.materials[code+' / Cockpit return']
        assert old[fit.STAMP] == older['source']
        old.name += ' / superseded'
        paint = fit.lacquer(plan)
    for i in range(1, 6):
        sc = bpy.data.scenes[ed.title(code, i)]
        ed.show(sc)
        if pool is not None:
            assert sc[fit.STAMP] == older['source']
            for ob in sc.objects:
                if fit.MARK not in ob:
                    continue
                material = ob.active_material if i == 5 else paint
                ob.data = pool[ob[fit.MARK]]
                ob.material_slots[0].link = 'OBJECT'
                ob.material_slots[0].material = material
            sc[fit.STAMP] = plan['source']
            bpy.context.view_layer.update()
        groups[str(i)] = fit.inspect(sc, plan, i == 5)
        assert boards.examine(sc, previous['packet'], i == 5) == previous['groups'][str(i)]
        assert len(sc.objects) == doc['scenes'][str(i)]['objects']
    assert all(groups[str(i)] == groups['1'] for i in (2, 3, 4, 5))
    assert not any(im.is_missing for im in bpy.data.images)
    ed.show(bpy.data.scenes[ed.title(code, 1)])
    return groups


def prepare(code, doc):
    assert code == 'VF-26' and 'board' in doc and 'apron' not in doc
    scene_check(code, doc)
    plan, pool = fit.receive(ed.root, code, Path(__file__).with_name('forebody_vf_packet.py'),
                             fit.STAMP, 'Apron', lambda c,i: f'{c} / low return / {i}', 2)
    assert [q['id'] for q in plan['jobs']] == [q['id'] for q in doc['tip']['cowl']['jobs']]
    result = inspect(code, doc, plan, pool)
    scene_check(code, doc)
    return plan, result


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
    a = safe(ed.root/('.'+code+'-Apron.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'apron' in doc:
        layer = doc['apron']
        assert ed.digest(prior(path)) == layer['parent']
        assert ed.digest(prior(ledger)) == layer['record']
        if action == 'restore':
            assert ed.digest(path) == doc['sha256'] and ed.digest(ledger) == old
            swap(path, a, layer['parent'])
            swap(ledger, b, layer['record'])
            return
        assert action in ('publish', 'verify') and layer['authors'] == authors(code)
        open_scene(path)
        assert inspect(code, doc, layer['packet']) == layer['groups']
        scene_check(code, doc)
        print('Verified apron', code, doc['sha256'][:16], flush=True)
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
            print('Apron trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, packet=plan, groups=expected, authors=authors(code))
        release = dict(doc, apron=record, sha256=ed.digest(a))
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
        print('Issued apron', code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    assert codes == ['VF-26']
    for code in codes:
        run(code, action)
