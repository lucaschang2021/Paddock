"""Small linked, matched A/B Blender study. Base engineering assemblies are read-only."""
from pathlib import Path
import io
import json
import os
import sys
import subprocess

import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode=True
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from forebody_surface import args, root, work, link, proxy, show, read, digest, set_screen
from forebody_front_field import coordinates, indices, hasharr
import forebody_throat_bind as inlet
import forebody_tip_lens as lens

TAG='Outboard skin'
PIN='External housing'


def use(code):
    global CODE,LABEL,BOOK,NOTE,TMP,SWAP
    CODE=code
    LABEL=code+'-'+{'FW48':'Outrigger','VCARB-03':'Casings'}[code]
    BOOK=root/(LABEL+'.blend')
    NOTE=root/'Checks'/(LABEL+'Studio.json')
    TMP=root/('.'+LABEL+'.pending.blend')
    SWAP=NOTE.with_suffix('.pending')


use('FW48')


def recipe():
    record=root/'Checks'/(CODE+'-Surface.json')
    info=read(record)
    assert info['sha256']==digest(root/info['file'])
    return dict(mesh=info['sha256'],register=digest(record),update=digest(root/'Checks'/(LABEL+'.json')))


def authors():
    return {k:digest(HERE/k) for k in ('forebody_wingcase_pass.py','forebody_wingcase_packet.py',
                                      'forebody_throat_bind.py','forebody_tip_lens.py')}


def name(clay,on):
    number=1+int(clay)*2+int(on)
    return CODE+' / 0'+str(number)+'  '+('白模' if clay else '涂装')+' · '+('横件装车' if on else '无横件')


def carbon():
    mat=inlet.carbon(CODE+' / rolled composite housing',foil=True)
    core=mat.node_tree.nodes['Principled BSDF']
    core.inputs['Roughness'].default_value=.429
    core.inputs['Metallic'].default_value=.038
    core.inputs['Specular IOR Level'].default_value=.215
    core.inputs['Coat Weight'].default_value=.066
    core.inputs['Coat Roughness'].default_value=.317
    core.inputs['Base Color'].default_value=(.0051,.0060,.0082,1.)
    for n in mat.node_tree.nodes:
        if n.type=='BUMP' and not n.inputs['Strength'].is_linked:
            n.inputs['Strength'].default_value*=.43
    return mat


def stamped_edge(mat):
    finish=mat.copy()
    finish.name=CODE+' / matte end face'
    core=finish.node_tree.nodes['Principled BSDF']
    for key,value in (('Base Color',(.0016,.0019,.0027,1.)),('Roughness',.554),
                      ('Specular IOR Level',.062),('Metallic',.013),
                      ('Coat Weight',.012),('Anisotropic',.086)):
        core.inputs[key].default_value=value
    return finish


def load_packet(code,mat):
    dry=stamped_edge(mat)
    src = HERE/'forebody_wingcase_packet.py'
    cmd = [os.environ['ATELIER_FIT_PY'],'-B',str(src),str(root),code]
    result = subprocess.run(cmd,stdout=subprocess.PIPE,cwd=HERE.parents[1],timeout=600,check=True)
    pieces = {}
    with np.load(io.BytesIO(result.stdout),allow_pickle=False) as data:
        p = json.loads(data['manifest'].tobytes())
        assert p['code']==code and p['author']==digest(src)
        for r in p['jobs']:
            ident = r['id']
            v,f,n = (data[str(ident)+k] for k in 'vfn')
            name = code+' / '+str(ident)+' / Intake housing'
            m = bpy.data.meshes.new(name)
            m.from_pydata((v*.001).tolist(),[],f.tolist(),shade_flat=False)
            m.materials.append(mat)
            m.update()
            assert len(m.polygons)==r['triangles'] and len(m.vertices)==r['vertices']
            assert not m.validate(clean_customdata=False)
            m.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767).tolist())
            if code=='VCARB-03' or r['part']=='Horizontal fairing':
                # Classify only the planar end, before the rolled perimeter.
                y=abs(v[:,1].astype('d')+r['origin'][1])
                assert 263.<y.max()<286.,(y.max(),r['part'])
                selected=(y[f.reshape(-1,3)].min(1)>y.max()-.0018)
                assert 8<np.count_nonzero(selected)<len(m.polygons)//3
                m.materials.append(dry)
                m.polygons.foreach_set('material_index',selected.astype('i'))
                r['endFaces']=int(np.count_nonzero(selected))
                r['endSelection']=hasharr(selected.astype('u1'))
            m[TAG]=p['source']
            m.update()
            ob=bpy.data.objects.new(name,m)
            assert ob.name==name
            ob[PIN]=ident
            ob['Part']=r['part']
            ob['Group']=5
            ob['Centre (mm)']=r['origin']
            ob['Enclosed (mm3)']=r['exact']
            ob['Facets']=len(f)
            ob['Net digest']=r['net']
            ob.location=np.array(r['origin'])*.001
            pieces[ident]=ob
            r.update(position=hasharr(coordinates(m)),index=hasharr(indices(m)),object=name)
    return p,pieces



def variant(scene,p,clay,on):
    show(scene)
    scene.timeline_markers.clear()
    scene.frame_set(1)
    scene.name=name(clay,on)
    scene['Reference assembly']=CODE+'-Surface.blend'
    scene['说明']=('两张赛道实拍可见的右侧横件。切换相邻场景比较，底座单独成件。内部功能未知。'
                 if CODE=='FW48' else '巴林斜拍中可见的两侧黑色横件。端面细节和内部功能无法确认。')
    scene.render.filepath=bpy.path.relpath(str(work/'profile'/(LABEL+'.png')),start=str(root))
    if clay:
        eye=bpy.data.cameras.new(CODE+' / face tool')
        eye.type='ORTHO'
        eye.dof.use_dof=False
        eye.ortho_scale=.561
        eye.clip_start=.25
        ob=bpy.data.objects.new(eye.name,eye)
        scene.collection.objects.link(ob)
        v=Vector((-1.54,-1.08,.487))
        ob.location=Vector((.189+p['shift'],-.119,.928))+v
        if CODE=='VCARB-03':
            ob.location.x+=.059
            ob.location.y-=.038
            eye.ortho_scale=.695
        ob.rotation_euler=(-v).to_track_quat('-Z','Y').to_euler()
        scene.camera=ob
    else:
        shot=read(root/'Checks'/(LABEL+'.json'))['photos'][0]
        theta=np.array(shot['lens'])
        theta[-2:]-=shot['translation']
        view=('entry',theta,tuple(shot['rect']),shot['file'],(0,0))
        ob=lens.camera(scene,view,1536)
        ob.data.clip_start=float(theta[3])-5.
    r=scene.render
    r.resolution_x,r.resolution_y,r.resolution_percentage=1536,1024,100
    r.pixel_aspect_x=r.pixel_aspect_y=1.
    r.use_border=r.use_crop_to_border=r.use_motion_blur=False
    r.use_compositing=r.use_sequencer=False
    scene.cycles.use_denoising=True
    scene.cycles.samples=96
    scene.cycles.max_bounces=6
    scene.cycles.seed=4162
    bpy.context.view_layer.update()
    assert scene.camera==ob


def assemble():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    dummy=bpy.context.scene
    deck=read(root/'Checks'/(CODE+'-Surface.json'))
    plan,pool=load_packet(CODE,carbon())
    plan['shift']=read(work/'checks'/(CODE+'-Register.json'))['shift']
    assert 1.54<plan['shift']<1.71
    for clay in (False,True):
        target=deck['scenes']['5' if clay else '2']['name']
        parent=link(root/deck['file'],target)
        for on in (False,True):
            scene=proxy(parent,CODE)
            variant(scene,plan,clay,on)
            if on:
                if clay:
                    paint=next(o.active_material for o in scene.objects if o.type=='MESH'
                              and o.active_material and 'MAT_Carbon_AeroStructural' in o.active_material.name)
                for row in plan['jobs']:
                    obj=pool[row['id']]
                    if clay:
                        obj=obj.copy()
                        obj.name+=' / clay'
                        obj.location.x+=plan['shift']
                        for slot in obj.material_slots:
                            slot.link='OBJECT'
                            slot.material=paint
                        row['clayObject']=obj.name
                    scene.collection.objects.link(obj)
                bpy.context.view_layer.update()
        bpy.data.scenes.remove(parent)
    show(bpy.data.scenes[name(False,True)])
    bpy.data.scenes.remove(dummy)
    set_screen(bpy.context.scene)
    return {CODE:plan}


def review(packets):
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    p=packets[CODE]
    assert p['checks']==digest(root/'Checks'/(LABEL+'.json'))
    assert p['source']==digest(root/(LABEL+'.step'))
    assert p['author']==digest(HERE/'forebody_wingcase_packet.py')
    entries={}
    for clay in (False,True):
        a,b=[bpy.data.scenes[name(clay,on)]for on in (False,True)]
        assert not a.library and not b.library and a.world==b.world
        assert not any(PIN in q for q in a.objects) and len(b.objects)==len(a.objects)+2
        for sc in (a,b):
            show(sc)
            assert sc.camera and sc.render.resolution_x==1536 and not sc.timeline_markers
            entries[sc.name]=dict(objects=len(sc.objects),clay=clay)
        assert np.max(abs(np.array(a.camera.matrix_world)-np.array(b.camera.matrix_world)))<1.e-7
        assert a.camera.data.lens==b.camera.data.lens
        for r in p['jobs']:
            ob=b.objects[r['clayObject' if clay else 'object']]
            if 'endFaces' in r:
                end=np.empty(len(ob.data.polygons),'i')
                ob.data.polygons.foreach_get('material_index',end)
                assert int(end.sum())==r['endFaces'] and hasharr(end.astype('u1'))==r['endSelection']
                assert (ob.material_slots[0].material==ob.material_slots[1].material)==clay
            assert ob[PIN]==r['id'] and ob.data[TAG]==p['source']
            assert not ob.library and not ob.data.library and ob.visible_get() and not ob.hide_render
            centre=np.asarray(r['origin'])*.001
            centre[0]+=p['shift'] if clay else 0.
            assert np.max(abs(np.array(ob.matrix_world.translation)-centre))<.0000003
            assert len(ob.data.polygons)==r['triangles'] and ob.data.has_custom_normals
            assert hasharr(coordinates(ob.data))==r['position'] and hasharr(indices(ob.data))==r['index']
    return entries


def run(action):
    assert __debug__ and action in ('verify','test','publish')
    assert all(not path.is_symlink() and path.resolve()==path for path in (BOOK,NOTE,TMP,SWAP))
    assert not TMP.exists() and not SWAP.exists()
    baseline=recipe()
    assert BOOK.exists()==NOTE.exists()
    prior={}
    if BOOK.exists() and action!='verify' and (read(NOTE)['sources']!=baseline or read(NOTE)['authors']!=authors()):
        for path in (BOOK,NOTE):
            saved=work.parent/'shared'/'v1_baseline'/('Before'+LABEL+path.suffix)
            assert saved.resolve()==saved and not saved.is_symlink()
            if not saved.exists():
                os.link(path,saved)
            assert saved.is_file() and path.samefile(saved)
            prior[path]=saved
        assert digest(BOOK)==read(NOTE)['sha256']
    if action=='verify' or action=='publish' and BOOK.exists() and not prior:
        r=read(NOTE)
        assert r['file']==BOOK.name and r['sha256']==digest(BOOK) and r['sources']==baseline
        assert authors()==r['authors']
        bpy.ops.wm.open_mainfile(filepath=str(BOOK),load_ui=False,use_scripts=False)
        assert r['entries']==review(r['packets'])
        print('Outrigger verified',len(r['entries']),BOOK.stat().st_size,flush=True)
        return
    try:
        packets=assemble()
        entries=review(packets)
        bpy.context.preferences.filepaths.save_version=0
        for _ in range(3):
            for lib in bpy.data.libraries:
                if lib.parent:
                    continue
                target=Path(bpy.path.abspath(lib.filepath)).resolve()
                assert target.is_file() and root.parent in target.parents
                lib.filepath=bpy.path.relpath(str(target),start=str(root))
            result=bpy.ops.wm.save_as_mainfile(filepath=str(TMP),compress=True,
                                               relative_remap=False,copy=True)
            assert 'FINISHED' in result and 1024<TMP.stat().st_size<18*1024**2
            bpy.ops.wm.open_mainfile(filepath=str(TMP),load_ui=False,use_scripts=False)
            if all(lib.filepath.startswith('//') for lib in bpy.data.libraries if not lib.parent):
                break
        else:
            raise AssertionError('Absolute library paths')
        assert review(packets)==entries and baseline==recipe()
        print('Outrigger re-opened',len(entries),'scenes',TMP.stat().st_size,'bytes',flush=True)
        if action=='publish':
            doc=dict(file=BOOK.name,sha256=digest(TMP),entries=entries,packets=packets,
                     authors=authors(),sources=baseline)
            SWAP.write_text(json.dumps(doc,ensure_ascii=False,indent=1,allow_nan=False)+'\n','utf8')
            assert read(SWAP)==doc
            if prior:
                assert all(path.samefile(saved) for path,saved in prior.items())
            else:
                assert not BOOK.exists() and not NOTE.exists()
            TMP.replace(BOOK)
            try:
                SWAP.replace(NOTE)
            except BaseException:
                if prior:
                    os.link(prior[BOOK],TMP)
                    TMP.replace(BOOK)
                else:
                    BOOK.rename(TMP)
                raise
    finally:
        for f in (TMP,SWAP):
            if f.is_file() and not f.is_symlink():
                f.unlink()


if __name__=='__main__':
    for selected in args[3:] or ['FW48']:
        use(selected)
        run(args[2])
