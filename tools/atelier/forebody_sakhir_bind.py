"""Apply the small, linked Bahrain option. No change to the two race libraries."""
from pathlib import Path
import numpy as np
from forebody_front_field import read, digest, coordinates, indices, corner, attach, hasharr

BASE = 'Sakhir'
PIN = 'Sakhir fitting'
TAG = 'Sakhir intake foil'
HERE = Path(__file__).resolve().parent
CODES = ('RB22', 'VF-26')


def authors():
    return {n:digest(HERE/n) for n in ('forebody_sakhir_packet.py',
            'forebody_sakhir_bind.py','forebody_sakhir_pass.py','forebody_throat_bind.py')}


def blank(mesh, rule):
    """Remove only complete old solids and remap every retained corner and face."""
    import bpy
    v = coordinates(mesh)
    f = indices(mesh).reshape(-1,3)
    assert not mesh.color_attributes and [len(v),len(f)] == rule['dims']
    discard = np.zeros(len(v), bool)
    for a,b in rule['drop']:
        discard[a:b] = True
    keep = ~discard[f]
    assert np.array_equal(keep.all(1),keep.any(1))
    keep = keep.all(1)
    assert discard.sum()==2800 and np.count_nonzero(~keep)==rule['count']==5272
    assert (v[discard,2]>.968).all() and (v[discard,2]<1.001).all()
    assert (v[discard,0]>.098).all() and (v[discard,0]<.172).all()
    anchor = v[~discard]
    faces = (np.cumsum(~discard, dtype='i')-1)[f[keep]]
    normals = corner(mesh).reshape(-1,3,3)[keep].reshape(-1,3)
    m = bpy.data.meshes.new('RB22 / Sakhir / retained hardware')
    m.from_pydata(anchor.tolist(),[],faces.tolist(),shade_flat=False)
    for mat in mesh.materials:
        m.materials.append(mat)
    for tag,dtype in (('material_index','i'),('use_smooth','?')):
        flags = np.empty(len(f),dtype)
        mesh.polygons.foreach_get(tag,flags)
        m.polygons.foreach_set(tag,flags[keep])
    for layer in mesh.uv_layers:
        a = np.empty((len(f),3,2),'f')
        layer.uv.foreach_get('vector',a.ravel())
        target = m.uv_layers.new(name=layer.name,do_init=False)
        target.uv.foreach_set('vector',a[keep].ravel())
    m.update()
    assert not m.validate(clean_customdata=False)
    m.normals_split_custom_set(normals.tolist())
    m.update()
    assert np.array_equal(coordinates(m),anchor) and np.array_equal(indices(m),faces.ravel())
    assert np.min((corner(m)*normals).sum(1)) > .999965
    return m


def identify(scene, rule):
    from forebody_fixture_bind import endpoint
    ob = endpoint(scene,dict(name=rule['name'],dims=rule['dims'],ids=np.array(rule['ids']),
                             old=np.array(rule['xyz'])),False)
    assert not ob.hide_render
    assert all(m.type=='NODES' and m.name=='Original sections' for m in ob.modifiers)
    return ob


def mount(scene, plan, pool, replace, cache, clay=False):
    import bpy
    assert TAG not in scene
    code = plan['code']
    rule = plan['rule']
    before = set(scene.objects)
    if clay:
        old = [o for o in scene.objects if o.get('Part')=='Airbox horn' and o.get('Group')==5]
        assert len(old)==(2 if code=='RB22' else 0)
        for ob in old:
            assert not ob.hide_render
        if old:
            # Preserve each side's station and its collection membership.
            swap = {}
            for ob in old:
                cy = np.mean([(ob.matrix_world@v.co).y for v in ob.data.vertices])
                target, = [o for o in pool.values() if o.location.y*cy>0.]
                swap[ob] = target
            assert set(swap.values())==set(pool.values())
            replace(scene.collection,swap,code+' test')
    else:
        ob = identify(scene,rule)
        old = []
        if rule['drop']:
            assert code=='RB22'
            old = [ob]
            bpy.context.view_layer.update()
            graph = bpy.context.evaluated_depsgraph_get()
            original = ob.evaluated_get(graph).data
            old_faces = len(original.polygons)
            old_vertices = coordinates(original)
            if not cache:
                newmesh = blank(ob.data,rule)
                cache['main'] = newmesh
                rule.update(retained=newmesh.name,
                            position=hasharr(coordinates(newmesh)),index=hasharr(indices(newmesh)))
            newmesh = cache['main']
            assert hasharr(coordinates(newmesh))==rule['position']
            assert hasharr(indices(newmesh))==rule['index']
            new = ob.copy()
            attach(new,newmesh)
            assert ob.active_material==new.active_material
            replace(scene.collection,{ob:new},code+' test')
            bpy.context.view_layer.update()
            revised = new.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            after = coordinates(revised)
            assert old_faces-len(revised.polygons)==rule['count'],(old_faces,len(revised.polygons))
            # The stock node group re-inserts other cut sections. Its output
            # must be identical everywhere outside the two complete horns.
            stock = coordinates(ob.data)
            horns = np.vstack([stock[first:end] for first,end in rule['drop']])
            assert len(horns)==2800
            def ordered(q):
                return q[np.lexsort(q.T)]
            assert np.array_equal(ordered(old_vertices),ordered(np.vstack((after,horns)))),(
                len(horns),len(old_vertices),len(after))
        # All course and survey bodies are registered in chassis space.
        assert np.max(np.abs(np.array(ob.matrix_world)-np.eye(4)))<.00001
    if not clay or not old:
        anchors = [g for g in scene.collection.children if g.name.endswith(' • Vehicle') and not g.library]
        parent = anchors[0] if len(anchors)==1 else scene.collection
        for part in pool.values():
            parent.objects.link(part)
    bpy.context.view_layer.update()
    after = set(scene.objects)
    assert before-after==set(old) and set(pool.values())<=after
    assert len(after)==len(before)+(0 if clay and old else 2)
    scene[TAG] = plan['source']
    return inspect(scene, plan, clay)


def inspect(scene, plan, clay=False):
    assert scene.get(TAG)==plan['source']
    if clay:
        assert not any(o.get('Part')=='Airbox horn' for o in scene.objects)
    parts = {o[PIN]:o for o in scene.objects if PIN in o}
    assert set(parts)=={r['id'] for r in plan['jobs']}
    for r in plan['jobs']:
        ob = parts[r['id']]
        assert not ob.hide_render and ob.data.has_custom_normals
        assert ob.data[TAG]==plan['source'] and ob.name==r['clayObject' if clay else 'object']
        assert hasharr(coordinates(ob.data))==r['position']
        assert hasharr(indices(ob.data))==r['index']
        offset = [plan['shift']*1000 if clay else 0.,0.,0.]
        assert abs(np.array(ob.location)*1000-r['origin']-offset).max()<.00027
    return dict(parts=sorted(parts),objects=len(scene.objects),clay=clay,
                triangles=sum(len(q.data.polygons) for q in parts.values()))


def install(scene,root,code,sha):
    """Only used by the survey lens. Other images retain the race specification."""
    import bpy
    from forebody_installation import replace
    record = read(root/'Checks'/(BASE+'.json'))
    assert code in CODES and record['authors']==authors()
    p = record['packets'][code]
    assert p['checks']==digest(root/'Checks'/(code+'-Sakhir.json'))
    assert p['source']==sha==digest(root/(code+'-Sakhir.step'))
    path = root/record['file']
    assert digest(path)==record['sha256']
    names = [r['object'] for r in p['jobs']]
    with bpy.data.libraries.load(str(path),link=True,relative=False) as (src,dst):
        assert set(names)<=set(src.objects)
        dst.objects=names
        if p['rule']['drop']:
            dst.meshes=[p['rule']['retained']]
    pool = {o[PIN]:o for o in dst.objects}
    cache = {'main':dst.meshes[0]} if p['rule']['drop'] else {}
    if code=='VF-26':
        import forebody_throat_bind as inlet
        scoop=inlet.load(root,'Scoop')
        assert scoop['plan']==p['profile']
        inlet.apply(scene,scoop,replace,{})
        assert inlet.inspect(scene,scoop)==p['profiles']['paint']
    report = mount(scene,p,pool,replace,cache)
    print('Bahrain / survey',code,report,flush=True)
