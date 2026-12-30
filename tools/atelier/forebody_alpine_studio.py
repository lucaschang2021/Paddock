"""A526 two removable B-spline vanes with six linked before/after cameras.

The only two local meshes are the exchange solids, cut to the intake surface.
Each guide appears only in the viewport. Both scenes of each pair have the
same registered lens, background, ambient light and driver ID.
"""
from hashlib import sha256
from pathlib import Path
from io import BytesIO
import json
import os
import subprocess
import sys

import bpy
import numpy as np

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))

import forebody_matched as bench
from forebody_surface import args, root, work, read, digest, show, link, proxy, set_screen, replace
from forebody_front_field import coordinates, indices, corner, rotate
from forebody_port_mesh import rest

CODE='A526'
KEY='A526-Horns'
COVER='A526 original shoulders'
ID='STEP shoulder'
BOOK=root/(KEY+'.blend')
NOTE=root/'Checks'/(KEY+'Studio.json')
PART=root/'Checks'/(KEY+'.json')
TEMP=root/('.'+KEY+'.pending.blend')
CAD=HERE/'forebody_alpine_fit.py'
OPTICS=HERE/'forebody_alpine_survey.py'
PY=os.environ['ATELIER_FIT_PY']
KEYS=('Primary','Alternate','Wide')
NUM=('正面','仰视','俯视')


def inputs():
    a=bench.require_book(CODE,False)
    d=read(PART)
    assert d['code']==CODE and d['sha256']==digest(root/d['file'])
    assert d['signature']['sources'][a['file']]==a['sha256']
    return dict(parent=a['sha256'],parts=digest(PART),option=d['sha256'],
                authors={k:digest(HERE/k) for k in [Path(__file__).name,CAD.name,OPTICS.name,
                         'forebody_matched.py','forebody_port_mesh.py','forebody_front_field.py']})


def packet():
    doc=read(PART)
    # Library imports can select the early volume pass. Resolve the current
    # CAD tools from this checkout when the child process imports verify.
    env=dict(os.environ,ATELIER_WORK_TREE=str(HERE.parents[1]),ATELIER_SERIES='track',
             ATELIER_FOREBODY='equipped',ATELIER_SECTION_PASS='fitted',ATELIER_RETURN='fitted')
    payload=subprocess.check_output([PY,'-B',str(CAD),str(root),str(work),'pack'],
                                    cwd=HERE.parents[1],env=env)
    fields={}
    with np.load(BytesIO(payload),allow_pickle=False) as z:
        for k,h in doc['old'].items():
            fields[k]=z[k]
            assert sha256(fields[k].tobytes()).hexdigest()==h
        for row in doc['items']:
            k=str(row['local'])
            a,b,n=(z[k+s] for s in 'vfn')
            item=row['body']
            assert sha256(a.tobytes()+b.tobytes()+n.tobytes()).hexdigest()==item['meshSHA']
            fields[k]=(np.ascontiguousarray((a+np.array(item['origin']))*.001,'f'),
                       b,np.ascontiguousarray(n.reshape(-1,3)/32767.,'f'))
    old=np.vstack([fields[k+'old'] for k in ('324','325')])
    fields['old']=rotate(old)*.001
    return fields


def guides(including_pixels):
    mode='guides' if including_pixels else 'meta'
    return json.loads(subprocess.check_output([PY,'-B',str(OPTICS),str(work),mode]))


def remove_stock(ob,first):
    graph=bpy.data.node_groups.new(COVER,'GeometryNodeTree')
    graph.interface.new_socket(name='Geometry',in_out='INPUT',socket_type='NodeSocketGeometry')
    graph.interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
    node=graph.nodes.new
    entry=node('NodeGroupInput')
    entry.location=(-510,180)
    ix=node('GeometryNodeInputIndex')
    ix.location=(-722,-80)
    cond=node('FunctionNodeCompare')
    cond.location=(-440,-55)
    cond.data_type='INT'
    cond.operation='GREATER_EQUAL'
    ports={s.name:s for s in cond.inputs if s.type=='INT' and s.enabled}
    graph.links.new(ix.outputs[0],ports['A'])
    ports['B'].default_value=int(first)
    trim=node('GeometryNodeDeleteGeometry')
    trim.domain='POINT'
    trim.mode='ALL'
    trim.location=(-116,105)
    graph.links.new(entry.outputs[0],trim.inputs['Geometry'])
    graph.links.new(cond.outputs[0],trim.inputs['Selection'])
    out=node('NodeGroupOutput')
    out.location=(186,150)
    graph.links.new(trim.outputs[0],out.inputs[0])
    ob.modifiers.new(COVER,'NODES').node_group=graph


def old_cover(scene,fields):
    tail=fields['old']
    def present(ob):
        m=ob.data
        return (ob.type=='MESH' and ob.name.startswith('Engine cover') and not ob.hide_render and
                len(m.vertices)>len(tail) and np.max(abs(coordinates(m)[-len(tail):]-tail))<.0000007)
    source,=(o for o in scene.objects if present(o))
    assert source.data.library and not source.data.uv_layers
    with bench.evaluation_only(source):
        m=bench.evaluated(source)
        start=len(m.vertices)-len(tail)
        assert start>0 and np.max(abs(coordinates(m)[start:]-tail))<.0000007
        t=indices(m).reshape(-1,3)
        keep=(t<start).all(1)
        assert np.array_equal(keep,(t<start).any(1))
        f=fields['324tri']
        g=fields['325tri']+len(fields['324old'])
        assert np.array_equal(np.sort(t[~keep]-start,axis=1),np.sort(np.vstack((f,g)),axis=1))
        slots=np.empty(len(t),'i')
        m.polygons.foreach_get('material_index',slots)
        slot,=np.unique(slots[~keep])
        mat=source.material_slots[int(slot)].material
        assert mat.library and not mat.is_evaluated
        signature=rest(m,keep)
        n=int(keep.sum())
    return source,start,mat,signature,n


def pickups(sc,fields):
    source,first,mat,prior,count=old_cover(sc,fields)
    holder=source.copy()
    holder[COVER]=prior
    holder['Unchanged faces']=count
    remove_stock(holder,first)
    inserts=[]
    for key,name in [('324','左'),('325','右')]:
        xyz,faces,n=fields[key]
        mesh=bpy.data.meshes.new('A526 / '+name+'肩翼')
        mesh.from_pydata(xyz.tolist(),[],faces.tolist())
        assert not mesh.validate(clean_customdata=False)
        mesh.update()
        mesh.polygons.foreach_set('use_smooth',np.ones(len(faces),bool))
        mesh.normals_split_custom_set(n.tolist())
        mesh.update()
        mesh.materials.append(mat)
        mesh[ID]=key
        ob=bpy.data.objects.new(mesh.name,mesh)
        ob.matrix_world=holder.matrix_world.copy()
        ob[ID]=key
        ob['Reopened STEP']=KEY+'.step'
        inserts.append(ob)
    return {source:holder},inserts


def title(k,index):
    i=KEYS.index(k)
    return 'A526 / %02d %s · %s'%(2*i+index+1,NUM[i],'后掠肩翼' if index else '原件')


def setup(cards,fields):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    dummy=bpy.context.scene
    book=bench.require_book(CODE,False)
    origin,n=bench.owner(CODE,'D',book)
    base=link(root/book['file'],origin)
    assert len(base.objects)==n
    mount=swap=None
    for k in KEYS:
        record=cards[k]
        for i in (0,1):
            current=proxy(base,CODE)
            current.name=title(k,i)
            current['Model']=book['file']
            current['Signature']=book['sha256']
            current['Entry']=origin
            current['Pair']=k
            current['Variant']=i
            bench.aim(current,CODE,k,record.copy())
            current['说明']='照片只作取景参考。成对使用同一组镜头、照明和车顶识别色。可在偶数场景编辑左右两片独立肩翼。'
            if bench.need_id(CODE,record):
                if swap is None:
                    source=bench.select(current,CODE)[0]
                    swap={source:bench.add_identity(current,CODE,record['shade'])}
                else:
                    replace(current.collection,swap,'A526 · Head')
            if i:
                if mount is None:
                    mount=pickups(current,fields)
                replace(current.collection,mount[0],'A526 · Shoulder')
                for ob in mount[1]:
                    current.collection.objects.link(ob)
            layer=current.view_layers[0]
            for ob in layer.objects:
                if ob.select_get(view_layer=layer):
                    ob.select_set(False,view_layer=layer)
            layer.objects.active=current.camera
            current.camera.select_set(True,view_layer=layer)
    bpy.data.scenes.remove(base)
    bpy.data.scenes.remove(dummy)
    sc=bpy.data.scenes[title('Alternate',1)]
    set_screen(sc)
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type=='VIEW_3D':
                view=a.spaces.active
                view.use_local_camera=False
                view.region_3d.view_perspective='CAMERA'
                view.region_3d.view_camera_zoom=12.
                view.overlay.show_overlays=True
                for s in ('show_floor','show_axis_x','show_axis_y','show_axis_z','show_cursor',
                          'show_extras','show_relationship_lines','show_object_origins','show_text'):
                    if hasattr(view.overlay,s):
                        setattr(view.overlay,s,False)


def validate(sc,fields,info,book):
    assert sc['Model']==book['file'] and sc['Signature']==book['sha256']
    assert sc['Camera ID']==info['shade'] and sc['照片']==info['photo']
    origin,n=bench.owner(CODE,'D',book)
    assert sc['Entry']==origin and not sc.timeline_markers and not sc.library
    assert len(sc.objects)==n+1+2*sc['Variant']
    assert not any(o.is_missing for o in sc.objects)
    assert all(o.data.library or ID in o for o in sc.objects if o.type=='MESH')
    assert not sc.render.use_border and not sc.render.use_compositing and not sc.render.use_sequencer
    assert not sc.camera.library and sc.view_layers[0].objects.active==sc.camera
    bg,=sc.camera.data.background_images
    assert bg.image.packed_file and sha256(bg.image.packed_file.data).hexdigest()==info['png']
    assert bg.show_background_image and list(bg.image.size)==info['size']
    assert tuple(bg.offset)==(0.,0.) and bg.scale==1. and bg.rotation==0.
    reprojection=bench.reproject(sc,info)
    if bench.need_id(CODE,info):
        bench.check_identity(sc,CODE)
    else:
        assert not any('Photo ID' in o for o in sc.objects)
    row=dict(name=sc.name,reprojection=round(reprojection,5),guide=info['png'],
             photo=info['photo'],stamp=info['sha'],shift=info['translation'],parts={})
    if sc['Variant']==0:
        _,_,_,prior,count=old_cover(sc,fields)
    else:
        holder,=(ob for ob in sc.objects if COVER in ob)
        assert holder.data.library and holder.modifiers[-1].name==COVER and not holder.hide_render
        with bench.evaluation_only(holder):
            m=bench.evaluated(holder)
            count=len(m.polygons)
            prior=rest(m,np.ones(count,bool))
            assert count==holder['Unchanged faces'] and prior==holder[COVER]
        for k in ('324','325'):
            ob,=(o for o in sc.objects if o.get(ID)==k)
            assert not ob.modifiers and not ob.hide_render
            assert np.allclose(ob.matrix_world,holder.matrix_world,atol=.000001)
            m=ob.data
            assert not m.library and m.has_custom_normals and m.materials[0].library
            assert m[ID]==k and m.materials[0] in [slot.material for slot in holder.material_slots]
            xyz,f,n=fields[k]
            assert np.array_equal(indices(m),f.ravel()) and abs(coordinates(m)-xyz).max()<.0000001
            dot=np.einsum('ij,ij->i',corner(m),n)
            assert dot.min()>.998
            row['parts'][k]=dict(geometry=bench.shape_stamp(m),faces=len(m.polygons),
                                 material=m.materials[0].name,cosine=round(float(dot.min()),5))
    return dict(row,rest=prior,kept=count)


def check(cards,fields):
    assert len([s for s in bpy.data.scenes if not s.library])==6
    assert len([m for m in bpy.data.meshes if not m.library])==2
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    result={}
    book=bench.require_book(CODE,False)
    for k in KEYS:
        a,b=(bpy.data.scenes[title(k,i)] for i in (0,1))
        assert a.world==b.world and a.cycles.seed==b.cycles.seed
        assert list(a.camera.location)==list(b.camera.location)
        assert list(a.camera.rotation_euler)==list(b.camera.rotation_euler)
        assert (a.camera.data.lens,a.camera.data.shift_x,a.camera.data.shift_y)==(
            b.camera.data.lens,b.camera.data.shift_x,b.camera.data.shift_y)
        assert a['Variant']==0 and b['Variant']==1
        assert a['Pair']==b['Pair']==k
        result[k]=[validate(s,fields,cards[k],book) for s in (a,b)]
        assert result[k][0]['rest']==result[k][1]['rest']
        print('Local foils',k,result[k][1]['kept'],flush=True)
    return result


def save_checked():
    # Save only local meshes, guides, the ID override and library links.
    assert not TEMP.exists() and not TEMP.is_symlink()
    for attempt in range(3):
        bpy.context.preferences.filepaths.save_version = 0
        for lib in bpy.data.libraries:
            if lib.parent:
                continue
            target = Path(bpy.path.abspath(lib.filepath)).resolve()
            assert target.is_file() and root.parent in target.parents
            lib.filepath = bpy.path.relpath(str(target),start=str(root))
        assert 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(TEMP),compress=True,
                                                          relative_remap=False,copy=True)
        assert 100_000 < TEMP.stat().st_size < 56*1024**2
        # Opening the linked model can promote dependencies to direct links.
        # On the next pass TEMP would be both the current project and the
        # library to inspect. Release it before testing the on-disk index.
        bpy.ops.wm.read_factory_settings(use_empty=True)
        assert not bpy.data.filepath
        with bpy.data.libraries.load(str(TEMP),link=False) as (names,_):
            assert len(names.meshes)==2 and len(names.scenes)==6
        bpy.ops.wm.open_mainfile(filepath=str(TEMP),load_ui=False,use_scripts=False)
        absolute = [lib.name for lib in bpy.data.libraries
                    if not lib.parent and not lib.filepath.startswith('//')]
        print('Library pass',attempt+1,'new direct links',len(absolute),absolute[:4],flush=True)
        if not absolute:
            break
    else:
        raise RuntimeError('Absolute library path survived')
    print('Reopened',TEMP.name,TEMP.stat().st_size,flush=True)



def run(mode):
    assert __debug__ and mode in ('probe','test','publish','verify')
    assert not TEMP.exists() and not TEMP.is_symlink()
    expected=inputs()
    cards=guides(mode!='verify')
    fields=packet()
    if mode=='verify':
        summary=read(NOTE)
        assert summary['sources']==expected and summary['sha256']==digest(BOOK)
        bpy.ops.wm.open_mainfile(filepath=str(BOOK),load_ui=False,use_scripts=False)
        assert summary['entries']==check(cards,fields)
        return
    setup(cards,fields)
    report=check(cards,fields)
    if mode=='probe':
        return
    pending=NOTE.with_suffix('.pending')
    assert all(p.resolve()==p and not p.is_symlink() and not p.exists() for p in (BOOK,NOTE,pending))
    try:
        save_checked()
        assert report==check(cards,fields)
        assert expected==inputs()
        if mode=='publish':
            info=dict(file=BOOK.name,sha256=digest(TEMP),entries=report,sources=expected)
            with pending.open('x',encoding='utf8') as handle:
                json.dump(info,handle,ensure_ascii=False,indent=1,allow_nan=False)
            assert read(pending)==info
            TEMP.rename(BOOK)
            try:
                pending.rename(NOTE)
            except BaseException:
                if not NOTE.exists() and digest(BOOK)==info['sha256']:
                    BOOK.rename(TEMP)
                raise
            assert digest(BOOK)==info['sha256']
    finally:
        for p in (pending,TEMP):
            if p.is_file() and p.resolve()==p and not p.is_symlink():
                p.unlink()


if __name__=='__main__':
    run(args[2])
