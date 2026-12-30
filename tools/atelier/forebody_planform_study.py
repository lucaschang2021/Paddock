"""Check and expose the same paired cameras from the actual linked books.

Only two temporary frames are ever staged. GPU batches run sequentially,
never alongside another OptiX job. All registration layers are viewport-only.
"""
from pathlib import Path
import json,os,sys,time,subprocess
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import bpy
import forebody_planform_studio as studio
from forebody_surface import root,work,read,digest,link,show,proxy,args
from forebody_fairing_camera import record,stripe,wire
from forebody_planform_camera import check,FRONT

PROCESS=HERE/'forebody_planform_sheet.py'
CACHE=work/'profile'
PASSES=('Side','Shoulder','Clay','Zebra','Wire')


def source(c,book):
    return dict(code=c,library=book['sha256'],ledger=digest(studio.paths(c)[1]),
                scripts={p.name:digest(p) for p in (Path(__file__),PROCESS,HERE/'forebody_fairing_camera.py')})


def wash(sc):
    """Two diffusers make the low return and the gap legible without moving the lens."""
    from mathutils import Vector
    config=[]
    for name,eye,reach,power,w,h in (
            ('Sky bounce',(-4.35,-1.18,2.17),(-2.25,0,.31),470.,2.4,1.65),
            ('Lower rail',(-4.31,1.46,.46),(-2.62,0,.16),96.,1.86,.29)):
        light=bpy.data.lights.new(name,type='AREA')
        light.shape='RECTANGLE'
        light.size=w
        light.size_y=h
        light.energy=power
        obj=bpy.data.objects.new(name,light)
        obj.location=eye
        obj.rotation_euler=(Vector(reach)-Vector(eye)).to_track_quat('-Z','Y').to_euler()
        sc.collection.objects.link(obj)
        config.append([name,w,h,power])
    sc.view_settings.exposure+=.36
    return config


def settings(sc,pass_id,quality,device):
    lines=pass_id in ('Zebra','Wire')
    target={'Clay':1440,'Side':1792,'Shoulder':1800,'Zebra':1504,'Wire':1664}.get(pass_id,1728)
    if quality=='draft':target=880
    ren=sc.render
    aspect=ren.resolution_y/ren.resolution_x
    ren.resolution_percentage=100
    ren.resolution_x=target
    ren.resolution_y=round(target*aspect)
    ren.film_transparent=False
    ren.use_simplify=False
    cycles=sc.cycles
    cycles.samples=(14 if lines else 68 if pass_id=='Clay' else 96)if quality=='print' else (5 if lines else 14)
    cycles.use_denoising=not lines
    cycles.use_adaptive_sampling=not lines
    cycles.adaptive_threshold=.025
    cycles.adaptive_min_samples=6
    cycles.max_bounces=7
    ren.threads_mode='FIXED'
    ren.threads=6 if device=='OPTIX' else 8
    if lines:
        sc.view_layers[0].material_override=(stripe if pass_id=='Zebra'else wire)()
    assert not sc.timeline_markers and not ren.use_motion_blur
    assert not ren.use_compositing and not ren.use_sequencer and not ren.use_border
    diffusers=wash(sc) if not lines and pass_id!='Clay' else []
    state=record(sc,device)
    state['diffusers']=diffusers
    return state


def pair(c,label,book,quality,device):
    key='Shoulder' if label in ('Zebra','Wire')else label
    sig=source(c,book)
    title=c+'-Nose-'+label
    sheet=work/'audit'/(title+'.webp')
    receipt=work/'checks'/(title+'.json')
    assert sheet.is_file()==receipt.is_file()
    if sheet.exists():
        earlier=read(receipt)
        assert earlier['sha256']==digest(sheet) and earlier['code']==c and earlier['label']==label
        if earlier['source']==sig and (earlier['quality']=='print' or earlier['quality']==quality):
            print('Checked',title,flush=True)
            return
    data=dict(code=c,source=sig,label=label,quality=quality,device=device,frames=[])
    for change in (0,1):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        name=studio.title(c,key,change)
        parent=link(root/book['file'],name)
        sc=proxy(parent,c)
        # The inspection contract requires an editable camera. A linked
        # scene's camera remains a library object until made local.
        cam=parent.camera.copy()
        cam.data=parent.camera.data.copy()
        sc.collection.objects.unlink(parent.camera)
        sc.collection.objects.link(cam)
        sc.camera=cam
        show(sc)
        assert not any(lib.is_missing for lib in bpy.data.libraries)
        assert sc['Pair']==key and sc['Variant']==change
        assert check(sc)==book['views'][key]['camera']
        assert ('Display profile'in sc)==bool(change)
        if change:assert sc['Display profile']==book['sources']['net']
        pose=settings(sc,label,quality,device)
        if not change:data['pose']=pose
        assert data['pose']==pose
        print('Expose',c,label,change,quality,pose['width'],pose['height'],pose['samples'],device,flush=True)
        png=CACHE/('Nose-'+str(change)+'.png')
        note=png.with_suffix('.json')
        assert png.resolve()==png and not note.is_symlink()
        proof=dict(source=sig,scene=name,label=label,variant=change,pose=pose,quality=quality)
        if png.exists():
            assert read(note)==dict(recipe=proof,digest=digest(png))
        else:
            assert not note.exists()
            sc.render.filepath=str(png)
            start=time.monotonic()
            bpy.ops.render.render(write_still=True,scene=sc.name)
            assert pose==dict(record(sc,device),diffusers=pose['diffusers'])
            for name,w,h,watts in pose['diffusers']:
                lamp=sc.objects[name].data
                assert abs(lamp.size-w)+abs(lamp.size_y-h)<1e-5 and lamp.energy==watts
            print('Baked',c,label,change,round(time.monotonic()-start,2),flush=True)
            with note.open('x',encoding='utf8')as out:
                json.dump(dict(recipe=proof,digest=digest(png)),out,allow_nan=False)
        data['frames'].append(dict(file=png.name,digest=digest(png),note=digest(note)))
    assert digest(root/book['file'])==book['sha256']
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(PROCESS),str(work)],
                   input=json.dumps(data,allow_nan=False).encode(),check=True)
    assert sheet.is_file() and digest(sheet)==read(receipt)['sha256']
    print('Approved pair',c,label,sheet.stat().st_size,flush=True)


def run(quality,device,group,codes):
    assert __debug__ and quality in ('draft','print') and device in ('CPU','OPTIX')
    for c in codes:
        book=studio.access(c)
        photo=[str(j)for j in FRONT[c]]
        plan=photo+list(PASSES)
        labels={'all':plan,'front':photo,'first':photo[:1],'body':list(PASSES),
                'primary':photo[:1]+['Side'],'inspection':['Clay','Zebra','Wire']}.get(group,[group])
        assert set(labels)<=set(plan)
        for label in labels:pair(c,label,book,quality,device)
        bpy.ops.wm.read_factory_settings(use_empty=True)


if __name__=='__main__':
    run(*args[2:5],args[5:])
