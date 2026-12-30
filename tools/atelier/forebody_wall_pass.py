"""Install the measured upper endplates after checking the preceding assembly.

The preceding scene and ledger remain linked under shared/v1_baseline.
A temporary .blend is always reopened and checked before publication.
"""
from pathlib import Path
import sys
import json
import os
import bpy
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_nose_pass import ed, before, safe, original, snapshot, authors
import forebody_nose_pass as nose
import forebody_wall_bind as part
import forebody_wall_coat as coat


def prior(path):
    return safe(before/safe(path).name.replace('-Surface.', '-BeforeWall.'))


def incoming(code, data):
    tip = data['tip']
    assert tip['authors'] == authors(code)
    assert ed.digest(original(ed.path(code))) == tip['parent']
    doc = original(ed.receipt(code))
    assert ed.digest(doc) == tip['record']
    prev = ed.read(doc)
    expected = (tip['plan'], tip['groups'], tip['cowl'], tip['screen'], tip['brow'], tip['under'])
    assert snapshot(code, prev, tip['plan'], collar=tip['cowl'], screen=tip['screen'],
                    crown=tip['brow'], under=tip['under']) == expected


def preserve(sc, code, i, data):
    """Check unchanged applied parts and the previous layer's material network."""
    tip = data['tip']
    white = i == 5
    group = tip['groups'][str(i)]
    assert nose.brow.place(sc, tip['brow'], white, False) == group['brow']
    assert nose.cowl.inspect(sc, tip['cowl'], blank=white) == group['cowl']
    assert nose.underside.inspect(sc, tip['under'], white) == group['under']
    if tip['screen']:
        assert nose.grille.inspect(sc, tip['screen'], white) == group['screen']
    if tip['plan']:
        parts = nose.stay.examine(sc, tip['plan'], white)
        for key, record in parts.items():
            for field, val in record.items():
                # The two pylons share their coloured mesh with both endplates.
                # Their closure remains validated by the new island, corner and UV hashes.
                if not white and key == '1617' and field in ('xyz', 'index'):
                    continue
                assert val == group['parts'][key][field], (code, i, key, field)
    if 'rail' in data:
        r = data['rail']
        assert nose.wake.examine(sc, r['plan'], white) == r['groups'][str(i)]
    if not white:
        assert nose.optics.inspect(sc) == group['glass']
        assert nose.wrap.verify(sc, code) == group['imprint']
        assert nose.film.inspect(sc, code) == group['dye']
        if 'scriptLine' in data:
            import forebody_script_bind as line
            assert line.inspect(sc) == data['scriptLine']['groups'][str(i)]
    trim = data['trim']
    assert nose.saddle.examine(sc, trim['sill'], white) == trim['groups'][str(i)]['saddle']
    expected = trim['groups'][str(i)]['inlay'].copy()
    if tip['plan'] and not white:
        expected['Tub-paint'] += 402
    assert nose.lining.inspect(sc, trim['plan'], white) == expected


def group_check(code, data, job, rules, clay, jobs, change):
    reuse = {}
    opened = {}
    caps = None
    if code == 'VF-26' and change:
        job['covers'], caps = part.fin.create(ed.root)
        assert job['covers']['source'] == job['winglets']['source']
    for i in range(1, 6):
        scene = bpy.data.scenes[ed.title(code, i)]
        ed.show(scene)
        if change:
            assert part.TAG not in scene
            scene[part.TAG] = job['source']
        assert scene[part.TAG] == job['source']
        if i == 5:
            row = part.clay(scene, jobs, clay, ed, change)
        else:
            geom = part.install(scene, rules, ed.replace, reuse) if change else part.check(scene, rules)
            row = dict(surfaces=geom, enamel=coat.apply(scene, code, change))
        if code == 'VF-26':
            row['caps'] = part.fin.covers(scene, job['covers'], caps, i == 5)
            if change:
                data['scenes'][str(i)]['objects'] += len(row['caps'])
        assert data['scenes'][str(i)]['objects'] == len(scene.objects)
        preserve(scene, code, i, data)
        opened[str(i)] = row
        print('Seated', scene.name, len(scene.objects), flush=True)
    assert all(opened[str(i)] == opened['1'] for i in (2, 3, 4))
    assert not any(x.is_missing for x in bpy.data.libraries)
    for im in bpy.data.images:
        assert not im.is_missing, im.name
    return opened


def scene_check(code, data):
    _, reg, guide, shell, sources = ed.inventory(code)
    assert data['sources'] == sources
    if code in ('SF-26', 'A526'):
        # The original nose surface is now either drilled or replaced by
        # the independently verified cap. Verify every other field unchanged.
        guide = shell = None
    result = ed.inspect(code, reg, guide, shell)
    for index, group in result.items():
        for key, state in group.items():
            assert data['scenes'][index][key] == state, (code, index, key)
    assert all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent)


def swap(path, tmp, sha):
    assert not tmp.exists() and ed.digest(prior(path)) == sha
    os.link(prior(path), tmp)
    os.replace(tmp, path)
    assert ed.digest(path) == sha


def run(code, action):
    assert __debug__ and action in ('trial', 'publish', 'verify', 'restore')
    path, ledger = safe(ed.path(code)), safe(ed.receipt(code))
    doc, old = ed.read(ledger), ed.digest(ledger)
    assert doc['code'] == code and doc['sha256'] == ed.digest(path)
    b = safe(ledger.with_suffix('.pending'))
    a = safe(ed.root/('.'+code+'-Wall.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'wall' in doc:
        current = doc['wall']
        assert ed.digest(prior(path)) == current['parent']
        assert ed.digest(prior(ledger)) == current['record']
        if action == 'restore':
            swap(path, a, current['parent'])
            swap(ledger, b, current['record'])
            return
        assert current['authors'] == part.authors()
        assert action != 'trial'
        step = ed.read(ed.CHECKS/(code+'-Wall.json'))
        job = current['packet']
        assert not job['test'] and ed.digest(ed.CHECKS/(code+'-Wall.json')) == job['checks']
        assert ed.digest(ed.root/(code+'-Wall.step')) == job['source'] == step['step']['sha256']
        rules, tasks = part.installed(ed.root, code, job, step['step']['items'])
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        assert group_check(code, doc, job, rules, None, tasks, False) == current['groups']
        scene_check(code, doc)
        print('Verified endplates', code, doc['sha256'][:16], flush=True)
        return
    assert action in ('trial', 'publish')
    trial = action == 'trial'
    job, rules, clay, jobs = part.packet(ed.root, ed.work, code, trial and not (ed.root/(code+'-Wall.step')).is_file())
    for path_ in (path, ledger):
        retained = prior(path_)
        if not retained.exists():
            os.link(path_, retained)
        assert retained.samefile(path_)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    incoming(code, doc)
    expected = group_check(code, doc, job, rules, clay, jobs, True)
    ed.show(bpy.data.scenes[ed.title(code, 1)])
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(a)
            bpy.ops.wm.open_mainfile(filepath=str(a), load_ui=False, use_scripts=False)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        scene_check(code, doc)
        assert group_check(code, doc, job, rules, clay, jobs, False) == expected
        assert ed.digest(path) == ed.digest(prior(path)) == doc['sha256']
        assert ed.digest(ledger) == ed.digest(prior(ledger)) == old
        if trial:
            print('Wall trial reopened', code, flush=True)
            return
        info = dict(parent=doc['sha256'], record=old, packet=job, groups=expected, authors=part.authors())
        new = dict(doc, wall=info, sha256=ed.digest(a))
        with b.open('x', encoding='utf8') as f:
            json.dump(new, f, ensure_ascii=False, indent=1, allow_nan=False)
        assert ed.read(b) == new
        os.replace(a, path)
        try:
            os.replace(b, ledger)
        except BaseException:
            swap(path, a, info['parent'])
            raise
        assert ed.digest(path) == ed.read(ledger)['sha256']
        print('Issued wall assembly', code, new['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    for code in codes:
        run(code, action)
