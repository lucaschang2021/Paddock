"""Replace exactly the four original R26 blades, including the alloy submesh.

The nose rim, the vent lining and every other face in the alloy batch keep
their local UVs, coordinates and split normals. The five new aerofoils use
the same mesh datablocks in the print, clay and linked gallery scenes.
"""
from pathlib import Path
import io,json,subprocess,os
import bpy,bmesh
import numpy as np
from forebody_enamel import srgb
from forebody_front_field import digest,coordinates,indices,corner,attach,hasharr

SCRIPT=Path(__file__).with_name('forebody_screen_packet.py')
TAG='Grille vane'
STAMP='R26 five vane issue'
GROUP='Nose grille blade'


def label(i):return 'R26 / nose screen / %04d'%i


def create(root):
    data=subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(SCRIPT),str(root)],
                        stdout=subprocess.PIPE,check=True,cwd=SCRIPT.parents[2],timeout=540)
    meshes={}
    with np.load(io.BytesIO(data.stdout),allow_pickle=False)as archive:
        plan=json.loads(archive['manifest'].tobytes())
        verify(root,plan)
        for row in plan['jobs']:
            i=row['id']
            v,f,n=(archive[str(i)+k]for k in 'vfn')
            m=bpy.data.meshes.new(label(i))
            assert m.name==label(i) and row['error']<.0015
            m.vertices.add(len(v));m.loops.add(f.size);m.polygons.add(len(f))
            m.vertices.foreach_set('co',np.ascontiguousarray(v*.001,dtype='f').ravel())
            m.loops.foreach_set('vertex_index',np.ascontiguousarray(f).ravel())
            m.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
            m.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
            m.materials.append(None)
            m.update(calc_edges=True)
            assert 2*len(m.edges)==f.size and not m.validate(clean_customdata=False)
            m.normals_split_custom_set(n.tolist())
            m.update()
            assert m.has_custom_normals and len(m.polygons)==row['triangles']
            m[STAMP]=plan['source']
            m['Net digest']=row['net']
            m['STEP volume mm3']=row['volume']
            meshes[i]=m
    return plan,meshes


def verify(root,plan):
    assert plan['code']=='R26'and plan['script']==digest(SCRIPT)
    assert plan['source']==digest(root/'R26-Screen.step')
    assert plan['checks']==digest(root/'Checks/R26-Screen.json')
    assert len(plan['jobs'])==5


def library(root,deck):
    plan=deck['tip']['screen']
    verify(root,plan)
    names={label(r['id']):r['id']for r in plan['jobs']}
    with bpy.data.libraries.load(str(root/deck['file']),link=True,relative=False)as (src,dst):
        assert set(names)<=set(src.meshes)
        dst.meshes=list(names)
    frame={names[m.name]:m for m in dst.meshes}
    assert len(frame)==5 and all(m.library and m[STAMP]==plan['source']for m in frame.values())
    return frame


def locate(points):
    xyz=points.astype('d')*1000.
    x,y,z=xyz.T
    return ((x> -2904.21)&(x< -2895.79)&(abs(y)>2.55)&(abs(y)<11.64)&(z>211.94)&(z<228.93))


def release(base,roi):
    assert int(roi.sum())==288 and not base.shape_keys
    tri=indices(base).reshape(-1,3)
    affected=roi[tri]
    assert np.all(affected[:,0]==affected[:,1])and np.all(affected[:,0]==affected[:,2])
    removed=affected[:,0]
    assert removed.sum()==4*92
    keep=~affected.ravel()
    source=coordinates(base)
    # The source paint batches are glTF shells with independent planar caps.
    # Verify the locations of all four closed rings. No liner is eligible.
    y=source[roi,1]*1000.
    assert all(np.sum(abs(y-k)<.99)==72 for k in (-10.65,-3.55,3.55,10.65))
    remap=np.cumsum(~roi)-1
    m=base.copy()
    bm=bmesh.new()
    try:
        bm.from_mesh(m)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm,geom=[bm.verts[int(i)]for i in np.flatnonzero(roi)],context='VERTS')
        bm.to_mesh(m)
    finally:bm.free()
    m.update()
    assert np.array_equal(coordinates(m),source[~roi])
    assert np.array_equal(indices(m),remap[tri[~removed].ravel()])
    normals=corner(base)[keep]
    m.normals_split_custom_set(normals)
    m.update()
    assert np.min(np.sum(corner(m)*normals,axis=1))>.99998
    assert list(m.materials)==list(base.materials)and len(m.uv_layers)==len(base.uv_layers)
    for old,new in zip(base.uv_layers,m.uv_layers,strict=True):
        def uv(layer):
            u=np.empty((len(layer.data),2),'f')
            layer.data.foreach_get('uv',u.ravel())
            return u
        assert np.array_equal(uv(new),uv(old)[keep])
    m['Only blades removed']=4
    return m


def anodised():
    key='R26 / grille / bright cut edge'
    if key in bpy.data.materials:return bpy.data.materials[key]
    metal=bpy.data.materials.new(key)
    metal.use_nodes=True
    metal.diffuse_color=srgb('77787c')
    p,=[n for n in metal.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
    p.inputs['Base Color'].default_value=metal.diffuse_color
    p.inputs['Metallic'].default_value=.73
    p.inputs['Roughness'].default_value=.294
    p.inputs['Coat Weight'].default_value=.146
    p.inputs['Coat Roughness'].default_value=.176
    return metal


def mount(sc,plan,frame,replace,blank=False,pool=None):
    if pool is None:pool={}
    assert STAMP not in sc
    if blank:
        old=[o for o in sc.objects if o.get('Part')==GROUP and not o.hide_render]
        assert len(old)==4
        anchor=old[0]
        mat=anchor.active_material
    else:
        found=[]
        for ob in sc.objects:
            if ob.type!='MESH'or ob.hide_render or not ob.name.startswith('Chassis'):continue
            hit=locate(coordinates(ob.data))
            if hit.sum()==288:found.append((ob,hit))
        assert len(found)==1,(sc.name,[o.name for o,_ in found])
        prior,roi=found[0]
        anchor=prior.copy()
        key=prior.data
        if key not in pool:pool[key]=release(key,roi)
        attach(anchor,pool[key])
        anchor['Inlet cut']=4
        replace(sc.collection,{prior:anchor},'Grille')
        mat=anodised()
    assert mat
    jobs={}
    for row in plan['jobs']:
        i=row['id']
        ob=bpy.data.objects.new(row['title'],frame[i])
        ob.material_slots[0].link='OBJECT'
        ob.material_slots[0].material=mat
        ob[TAG]=i
        ob['Part']=GROUP
        ob['Group']=row['group']
        ob['Centre mm']=row['centre']
        ob['Net digest']=row['net']
        ob['Enclosed volume (mm3)']=row['volume']
        ob['Mesh volume (mm3)']=row['estimated']
        if blank:
            ob.location.x=plan['shift']
            if row['original']:
                source,=[q for q in old if q.name.startswith('%04d  '%(i+1))]
                jobs[source]=ob
            else:
                sc.collection.objects.link(ob)
        else:
            sc.collection.objects.link(ob)
            ob.parent=anchor.parent
            ob.matrix_parent_inverse=anchor.matrix_parent_inverse
            ob.matrix_basis=anchor.matrix_basis
    if blank:
        assert len(jobs)==4
        replace(sc.collection,jobs,'Grille')
    bpy.context.view_layer.update()
    sc[STAMP]=plan['source']
    return inspect(sc,plan,blank)


def inspect(sc,plan,blank=False):
    assert sc[STAMP]==plan['source']
    row={r['id']:r for r in plan['jobs']}
    result={}
    for ob in sc.objects:
        if TAG not in ob:continue
        i=ob[TAG]
        m=ob.data
        assert m[STAMP]==plan['source'] and ob['Net digest']==row[i]['net']
        assert ob.active_material and not ob.hide_render and ob.visible_get()
        assert m.has_custom_normals and len(m.polygons)==row[i]['triangles']
        assert str(i)not in result
        p=coordinates(m)*1000.
        assert np.max(np.abs(np.array([p.min(0),p.max(0)])-row[i]['bounds']))<.001
        if blank:assert abs(ob.matrix_world[0][3]-plan['shift'])<1.e-6
        else:assert ob.active_material==anodised()
        result[str(i)]=dict(faces=len(m.polygons),xyz=hasharr(p),loops=hasharr(indices(m)))
    assert len(result)==5
    if not blank:
        patch,=[ob for ob in sc.objects if ob.get('Inlet cut')==4]
        assert not locate(coordinates(patch.data)).any()
    return result
