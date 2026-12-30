"""Fit the signed liners into the editable masters and every studio lens."""
from pathlib import Path
import bpy
import numpy as np
import io,json,os,subprocess
from forebody_front_field import digest,coordinates
from forebody_cockpit_bind import Interface,locate,CHART
import forebody_clay_bind as clay

SRC=Path(__file__).resolve().parent
INDEX='Inlay datum'
NEW='Cockpit trim'
COUNT='Trim facets'


def label(code,i):
    return '%s / cockpit / %04d'%(code,i)


def create(root,code):
    script=SRC/'forebody_liner_packet.py'
    process=subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(script),str(root),code],
                           check=True,stdout=subprocess.PIPE,cwd=SRC.parents[1],timeout=600)
    refs={}
    with np.load(io.BytesIO(process.stdout),allow_pickle=False)as archive:
        reg=json.loads(archive['manifest'].tobytes())
        assert reg['code']==code and reg['script']==digest(script)
        assert digest(root/(code+'-Inlay.step'))==reg['source']
        assert digest(root/'Checks'/(code+'-Inlay.json'))==reg['checks']
        grey=bpy.data.materials.new('Cockpit / CAD')
        for row in reg['jobs']:
            i=row['id']
            v,f,n=(archive[str(i)+k]for k in 'vfn')
            mesh=bpy.data.meshes.new(label(code,i)+' / '+row['part'])
            mesh.vertices.add(len(v));mesh.loops.add(f.size);mesh.polygons.add(len(f))
            mesh.vertices.foreach_set('co',np.ascontiguousarray(v*.001).ravel())
            mesh.loops.foreach_set('vertex_index',np.ascontiguousarray(f).ravel())
            mesh.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
            mesh.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
            mesh.materials.append(grey);mesh.update(calc_edges=True)
            assert not mesh.validate(clean_customdata=False)and 2*len(mesh.edges)==f.size
            mesh.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767.).tolist())
            if 'map'in row:
                uv=archive[str(i)+'uv'].reshape(-1,2)
                assert len(uv)==f.size
                mesh.attributes.new(CHART,'FLOAT_VECTOR','CORNER')
                mesh.attributes[CHART].data.foreach_set('vector',np.pad(uv,((0,0),(0,1))).ravel())
            mesh.update()
            assert mesh.has_custom_normals and row['triangles']==len(f)
            o=bpy.data.objects.new(label(code,i),mesh)
            assert o.name==label(code,i)
            if 'map'in row:o['Surface chart']=json.dumps(row['map'])
            o[INDEX]=i
            o['Part']=row['part']
            o['Centre (mm)']=row['origin']
            o['Facets']=row['triangles']
            o['Volume (mm3)']=row['exact']
            o.hide_render=o.hide_select=True
            refs[i]=o
    assert len(refs)==6
    return reg,refs


def reference(root,deck):
    info=deck['trim']['plan']
    names=[label(deck['code'],row['id'])for row in info['jobs']]
    with bpy.data.libraries.load(str(root/deck['file']),link=True,relative=False)as (lib,local):
        assert set(names)<=set(lib.objects)
        local.objects=names
    pool={ob[INDEX]:ob for ob in local.objects}
    assert len(pool)==6 and all(o.library and o.hide_render and not o.users_collection for o in pool.values())
    return pool


def change_clay(sc,plan,pool):
    assignments={}
    for r in plan['jobs']:
        i=r['id']
        old=clay.component(sc,r)
        ob=old.copy()
        transform=np.asarray(old.matrix_world,dtype=float)
        assert np.allclose(transform[:3,:3],np.eye(3),atol=1.e-7,rtol=0.)
        off=np.array([plan['shift'],0.,0.])-transform[:3,3]
        tree=Interface(ob,NEW)
        anchor=pool[i]
        skin=tree.solid(anchor,1,0,off)
        skin=tree.material(skin,anchor.data.materials[0],old.active_material,3,0)
        tree.tie(clay.replace_slot(tree,skin,old),tree.result.inputs[0])
        for mod in list(ob.modifiers)[:-1]:
            # The old approximate seat at the tub is redundant. The
            # installed surfaces have been cut and checked in CAD.
            if mod.type=='BOOLEAN':
                assert r['part']=='Cockpit liner'and mod.operation=='DIFFERENCE'
                assert mod.object and mod.object.get('Part')=='Survival cell and nose'
            else:assert mod.type=='BEVEL',mod.type
            ob.modifiers.remove(mod)
        ob[NEW]=str(i)
        ob[COUNT]=anchor['Facets']
        assignments[old]=ob
    return assignments


def change_print(sc,plan,pool):
    # A detached original equipment part is no longer in the lining
    # bucket on the studio GLBs. Use local counts for candidate selection
    # only. locate still requires the exact face hash on both strips.
    lining,=[o.data for o in sc.objects if o.type=='MESH'and not o.hide_render and
             o.name.startswith('Chassis')and 'Inner lining' in o.name]
    records=[dict(p,verts=len(lining.vertices),faces=len(lining.polygons))
             if p['type']==8 else p for p in plan['panels']]
    placed=locate(sc,dict(plan,panels=records))
    graph=bpy.context.evaluated_depsgraph_get()
    assignments={}
    assert len(placed)==2
    for old,key,frames,detached,kind in placed:
        assert not detached and not old.get(NEW)
        expected=len(old.evaluated_get(graph).data.polygons)
        ob=old.copy()
        tree=Interface(ob,NEW)
        added=tree.install(frames,pool,kind,old.data.materials[0])
        ob[NEW]=key
        ob[COUNT]=expected+added-sum(r['end']-r['start']for r in frames)
        assignments[old]=ob
    return assignments


def mount(sc,plan,pool,replace,blank=False):
    assert len(pool)==6 and NEW not in sc
    changes=(change_clay if blank else change_print)(sc,plan,pool)
    count=len(sc.objects)
    replace(sc.collection,changes,'Trim')
    bpy.context.view_layer.update()
    assert len(sc.objects)==count and not set(changes)&set(sc.objects)
    assert set(changes.values())<=set(sc.objects)
    sc[NEW]=plan['source']
    return inspect(sc,plan,blank)


def inspect(sc,plan,blank=False):
    assert sc[NEW]==plan['source']
    graph=bpy.context.evaluated_depsgraph_get()
    rows={r['id']:r for r in plan['jobs']}
    report={}
    for ob in sc.objects:
        if NEW not in ob:continue
        key=ob[NEW]
        ev=ob.evaluated_get(graph)
        m=ev.data
        assert len(m.polygons)==ob[COUNT] and m.has_custom_normals and ev.active_material,(ob.name,m.has_custom_normals)
        a=coordinates(m)
        assert np.isfinite(a).all()
        if blank:
            off=np.asarray(ob.matrix_world)[:3,3]-[plan['shift'],0.,0.]
            box=(clay.bounds(a)+off)*1000.
            dev=np.max(abs(box-rows[int(key)]['bounds']))
            assert dev<.002,(ob.name,dev,box)
        elif key.endswith('paint'):
            att=m.attributes['Paint']
            assert att.domain=='CORNER'and att.data_type=='FLOAT2'
            vals=np.empty(len(m.loops)*2,'f')
            att.data.foreach_get('vector',vals)
            assert np.isfinite(vals).all() and np.ptp(vals)>.01
        assert key not in report
        report[key]=len(m.polygons)
    assert len(report)==(6 if blank else 2)
    return report
