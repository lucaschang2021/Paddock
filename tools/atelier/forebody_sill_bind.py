"""Bind the precision rear covers without duplicating any visible panel."""
from pathlib import Path
import io,json,os,subprocess
import bpy
import numpy as np
from forebody_front_field import digest,coordinates
import forebody_cockpit_bind as joint
import forebody_clay_bind as clay
from forebody_cheek import NAME,SHELL
from forebody_bridge import arch

SRC=Path(__file__).resolve().parent
MARK='Rear saddle'
SKIN='Sill source'


def mesh_name(code,key):
    return '%s / saddle / %04d'%(code,key)


def create(root,code):
    if code=='AMR26':return None,{}
    script=SRC/'forebody_sill_packet.py'
    proc=subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(script),str(root),code],
                        stdout=subprocess.PIPE,check=True,cwd=SRC.parents[1],timeout=600)
    pool={}
    with np.load(io.BytesIO(proc.stdout),allow_pickle=False)as data:
        plan=json.loads(data['manifest'].tobytes())
        assert plan['code']==code and plan['script']==digest(script)
        assert plan['source']==digest(root/(code+'-Sill.step'))
        assert plan['checks']==digest(root/'Checks'/(code+'-Sill.json'))
        grey=bpy.data.materials.new('Mount / CAD')
        for rec in plan['jobs']:
            i=rec['id']
            title=mesh_name(code,i)
            m=bpy.data.meshes.new(title)
            assert m.name==title
            v,f,n=(data[str(i)+k]for k in 'vfn')
            pos=v+np.asarray(rec['origin'])
            if rec['part']==SHELL:
                anchor=bpy.data.objects[joint.marker(code,i)]
                assert not anchor.library and anchor[joint.TAG]==i and anchor['Part']==SHELL
                # The datum is baked into five geometry node trees. Keep it
                # verbatim, changing only the geometry relative to that datum.
                pos-=np.asarray(anchor['Centre (mm)'])
                m.materials.append(anchor.data.materials[0])
            else:
                assert rec['part']==NAME
                m.materials.append(grey)
            m.vertices.add(len(v));m.loops.add(f.size);m.polygons.add(len(f))
            m.vertices.foreach_set('co',np.ascontiguousarray(pos*.001,dtype='f').ravel())
            m.loops.foreach_set('vertex_index',f.ravel())
            m.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
            m.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
            m.update(calc_edges=True)
            assert not m.validate(clean_customdata=False) and len(m.edges)*2==f.size
            m.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767.).tolist())
            if rec['part']==SHELL:
                uv=data[str(i)+'uv'].reshape(-1,2)
                assert len(uv)==f.size
                m.attributes.new(joint.CHART,'FLOAT_VECTOR','CORNER')
                m.attributes[joint.CHART].data.foreach_set('vector',np.pad(uv,((0,0),(0,1))).ravel())
                anchor.data=m
                anchor['Enclosed (mm3)']=rec['exact']
                anchor['Facets']=len(f)
                anchor['Surface chart']=json.dumps(rec['map'])
            else:
                m.attributes.new('Heel','FLOAT','POINT')
                m.attributes['Heel'].data.foreach_set('value',np.ones(len(v),dtype='f'))
                pool[i]=m
            m[SKIN]=plan['source']
            m.update()
            assert m.has_custom_normals and rec['triangles']==len(f)
    assert len(pool)==2
    return plan,pool


def reference(root,deck):
    doc=deck['trim']['sill']
    if not doc:return {}
    names={mesh_name(deck['code'],r['id']):r['id'] for r in doc['jobs']if r['part']==NAME}
    with bpy.data.libraries.load(str(root/deck['file']),link=True,relative=False)as (a,b):
        assert set(names)<=set(a.meshes)
        b.meshes=list(names)
    pool={names[m.name]:m for m in b.meshes}
    assert len(pool)==2 and all(m.library and m[SKIN]==doc['source']for m in pool.values())
    return pool


def mark_lids(sc,plan,blank):
    if plan['code']!='MCL40':return
    for r in plan['jobs']:
        if r['part']!=SHELL:continue
        i=r['id']
        master=bpy.data.objects[joint.marker('MCL40',i)]
        assert master['Facets']==r['triangles'] and master.data[SKIN]==plan['source']
        if not blank:
            key=str(r['group'])+'-paint'
            ob,=[o for o in sc.objects if o.get(joint.KEY)==key]
            assert ob['Retain clearance']
            ob['Installed facets']=r['triangles']
        else:
            ob,=[o for o in sc.objects if o.get(clay.ID)==i]
            ob['Source facets']=r['triangles']
            ob['Revised volume (mm3)']=r['exact']
            frame=np.array(ob.matrix_world)[:3,3]
            absolute=(clay.bounds(coordinates(master.data))+np.asarray(master['Centre (mm)'])*.001
                      +np.array([plan['shift'],0.,0.]))
            ob['World seat']=absolute.ravel().tolist()
            ob['Reference bounds']=(absolute-frame).ravel().tolist()


def install(sc,plan,pool,blank=False,film=True,local=True):
    if not plan:
        assert not pool
        return {}
    assert MARK not in sc and len(pool)==2
    if local:mark_lids(sc,plan,blank)
    if blank:
        target=next(o for o in sc.objects if o.get('Part')=='Halo foot')
        mat=target.active_material
    else:
        targets=[o for o in sc.objects if o.get(joint.KEY)=='6-paint']
        if len(targets)!=1:
            targets=[o for o in sc.objects if o.name.startswith('Halo')and o.active_material and
                     ('Livery'in o.name or o.active_material.get('Finish')=='Arch')]
        target,=targets
        mat=arch(sc)if film else target.active_material
    assert mat
    for i,m in pool.items():
        o=bpy.data.objects.new('%04d  '%(i+1)+NAME,m)
        sc.collection.objects.link(o)
        o.material_slots[0].link='OBJECT'
        o.material_slots[0].material=mat
        o[MARK]=i
        o['Part']=NAME
        o['Group']=6
        if blank:
            o.location.x=plan['shift']
        else:
            o.parent=target.parent
            o.matrix_parent_inverse=target.matrix_parent_inverse
            o.matrix_basis=target.matrix_basis
    sc[MARK]=plan['source']
    bpy.context.view_layer.update()
    return examine(sc,plan,blank)


def examine(sc,plan,blank=False):
    if not plan:
        assert MARK not in sc
        return {}
    assert sc[MARK]==plan['source']
    expected={q['id']:q for q in plan['jobs']if q['part']==NAME}
    report={}
    graph=bpy.context.evaluated_depsgraph_get()
    for ob in sc.objects:
        if MARK not in ob:continue
        i=ob[MARK];row=expected[i]
        assert not ob.hide_render and ob.visible_get()
        assert ob.active_material and ob.data[SKIN]==plan['source']
        ev=ob.evaluated_get(graph)
        m=ev.data
        assert len(m.polygons)==row['triangles']and m.has_custom_normals
        assert m.attributes['Heel'].domain=='POINT'
        assert np.max(abs(clay.bounds(coordinates(m))*1000.-row['bounds']))<.002
        if blank:assert abs(ob.matrix_world[0][3]-plan['shift'])<1.e-6
        assert str(i)not in report
        report[str(i)]=len(m.polygons)
    assert len(report)==2
    return report
