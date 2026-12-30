"""W17. Fit the removable shoulder print to the five local scenes.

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
import forebody_silver_paint as fit
import forebody_mantle_bind as bind


def authors():
    return {name:ed.digest(ed.tree/name) for name in (
        'forebody_silver_pass.py','forebody_silver_paint.py','forebody_silver.py',
        'forebody_enamel.py','forebody_fairing_pass.py','forebody_mantle.py',
        'forebody_mantle_fit.py','forebody_mantle_bind.py','forebody_mantle_packet.py')}


def prior(path):
    assert '-Surface.' in safe(path).name
    return safe(before/path.name.replace('-Surface.', '-BeforeSilver.'))


def retain(path):
    stored = prior(path)
    if not stored.exists():
        os.link(path, stored)
    assert stored.samefile(path)
    return stored


def protected():
    """Lock every cockpit insert except the two side rails."""
    import numpy as np
    from hashlib import sha256
    bank = {o[bind.joint.TAG]:o for o in bpy.data.objects if not o.library and bind.joint.TAG in o}
    keep = sha256()
    for i in sorted(set(bank)-set(bind.RAILS)):
        ob = bank[i]
        keep.update(str(i).encode())
        keep.update(np.asarray(ob.matrix_world,dtype='<f').tobytes())
        keep.update(bind.field.coordinates(ob.data).tobytes())
        keep.update(bind.field.indices(ob.data).tobytes())
        keep.update(bind.field.corner(ob.data).tobytes())
    return keep.hexdigest()


def inspect(code, doc, plan, shell, install=False):
    from forebody_fairing_pass import inspect as protection
    assert code=='W17' and plan['source']==fit.identity()
    pool = bind.stored(shell)
    assert protected()==shell['protected']
    groups, reuse = {}, {}
    for i in range(1,6):
        sc = bpy.data.scenes[ed.title(code,i)]
        ed.show(sc)
        if install:
            bind.cage(sc,pool,shell,i==5)
            bind.engine(sc,shell,pool,ed.replace,i==5)
        bind.inspect(sc,shell,i==5)
        assert len(sc.objects)==doc['scenes'][str(i)]['objects']
        if i==5:
            assert fit.TAG not in sc
            continue
        row = fit.apply(sc,code,reuse) if install else fit.check(sc,code)
        assert row == {'Cover':1, 'Shoulder':2}, (code,i,row)
        groups[str(i)] = row
    cover = doc['fairing']
    combined = dict(cover['packet'],protected=shell['newSeatDigest'])
    assert protection(code,doc,combined)==cover['groups']
    assert protected()==shell['protected']
    assert not any(im.is_missing for im in bpy.data.images)
    ed.show(bpy.data.scenes[ed.title(code,1)])
    return groups


def prepare(code, doc):
    from forebody_fairing_pass import inspect as protection, unchanged
    assert code=='W17' and 'fairing' in doc and 'silver' not in doc
    scene_check(code,doc)
    cover = doc['fairing']
    assert protection(code,doc,cover['packet'])==cover['groups']
    plan = dict(code=code,source=fit.identity(),count=len(fit.FOIL))
    _,reg,guide,nose,_ = ed.inventory(code)
    anchor = protected()
    scene = bpy.data.scenes[ed.title(code,1)]
    ed.show(scene)
    shell, _ = bind.prepare(ed.root,scene,reg)
    shell['protected'] = anchor
    shell['newSeatDigest'] = unchanged(code,cover['packet']['jobs'][0]['id'])
    groups = inspect(code,doc,plan,shell,True)
    revised = ed.inspect(code,reg,guide,nose)
    for key,row in revised.items():
        prior = doc['scenes'][key]
        if key=='5':
            for i in bind.RAILS:
                prior['clay']['source'][str(i)] = row['clay']['source'][str(i)]
        else:
            for g in ('3','4'):
                for band in ('paint','8','0'):
                    tag = g+'-'+band
                    prior['seats'][tag] = row['seats'][tag]
        assert all(prior[k]==v for k,v in row.items()), key
    scene_check(code,doc)
    return plan, groups, shell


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
    a = safe(ed.root/('.'+code+'-Silver.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'silver' in doc:
        layer = doc['silver']
        assert ed.digest(prior(path)) == layer['parent']
        assert ed.digest(prior(ledger)) == layer['record']
        if action == 'restore':
            assert ed.digest(path) == doc['sha256'] and ed.digest(ledger) == old
            swap(path, a, layer['parent'])
            swap(ledger, b, layer['record'])
            return
        assert action in ('publish', 'verify') and layer['authors'] == authors()
        open_scene(path)
        assert inspect(code, doc, layer['packet'], layer['mantle']) == layer['groups']
        scene_check(code, doc)
        print('Verified silver', code, doc['sha256'][:16], flush=True)
        return
    assert action in ('trial', 'publish')
    for p in (path, ledger):
        retain(p)
    open_scene(path)
    plan, expected, shell = prepare(code, doc)
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(a)
            open_scene(a)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        scene_check(code, doc)
        assert inspect(code, doc, plan, shell) == expected
        assert ed.digest(path) == ed.digest(prior(path)) == doc['sha256']
        assert ed.digest(ledger) == ed.digest(prior(ledger)) == old
        if action == 'trial':
            print('Silver trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, packet=plan, groups=expected, authors=authors(), mantle=shell)
        release = dict(doc, silver=record, sha256=ed.digest(a))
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
        print('Issued silver', code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    assert codes == ['W17']
    for code in codes:
        run(code, action)
