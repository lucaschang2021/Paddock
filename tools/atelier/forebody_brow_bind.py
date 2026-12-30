"""Install the reopened front shroud on the original five-scene datum."""
from pathlib import Path
import io,json,os,subprocess
import bpy
import numpy as np
from forebody_front_field import digest,coordinates
import forebody_cockpit_bind as joint
import forebody_clay_bind as clay

SCRIPT=Path(__file__).with_name('forebody_brow_packet.py')
STAMP='Arch junction'
PAINT='6-paint'


def anchor(code,i):
    obj=bpy.data.objects[joint.marker(code,i)]
    assert not obj.library and not obj.users_collection and obj.hide_render
    assert obj[joint.TAG]==i and obj['Part'] in ('Halo post','Halo fairing')
    return obj


def verify(root,code,plan,trial=False):
    assert plan['code']==code and plan['script']==digest(SCRIPT)
    if plan['source']:
        assert plan['source']==digest(root/(code+'-Brow.step'))
        assert plan['checks']==digest(root/'Checks'/(code+'-Brow.json'))
    else:assert trial and plan['checks'] is None
    assert [r['part']for r in plan['jobs']]==['Halo post','Halo fairing']
    for row in plan['jobs']:
        assert row['error']<.0015 and not row['fallbackCount']
        obj=anchor(code,row['id'])
        assert obj.data[STAMP]==(plan['source']or 'Fitting')
        assert obj['Enclosed (mm3)']==row['exact'] and obj.data.has_custom_normals
        assert len(obj.data.polygons)==row['triangles']==obj['Facets']
        assert obj.data.users==1 and len(obj.data.materials)==1
        assert list(obj['Centre (mm)'])==row['datum']
        assert 2*len(obj.data.edges)==3*row['triangles']


def create(root,code,trial=False):
    cmd=[os.environ['ATELIER_FIT_PY'],'-B',str(SCRIPT),str(root),code]
    if trial:cmd.append('--trial')
    packet=subprocess.run(cmd,stdout=subprocess.PIPE,check=True,cwd=SCRIPT.parents[2],timeout=470)
    with np.load(io.BytesIO(packet.stdout),allow_pickle=False)as a:
        plan=json.loads(a['manifest'].tobytes())
        for row in plan['jobs']:
            obj=anchor(code,row['id'])
            old=obj.data
            assert old.library and STAMP not in old and old.has_custom_normals
            assert len(old.materials)==1 and joint.CHART not in old.attributes
            assert obj['Facets']==len(old.polygons)
            # The object is shared across all cameras. The translation of the
            # original Object Info nodes must keep the exact STEP coordinates.
            row.update(previous=obj['Facets'],datum=list(obj['Centre (mm)']))
            v,f,n=(a[str(row['id'])+t]for t in 'vfn')
            data=bpy.data.meshes.new(code+' / Step / '+row['part'])
            data.vertices.add(len(v))
            data.loops.add(f.size)
            data.polygons.add(len(f))
            v=(v+np.array(row['origin'])-row['datum'])*.001
            data.vertices.foreach_set('co',np.ascontiguousarray(v,dtype='f').ravel())
            data.loops.foreach_set('vertex_index',f.ravel())
            data.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
            data.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
            data.materials.append(old.materials[0])
            data.update(calc_edges=True)
            assert not data.validate(clean_customdata=False)and np.isfinite(v).all()
            data.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767.).tolist())
            data[STAMP]=plan['source']or 'Fitting'
            data.update()
            obj.data=data
            obj['Facets']=row['triangles']
            obj['Enclosed (mm3)']=row['exact']
    bpy.context.view_layer.update()
    verify(root,code,plan,trial)
    return plan


def counts(scenes,plan):
    for row in plan['jobs']:
        key=str(row['id'])
        n=row['triangles']
        for k,entry in scenes.items():
            if k=='5':
                assert entry['clay']['source'][key]==row['previous']
                entry['clay']['source'][key]=n
                if 'edge'in row:
                    assert entry['clay']['bevel'][key][1]==row['edge'][1]
                    entry['clay']['bevel'][key]=row['edge']
            else:
                group=entry['seats'][PAINT]
                for p in ('inserted','facets'):group[p]+=n-row['previous']


def clay_item(sc,row,seal,change):
    n=row['triangles']
    obj,=[o for o in sc.objects if o.get(clay.ID)==row['id']]
    raw,*roll=obj.modifiers
    assert raw.name==clay.GEAR and len(roll)==int(row['part']=='Halo fairing')
    if change:
        assert obj['Source facets']==row['previous']and obj['Clay source']=='Arc'
        for trim in roll:
            assert trim.type=='BEVEL'and trim.show_viewport
            trim.show_viewport=False
        try:
            bpy.context.view_layer.update()
            ev=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            assert len(ev.data.polygons)==n and ev.data.has_custom_normals
            p=clay.bounds(coordinates(ev.data))
            world=np.array(ev.matrix_world)[:3,3]
            obj['Reference bounds']=p.ravel().tolist()
            obj['World seat']=(p+world).ravel().tolist()
            obj['Revised volume (mm3)']=row['exact']
            obj['Source facets']=n
            obj['Clay source']='Brow'
            assert STAMP not in obj
            obj[STAMP]=seal
        finally:
            for trim in roll:trim.show_viewport=True
            bpy.context.view_layer.update()
    assert obj['Source facets']==n and obj['Clay source']=='Brow' and obj[STAMP]==seal
    ev=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    count=len(ev.data.polygons)
    assert ev.data.has_custom_normals and obj.active_material
    if roll:
        assert count>=n
        line=[count,round(roll[0].width*1000.,3)]
        if change:row['edge']=line
        assert line==row['edge']and line[1]==.18
    else:assert n==count
    return count


def place(sc,plan,white=False,change=False):
    jobs=plan['jobs']
    seal=plan['source']or 'Fitting'
    if white:
        count=sum(clay_item(sc,r,seal,change)for r in jobs)
    else:
        obj,=[o for o in sc.objects if o.get(joint.KEY)==PAINT]
        if change:
            assert STAMP not in obj
            obj['Installed facets']+=sum(r['triangles']-r['previous']for r in jobs)
            obj[STAMP]=seal
        assert obj[STAMP]==seal
        bpy.context.view_layer.update()
        mesh=obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        assert mesh.has_custom_normals and obj.active_material
        count=len(mesh.polygons)
        assert count==obj['Input facets']-obj['Replaced facets']+obj['Installed facets']
    return dict(items=[r['id']for r in jobs],triangles=sum(r['triangles']for r in jobs),assembly=count)
