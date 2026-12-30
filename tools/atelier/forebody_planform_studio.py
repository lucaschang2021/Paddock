"""One linked, editable change set per car. Original race car on odd scenes.

Use a shared mesh in every paired view. Keep the original light rig and
give the viewport an optional photographic registration layer.
"""
from pathlib import Path
import sys,json,os
import bpy
import numpy as np
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from forebody_surface import (args,root,work,link,proxy,show,read,digest,
                              set_screen,replace)
import forebody_planform_bind as binder
from forebody_planform_camera import WORDS,FRONT,lens,check


def keys(c):
    return [*(str(i) for i in FRONT[c]),'Side','Shoulder','Clay']


def title(c,k,i):
    return '%s / %02d %s · %s'%(c,keys(c).index(k)*2+i+1,WORDS[k],'新版' if i else '基线')


def paths(c):
    assert c in FRONT
    return root/(c+'-Planform.blend'),root/'Checks'/(c+'-PlanformStudio.json')


def proof(c):
    p=root/'Checks'/(c+'-Surface.json')
    base=read(p)
    assert digest(root/base['file'])==base['sha256']
    check=root/'Checks'/(c+'-Planform.json')
    item=read(check)
    assert digest(root/item['file'])==item['sha256']
    reg=root/'Checks/NoseStudies.json'
    assert read(reg)['cars'][c]['record']==digest(check)
    scripts={p:digest(HERE/p) for p in ('forebody_planform_bind.py','forebody_planform_camera.py',
            'forebody_planform_packet.py','forebody_planform_studio.py','forebody_stud_bind.py')}
    return dict(body=digest(p),cad=digest(check),survey=digest(reg),scripts=scripts,net=item['net'])


def access(c):
    target,stamp=paths(c)
    row=read(stamp)
    assert row['sources']==proof(c) and row['sha256']==digest(target)
    return row


def setup(code,meta,z,folder):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    initial=bpy.context.scene
    record=read(root/'Checks'/(code+'-Surface.json'))
    stash={}
    for blank in (False,True):
        parent=link(root/record['file'],record['scenes']['5' if blank else '1']['name'])
        show(parent)
        print('Source',parent.name,len(parent.objects),flush=True)
        pair={}
        for key in keys(code):
            if (key=='Clay')!=blank:continue
            for change in (0,1):
                if change not in pair:
                    sc=proxy(parent,code)
                    show(sc)
                    if change:
                        binder.bind(sc,meta,z,blank,stash)
                        status=binder.observe(sc,meta,blank)
                        print('Installed',code,key,len(status),flush=True)
                    pair[change]=sc
                else:
                    sc=proxy(pair[change],code)
                    show(sc)
                    # The preceding view has its own independent camera.
                    assert not sc.camera.library
                    sc.collection.objects.unlink(sc.camera)
                sc.name=title(code,key,change)
                assert sc.name==title(code,key,change)
                sc['Parent race library']=record['file']
                sc['Variant']=change
                sc['Pair']=key
                sc['Kit']=code
                sc['Model state']='实拍修订'if change else '赛道基线'
                cam=lens(sc,root,work,code,key,folder)
                bpy.context.view_layer.update()
                vl=sc.view_layers[0]
                for obj in vl.objects:
                    if obj.select_get(view_layer=vl):
                        obj.select_set(False,view_layer=vl)
                vl.objects.active=cam
                cam.select_set(True,view_layer=vl)
        bpy.data.scenes.remove(parent)
    bpy.data.scenes.remove(initial)
    chosen=bpy.data.scenes[title(code,keys(code)[0],1)]
    set_screen(chosen)
    show(chosen)
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type=='VIEW_3D':
                space=a.spaces.active
                space.use_local_camera=False
                space.region_3d.view_perspective='CAMERA'
                space.region_3d.view_camera_zoom=8.
                space.overlay.show_overlays=False
                space.shading.color_type='MATERIAL'
                space.shading.show_cavity=True
                space.shading.cavity_type='WORLD'
                space.shading.curvature_ridge_factor=1.15


def inspect(c,meta):
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    answer={}
    scenes=[s for s in bpy.data.scenes if not s.library]
    assert len(scenes)==2*len(keys(c))
    paint=None
    for k in keys(c):
        a,b=(bpy.data.scenes[title(c,k,i)]for i in (0,1))
        for i,sc in enumerate((a,b)):
            show(sc)
            assert sc['Kit']==c and sc['Variant']==i and sc['Pair']==k
            assert not any(obj.is_missing or (obj.data and obj.data.is_missing)for obj in sc.objects)
            assert sc.camera and not sc.camera.library and sc.camera in set(sc.objects)
            assert not any(ob.type=='MESH' and not ob.library for ob in sc.objects) if not i else True
            cam=check(sc)
            if not i:
                rig=cam
                assert binder.EDIT not in sc
            else:
                assert cam==rig and a.world==b.world and a.camera!=b.camera
                assert {o for o in a.objects if o.type=='LIGHT'}=={o for o in b.objects if o.type=='LIGHT'}
                state=binder.observe(sc,meta,k=='Clay')
                if k!='Clay':
                    if paint is None:paint=state
                    assert paint==state
        answer[k]=dict(camera=rig,objects=[len(a.objects),len(b.objects)],surfaces=state)
    show(bpy.data.scenes[title(c,keys(c)[0],1)])
    return answer


def write_reopen(tmp,c):
    assert not tmp.exists()
    for n in range(3):
        bpy.context.preferences.filepaths.save_version=0
        for lib in bpy.data.libraries:
            if lib.parent:continue
            path=Path(bpy.path.abspath(lib.filepath)).resolve()
            assert path.is_file() and root.parent in path.parents
            lib.filepath=bpy.path.relpath(str(path),start=str(root))
        assert 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(tmp),compress=True,relative_remap=False,copy=True)
        assert 300000<tmp.stat().st_size<46*1024**2
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(str(tmp),link=False)as (names,_):
            assert len(names.scenes)==2*len(keys(c))
        bpy.ops.wm.open_mainfile(filepath=str(tmp),load_ui=False,use_scripts=False)
        abslinks=[lib.name for lib in bpy.data.libraries if not lib.parent and not lib.filepath.startswith('//')]
        print('Reopened',tmp.name,tmp.stat().st_size,'absolute links',len(abslinks),flush=True)
        if not abslinks:return
    raise RuntimeError(abslinks)


def run(c,mode,folder):
    assert __debug__ and mode in ('probe','publish','verify','test')
    target,stamp=paths(c)
    if mode=='verify' or stamp.exists():
        row=access(c)
        bpy.ops.wm.open_mainfile(filepath=str(target),load_ui=False,use_scripts=False)
        assert inspect(c,row['registry'])==row['views']
        print('Verified',c,len(row['views'])*2,flush=True)
        return
    sources=proof(c)
    temp=root/('.'+c+'-Planform.pending.blend')
    note=stamp.with_suffix('.pending')
    assert not any(p.exists() or p.is_symlink() for p in (temp,note,target,stamp))
    meta,z=binder.packet(c)
    setup(c,meta,z,folder)
    views=inspect(c,meta)
    print('Proof',c,list(views),flush=True)
    if mode=='probe':return
    try:
        write_reopen(temp,c)
        assert views==inspect(c,meta)
        assert sources==proof(c)
        if mode!='publish':return
        registry={k:meta[k]for k in ('code','source','jobs','net','shift','sectors')}
        result=dict(code=c,sources=sources,views=views,file=target.name,sha256=digest(temp),registry=registry)
        with note.open('x',encoding='utf8')as stream:
            json.dump(result,stream,indent=1,allow_nan=False,ensure_ascii=False)
        assert read(note)==result
        temp.rename(target)
        try:
            note.rename(stamp)
        except BaseException:
            if not stamp.exists() and digest(target)==result['sha256']:
                target.rename(temp)
            raise
        print('Saved',target.name,len(views)*2,target.stat().st_size,flush=True)
    finally:
        for p in (note,temp):
            if p.is_file() and p.resolve()==p and not p.is_symlink():p.unlink()


if __name__=='__main__':
    for c in args[4:]:
        run(c,args[2],Path(args[3]))
