"""Local replacement of W17 receiver blades in the four body scenes and rig."""
from pathlib import Path
import copy
import numpy as np
from forebody_index import read,digest

CODE='W17'
TITLE='Aerials'
BASE=CODE+'-'+TITLE
TAG='W17 aerial assembly'
PIN='W17 station'
RESIDUE='W17 original lens returns'
HARDWARE=(879,880,881,882,1702,1703)
HERE=Path(__file__).resolve().parent


def authors():
    return {p.name:digest(p) for p in (Path(__file__),HERE/'forebody_blade_pass.py')}


def registration(rows,packet):
    result=copy.deepcopy(rows)
    for k,row in result.items():
        row['objects']+=2 if k=='5' else 6
    return result


def validate(root,deck):
    layer=deck['service']
    p=layer['packet']
    assert deck['code']==p['code']==CODE and layer['authors']==authors()
    target=root/'Checks'/(BASE+'.json')
    cad=read(target)
    assert digest(target)==p['checks'] and digest(root/cad['file'])==p['source']==cad['sha256']
    assert [q['id'] for q in p['jobs']]==list(HARDWARE)
    for a,b in zip(p['jobs'],cad['items'],strict=True):
        assert all(a[k]==b[k] for k in ('id','part','net','replace','local','material','group'))
        assert a['fallbackCount']==0 and a['error']<.00155
        assert abs(a['exact']/b['volume']-1.)<.0000021
    for doc in (p,cad):
        for name,h in doc['authors'].items():
            assert Path(name).name==name and digest(HERE/name)==h,name
    groups=layer['groups']
    assert set(groups)==set('12345')
    assert all(groups[k]==groups['1'] for k in '2345')


def name(row):
    return CODE+' / TV / '+str(row['id'])+' '+row['part']


def retain(base,rule):
    import bpy
    from forebody_front_field import coordinates,indices,corner,hasharr
    # The two lens surrounds, camera fasteners and optical ports share
    # this batch. Keep only the exact complement of the old four pieces.
    v=coordinates(base)
    f=indices(base).reshape(-1,3)
    lo,hi=rule['start'],rule['end']
    assert [len(v),len(f)]==rule['dims']
    inside=(np.arange(len(v))>=lo)&(np.arange(len(v))<hi)
    assert np.array_equal(inside,(v[:,2]>1.0799)&(v[:,2]<1.104)&(abs(v[:,1])<.017))
    keep=~inside[f]
    assert np.array_equal(keep.any(1),keep.all(1))
    keep=keep.all(1)
    assert np.count_nonzero(~keep)==rule['count']
    ids=np.cumsum(~inside,dtype='i')-1
    faces=ids[f[keep]]
    normals=corner(base).reshape(-1,3,3)[keep].reshape(-1,3)
    assert not base.color_attributes
    m=bpy.data.meshes.new('TV / Lens flanges')
    m.from_pydata(v[~inside].tolist(),[],faces.tolist(),shade_flat=False)
    for mat in base.materials:m.materials.append(mat)
    for tag,dtype in (('material_index','i'),('use_smooth','?')):
        a=np.empty(len(f),dtype)
        base.polygons.foreach_get(tag,a)
        m.polygons.foreach_set(tag,a[keep])
    for layer in base.uv_layers:
        a=np.empty((len(f),3,2),'f')
        layer.uv.foreach_get('vector',a.ravel())
        new=m.uv_layers.new(name=layer.name,do_init=False)
        new.uv.foreach_set('vector',a[keep].ravel())
    m.update()
    assert not m.validate(clean_customdata=False)
    m.normals_split_custom_set(normals.tolist())
    m.update()
    assert np.array_equal(coordinates(m),v[~inside])
    assert np.array_equal(indices(m),faces.ravel())
    assert np.min((corner(m)*normals).sum(1))>.9999
    m[RESIDUE]=hasharr(v[~inside])
    return m


def mount(scene,p,pool,cache,replace=None):
    import bpy
    if replace is None:
        from forebody_installation import replace
    from forebody_fixture_bind import endpoint
    from forebody_front_field import attach
    r=p['rule']
    old=endpoint(scene,dict(name=r['key'],dims=r['dims'],ids=np.array(r['ids']),
                            old=np.array(r['xyz'])),False)
    assert not old.modifiers
    if old.data not in cache:cache[old.data]=retain(old.data,r)
    obj=old.copy()
    attach(obj,cache[old.data])
    assert old.active_material==obj.active_material
    replace(scene.collection,{old:obj},'Lens returns')
    roots=[g for g in scene.collection.children if g.name.endswith(' • Vehicle')]
    dest=roots[0] if len(roots)==1 else scene.collection
    assert not dest.library
    for i in HARDWARE:
        dest.objects.link(pool[i])
    bpy.context.view_layer.update()
    assert old not in set(scene.objects)


def clay(scene,p,pool,ed):
    import bpy
    from mathutils import Matrix,Vector
    from forebody_front_field import coordinates
    scene.frame_set(1)
    ed.show(scene)
    jobs=p['jobs']
    old={r['id']:ed.clay.component(scene,r) for r in jobs if r['replace']}
    swaps={}
    for j,r in enumerate(jobs):
        i=r['id']
        ref=old[i] if i in old else old[HARDWARE[j-4]]
        # Keep the original parents and local motion tracks. Express
        # the exact geometry in the local space of the retained socket.
        assert ref.active_material and all(m.type=='BEVEL' for m in ref.modifiers)
        pose=ref.matrix_world.copy()
        mesh=pool[i].data.copy()
        part=ref.copy()
        # The turn at the new top is already modeled. Retain only the
        # narrow end break on the flat, removable white display part.
        for modifier in part.modifiers:
            modifier.width=.000045
        offset=Vector(r['origin'])*.001
        offset.x+=p['shift']
        transform=pose.inverted() @ Matrix.Translation(offset)
        assert transform.to_3x3().determinant()>0
        mesh.transform(transform)
        mesh.materials.clear()
        mesh.materials.append(ref.active_material)
        part.data=mesh
        part.name='Clay / '+r['title']
        part[PIN]=i
        part['Part']=r['part']
        part['Front STEP']=i
        part['Net digest']=r['net']
        part['Original part ID']=r['title']
        part['Enclosed volume (mm3)']=r['exact']
        part['Mesh volume (mm3)']=r['mesh']
        r['clayPose']=np.asarray(pose).tolist()
        if r['replace']:
            swaps[ref]=part
        else:
            scene.collection.objects.link(part)
    ed.replace(scene.collection,swaps,'TV aerials')
    ed.show(scene)
    assert all(ob not in set(scene.objects) for ob in old.values())


def inspect(scene,p,blank=False):
    import bpy
    from forebody_front_field import coordinates,indices,hasharr
    if blank:scene.frame_set(1)
    bpy.context.view_layer.update()
    dg=bpy.context.evaluated_depsgraph_get()
    objects=[ob for ob in scene.objects if PIN in ob]
    assert len(objects)==6 and {ob[PIN] for ob in objects}==set(HARDWARE)
    if not blank:
        rim,=[o for o in scene.objects if o.type=='MESH' and RESIDUE in o.data]
        assert rim.visible_get() and rim.data[RESIDUE]==hasharr(coordinates(rim.data))
        assert len(rim.evaluated_get(dg).data.polygons)==p['rule']['dims'][1]-p['rule']['count']
    record={}
    for r in p['jobs']:
        i=r['id']
        ob,=[o for o in objects if o[PIN]==i]
        assert ob.visible_get() and not ob.hide_render and ob.active_material
        mesh=ob.data
        assert mesh[TAG]==p['source'] and mesh.has_custom_normals
        assert ob['Part']==r['part'] and ob['Net digest']==r['net']
        assert len(mesh.polygons)==r['triangles']
        shown=ob.evaluated_get(dg).data
        if blank and ob.modifiers:
            assert all(m.type=='BEVEL' and abs(m.width-.000045)<1.e-8 for m in ob.modifiers)
            assert len(shown.polygons)>=r['triangles']
        else:assert len(shown.polygons)==r['triangles']
        assert 2*len(mesh.edges)==3*r['triangles'] and r['index']==hasharr(indices(mesh))
        world=np.asarray(ob.matrix_world)
        if blank:
            assert np.max(abs(world-r['clayPose']))<.00000025
            original=bpy.data.objects[name(r)].data
            w=coordinates(mesh)@world[:3,:3].T+world[:3,3]
            target=coordinates(original)+np.array(r['origin'])*.001+[p['shift'],0.,0.]
            assert np.max(abs(w-target))<.00000065
        else:
            expected=np.eye(4)
            expected[:3,3]=np.array(r['origin'])*.001
            assert np.max(abs(world-expected))<.00000016
            assert hasharr(coordinates(mesh))==r['position']
        record[str(i)]=dict(facets=len(mesh.polygons),net=r['net'],wiring=r['index'])
    if blank:scene.frame_set(31)
    return record


def linked(scene,root,deck):
    import bpy
    layer=deck['service']
    p=layer['packet']
    names=[name(r) for r in p['jobs']]
    with bpy.data.libraries.load(str(root/deck['file']),link=True,relative=False) as (src,dst):
        assert set(names)<=set(src.objects)
        dst.objects=names
    assert all(o.library and o.data.library for o in dst.objects)
    pool={o[PIN]:o for o in dst.objects}
    mount(scene,p,pool,{})
    assert inspect(scene,p)==layer['groups']['1']
    print('W17 / three aerial feet mounted',flush=True)
