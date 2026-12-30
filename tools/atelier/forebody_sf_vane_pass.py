"""Install the swept vanes and remachined intake. Keep a reversible pair of hard links."""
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
import forebody_wall_bind as wall
import forebody_sf_vane_bind as fit


def prior(path):
    assert '-Surface.' in safe(path).name
    code,suffix=path.name.split('-Surface.')
    return safe(before/(code+'-Before'+fit.title(code)+'.'+suffix))


def retain(path):
    stored = prior(path)
    if not stored.exists():
        os.link(path, stored)
    assert stored.samefile(path)
    return stored


def facet(asset,job):
    """Re-seat degenerate ears at the flat end of the turned SF-26 tip.

    A 0.24 micrometre step in float32 X is enough to make three adjacent
    cap triangles collinear. Peel inwards from a coplanar neighbour. The
    whole strip cannot be fixed in one arbitrary face-order traversal.
    """
    import numpy as np
    if job['local'] not in (250,252):
        return asset
    stem=str(job['local'])+'_now_'
    p,f,n,m=(asset[stem+k] for k in 'PFNM')
    q=p.astype('f').astype('d')
    faces=f.copy().reshape(-1,3)
    ns=n.reshape(-1,3,3)
    def signed(t,axes):
        a,b,c=q[t].transpose(1,0,2)
        return (np.cross(b-a,c-a)*axes).sum(axis=1)
    axes=ns.mean(axis=1)
    bad=np.flatnonzero(signed(faces,axes)<=1.e-14)
    count=len(bad)
    assert count<=6
    while len(bad):
        choices=[]
        for i in bad:
            ids=faces[i]
            nb=(np.isin(faces,ids).sum(axis=1)==2)&(m==m[i])
            for j in np.flatnonzero(nb):
                if j in bad or np.max(abs(ns[[i,j]]-axes[i]))>1.e-7:
                    continue
                v=q[faces[[i,j]]].reshape(-1,3)
                if np.max(abs((v-v[0])@axes[i]))>1.e-10:
                    continue
                start,=np.flatnonzero(~np.isin(ids,faces[j]))
                c,a,b=np.roll(ids,-int(start))
                u,=np.flatnonzero(faces[j]==b)
                assert faces[j,(u+1)%3]==a
                d=faces[j,(u+2)%3]
                pair=np.array([[c,a,d],[d,b,c]])
                margin=min(signed(pair,axes[[i,j]]))
                if margin>1.e-14:
                    choices.append((margin,i,j,pair))
        assert choices,(job['local'],bad)
        _,i,j,pair=max(choices,key=lambda r:r[0])
        faces[[i,j]]=pair
        prior=len(bad)
        bad=np.flatnonzero(signed(faces,axes)<=1.e-14)
        assert len(bad)==prior-1
    # The boundary and orientation of every cap edge are invariants.
    links=np.sort((faces.astype('i8')*len(q)+np.roll(faces,-1,axis=1)).ravel())
    reverse=np.sort((faces.astype('i8')*len(q)+np.roll(faces,1,axis=1)).ravel())
    assert np.array_equal(links,reverse) and np.min(np.diff(links))>0
    print('Reseated planar tip',job['local'],count,flush=True)
    data={key:asset[key] for key in asset.files if key.startswith(str(job['local'])+'_')}
    data[stem+'F']=faces.ravel()
    return data


def clay_tools():
    from types import SimpleNamespace
    def rebuild(old,job,z):
        return ed.edition.rebuild(old,job,facet(z,job))
    local=SimpleNamespace(rebuild=rebuild,normals=ed.edition.normals)
    return SimpleNamespace(clay=ed.clay,edition=local,replace=ed.replace)


def inspect(code, doc, plan, apply=False):
    assert code==plan['code']
    jobs=fit.jobs(ed.root,plan)
    rules=fit.fields(ed.root,plan)
    groups,reuse={},{}
    blank=Path(ed.args[1]).resolve()/'profile'/(fit.label(code)+'Clay.npz')
    if apply:
        assert ed.digest(blank)==plan['white']
    for i in range(1,6):
        sc=bpy.data.scenes[ed.title(code,i)]
        ed.show(sc)
        if i==5:
            result=wall.clay(sc,jobs,[blank],clay_tools(),install_now=apply)
        else:
            if apply:
                fit.apply(sc,rules,ed.replace,reuse)
            result=fit.inspect(sc,rules)
            if 'entryLip' in doc:
                assert fit.lip.inspect(sc,code)==doc['entryLip']['groups'][str(i)]
        groups[str(i)]=result
    assert all(groups[k]==groups['1'] for k in '234')
    return groups


def prepare(code,doc):
    assert 'vanes' not in doc and 'board' in doc and 'induction' in doc and code in fit.MODELS
    scene_check(code,doc)
    plan=ed.read(Path(ed.args[1]).resolve()/'checks'/(fit.label(code)+'Packet.json'))
    result=inspect(code,doc,plan,True)
    scene_check(code,doc)
    return plan,result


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
    a = safe(ed.root/('.'+fit.label(code)+'.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'vanes' in doc:
        layer = doc['vanes']
        assert ed.digest(prior(path)) == layer['parent']
        assert ed.digest(prior(ledger)) == layer['record']
        if action == 'restore':
            assert ed.digest(path) == doc['sha256'] and ed.digest(ledger) == old
            swap(path, a, layer['parent'])
            swap(ledger, b, layer['record'])
            return
        assert action in ('publish', 'verify') and layer['authors'] == fit.authors()
        open_scene(path)
        assert inspect(code, doc, layer['packet']) == layer['groups']
        scene_check(code, doc)
        print('Verified vanes', code, doc['sha256'][:16], flush=True)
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
            print('Vane trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, packet=plan, groups=expected, authors=fit.authors())
        release = dict(doc, vanes=record, sha256=ed.digest(a))
        with b.open('x', encoding='utf8') as f:
            json.dump(release, f, ensure_ascii=False, indent=1, allow_nan=False)
        assert ed.read(b) == release
        os.replace(a, path)
        try:
            os.replace(b, ledger)
            assert surface_deck(ed.root, code) == release
        except BaseException:
            swap(path, a, record['parent'])
            if ed.digest(ledger)!=old:
                swap(ledger,b,old)
            raise
        print('Issued vanes', code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    assert len(codes) == 1 and codes[0] in fit.MODELS
    for code in codes:
        run(code, action)
