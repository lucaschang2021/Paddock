"""Fit the W17 aerials and collars. Preserve the previous assembly."""
from pathlib import Path
import json
import os
import sys

import io, subprocess
import numpy as np
import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_nose_pass import ed, before, safe
from forebody_wall_pass import scene_check
from forebody_fairing_pass import open_scene
from forebody_installation import surface_deck
import forebody_blade_bind as fit


def prior(path):
    assert '-Surface.' in safe(path).name
    code,suffix=path.name.split('-Surface.')
    return safe(before/(code+'-Before'+fit.TITLE+'.'+suffix))


def retain(path):
    stored = prior(path)
    if not stored.exists():
        os.link(path, stored)
    assert stored.samefile(path)
    return stored


def finish(index):
    label,colour,metal,rough,edge={
        6:('Hard black anodise',(.011,.0124,.014),.52,.297,.000075),
        8:('Elastomer collar',(.0067,.0078,.0092),.06,.458,.000041)
    }[index]
    mat=bpy.data.materials.new(fit.CODE+' / '+label)
    mat.use_nodes=True
    mat[fit.TAG]=index
    mat.diffuse_color=(*colour,1.)
    mat.roughness=rough
    mat.metallic=metal
    nt=mat.node_tree
    bs=next(n for n in nt.nodes if n.type=='BSDF_PRINCIPLED')
    for pin,value in (('Base Color',(*colour,1.)),('Roughness',rough),('Metallic',metal),
                      ('Anisotropic',.23 if index==6 else 0.)):
        bs.inputs[pin].default_value=value
    radius=nt.nodes.new('ShaderNodeBevel')
    radius.inputs['Radius'].default_value=edge
    radius.samples=4
    radius.location=(-320,-250)
    nt.links.new(radius.outputs[0],bs.inputs['Normal'])
    return mat


def make(plan,archive):
    from forebody_front_field import hasharr,coordinates,indices
    pool={}
    mats={j:finish(j) for j in (6,8)}
    for row in plan['jobs']:
        i=row['id']
        title=fit.name(row)
        assert title not in bpy.data.objects
        key=str(i)
        mat=mats[8 if row['part']=='Aerial grommet' else 6]
        v,f,n=(archive[key+t] for t in 'vfn')
        assert len(v)==row['vertices'] and len(f)==row['triangles'] and n.size==3*f.size
        v=v*.001
        mesh=bpy.data.meshes.new(title)
        mesh.vertices.add(len(v))
        mesh.loops.add(f.size)
        mesh.polygons.add(len(f))
        mesh.vertices.foreach_set('co',np.ascontiguousarray(v,'f').ravel())
        mesh.loops.foreach_set('vertex_index',f.ravel())
        mesh.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
        mesh.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
        mesh.materials.append(mat)
        mesh.update(calc_edges=True)
        assert not mesh.validate(clean_customdata=False)
        mesh.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767).tolist())
        mesh[fit.TAG]=plan['source']
        mesh.update()
        row.update(position=hasharr(coordinates(mesh)),index=hasharr(indices(mesh)))
        ob=bpy.data.objects.new(title,mesh)
        assert ob.name==title
        ob[fit.PIN]=i
        ob['Part']=row['part']
        ob['Group']=row['group']
        ob['Centre (mm)']=row['origin']
        ob['Facets']=len(f)
        ob['Enclosed (mm3)']=row['exact']
        ob['Net digest']=row['net']
        ob.location=np.array(row['origin'])*.001
        pool[i]=ob
    return pool


def inspect(code,doc,plan,pool=None):
    groups={}
    cache={}
    for k in range(1,6):
        scene=bpy.data.scenes[ed.title(code,k)]
        ed.show(scene)
        if pool:
            if k==5:fit.clay(scene,plan,pool,ed)
            else:fit.mount(scene,plan,pool,cache,ed.replace)
        groups[str(k)]=fit.inspect(scene,plan,k==5)
    assert all(groups[k]==groups['1'] for k in '2345')
    ed.show(bpy.data.scenes[ed.title(code,1)])
    return groups


def prepare(code,doc):
    assert 'silver' in doc and 'service' not in doc
    scene_check(code,doc)
    generator=Path(__file__).with_name('forebody_blade_packet.py')
    cmd=[os.environ['ATELIER_FIT_PY'],'-B',str(generator),str(ed.root)]
    result=subprocess.run(cmd,stdout=subprocess.PIPE,check=True,cwd=generator.parents[2],timeout=600)
    with np.load(io.BytesIO(result.stdout),allow_pickle=False) as archive:
        plan=json.loads(archive['manifest'].tobytes())
        assert plan['code']==fit.CODE and ed.digest(generator)==plan['authors'][generator.name]
        plan['shift']=ed.read(ed.register(code))['shift']
        pool=make(plan,archive)
    del result
    doc['scenes']=fit.registration(doc['scenes'],plan)
    groups=inspect(code,doc,plan,pool)
    scene_check(code,doc)
    return plan,groups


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
    a = safe(ed.root/('.'+fit.BASE+'.pending.blend'))
    assert not a.exists() and not b.exists()
    if 'service' in doc:
        layer = doc['service']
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
        print('Verified aerials', code, doc['sha256'][:16], flush=True)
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
            print('Service trial reopened', code, flush=True)
            return
        record = dict(parent=doc['sha256'], record=old, packet=plan, groups=expected, authors=fit.authors())
        release = dict(doc, service=record, sha256=ed.digest(a))
        fit.validate(ed.root,release)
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
        print('Issued aerials', code, release['sha256'][:16], flush=True)
    finally:
        for temp in (a, b):
            if safe(temp).is_file():
                temp.unlink()


if __name__ == '__main__':
    action, *codes = ed.args[2:]
    assert len(codes) == 1 and codes[0]==fit.CODE
    for code in codes:
        run(code, action)
