"""Repeatable Cycles cameras for the removable fittings and rolled inlet."""
from pathlib import Path
import json
import os
import subprocess
import sys
import bpy
from mathutils import Vector
import numpy as np

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import forebody_lip_camera as studio
from forebody_lip_camera import ed,digest,root,work,read,surface_deck,IMAGES,SCOPE,CHECK,REF
BOARD=HERE/'forebody_variant_chart.py'


def expose(side,source,shots,device,jobs,which):
    code=source['code']
    high=source['quality']=='print'
    width=1536 if high else 792
    for key in which:
        camera_key=key if key in IMAGES+SCOPE else 'Primary'
        sc,extras=studio.configure(code,camera_key,jobs.get(key,jobs['Primary']),width,high)
        if key=='Side':
            # The side registration is orthographic in a single strip of
            # test-1.jpg. Store the absolute rectangle used on the plate.
            offset=source['side']['offset']
            item=source['side']
            pose=tuple(np.array(item[k]) for k in ('uv','origin','back'))+(item['scale'],)
            view=('under',pose,tuple(item['rect']),item['file'],(0,offset))
            studio.lens.camera(sc,view,width)
            extras=dict(file=item['file'],sha256=item['sha256'],rect=item['absoluteRect'],
                        sidePose=source['side'])
            bpy.context.view_layer.update()
        if key in SCOPE:
            eye=sc.camera
            shift=read(ed.register(code))['shift']
            point,axis,size={
                'AMR26':((.19,-.158,.961),(-1.17,-1.59,.49),.484),
                'FW48':((.202,-.183,.933),(-1.41,-1.03,.392),.432),
                'SF-26':((.182,-.148,.934),(-1.07,-1.63,.296),.467),
                'VCARB-03':((.131,-.016,.894),(-1.93,-.485,.294),.421)}[code]
            if source['label']=='Casings':
                point,axis,size=(.245,-.207,.925),(-1.56,-1.20,.485),.48
            centre=Vector(point)
            centre.x+=shift
            offset=Vector(axis)
            eye.location=centre+offset
            eye.rotation_euler=(-offset).to_track_quat('-Z','Y').to_euler()
            eye.data.ortho_scale=size
            extras=dict(point=list(centre),axis=list(offset))
            bpy.context.view_layer.update()
        settings=studio.record(sc,device)
        if key not in shots:
            shots[key]=dict(rig=settings,setup=extras,frames=[])
        view=shots[key]
        assert settings==view['rig'] and extras==view['setup'], (code,key,settings,view['rig'])
        assert settings['width']==width and settings['height']*3==width*2
        frame=studio.PROOF/f'Variant-{key}-{side}.png'
        note=frame.with_suffix('.json')
        assert all(p.resolve()==p and not p.is_symlink() for p in (frame,note))
        sig=dict(code=code,source=source,rig=settings,side=side,key=key,content=extras)
        if frame.is_file():
            assert note.is_file() and read(note)['sha256']==digest(frame)
        if not frame.exists() or read(note)['signature']!=sig:
            print('Inspect',code,key,side,width,settings['samples'],flush=True)
            sc.render.filepath=str(frame)
            previous_eye=sc.camera
            bpy.ops.render.render(write_still=True,scene=sc.name)
            assert sc.camera==previous_eye and not sc.timeline_markers
            if key in SCOPE:
                assert sc.camera.data.type=='ORTHO' and abs(sc.camera.data.ortho_scale-size)<1.e-6
            assert frame.stat().st_size>3000, (code,key,'blank')
            with note.open('w',encoding='utf8') as fp:
                json.dump(dict(signature=sig,sha256=digest(frame)),fp,allow_nan=False)
        view['frames'].append(dict(file=frame.name,sha256=digest(frame),receipt=digest(note)))


def fitting(code,side):
    # The four scenes in the option file are already linked to the unmodified
    # test car, with identical settings and precisely the same parent lights.
    import forebody_wingcase_pass as option
    bpy.ops.wm.open_mainfile(filepath=str(option.BOOK),load_ui=False,use_scripts=False)
    for clay in (False,True):
        sc=bpy.data.scenes[option.name(clay,bool(side))]
        ed.show(sc)
        count=sum(option.PIN in ob for ob in sc.objects)
        assert count==2*side and not sc.library
        sc.name=ed.title(code,5 if clay else 2)
        assert sc.name==ed.title(code,5 if clay else 2)
    assert not any(lib.is_missing for lib in bpy.data.libraries)


def evaluate(code,quality,device):
    cases=code=='VCARB-03-cases'
    if cases:
        code='VCARB-03'
    tag='Casings' if cases else {'AMR26':'Flags','FW48':'Outrigger','SF-26':'Span','VCARB-03':'Radius'}[code]
    subject=code+'-'+tag
    mark=ed.CHECKS/(subject+'.json')
    data=read(mark)
    path,receipt=ed.path(code),ed.receipt(code)
    doc=surface_deck(root,code)
    label=subject+('Study' if quality=='print' else 'Trial')
    check=CHECK/(label+'.json')
    removable=code=='FW48' or cases
    if removable:
        import forebody_wingcase_pass as fit
        fit.use(code)
        book=read(fit.NOTE)
        layer=book['packets'][code]
        original=path
        released=fit.BOOK
        assert digest(fit.BOOK)==book['sha256'] and book['sources']==fit.recipe()
        assert layer['source']==data['sha256'] and layer['checks']==digest(mark)
        assert book['authors']==fit.authors()
        photos=data['photos'][:2] if cases else [data['photos'][i] for i in (0,2)]
    else:
        if code=='AMR26':
            import forebody_amr_flag_pass as fit
        else:
            import forebody_variant_pass as fit
        layer=doc[tag.lower()]
        released=path
        original=fit.prior(path)
        assert digest(original)==layer['parent']
        assert digest(fit.prior(receipt))==layer['record']
        assert layer['packet']['source']==data['sha256'] and layer['packet']['checks']==digest(mark)
        photos=[data['photos'][i] for i in ((0,2) if code=='SF-26' else range(4) if code=='AMR26' else (0,1,2))]
    sources=dict(code=code,quality=quality,parent=digest(original),current=digest(released),
                 label=tag,step=digest(root/data['file']),checks=digest(mark),
                 tool=digest(Path(__file__)),chart=digest(BOARD),register=digest(ed.register(code)),
                 lens=digest(HERE/'forebody_tip_lens.py'),studio=digest(Path(studio.__file__)),photos={})
    assert data['sha256']==sources['step']
    jobs={}
    for key,photo in zip((IMAGES+('Reverse','Front'))[:len(photos)],photos,strict=True):
        name=photo['file']
        assert digest(REF/name)==photo['sha256']
        sources['photos'][name]=photo['sha256']
        box=photo['rect']
        assert (box[2]-box[0])*2==(box[3]-box[1])*3
        eye=np.array(photo['lens'],float)
        eye[-2:]-=photo['translation']
        jobs[key]=('entry',eye,tuple(box),name,(0,0))
    keys=tuple(jobs)
    if code=='SF-26' or cases:
        keys+=('Side',)
        photograph=data['photos'][2 if cases else 3]
        assert digest(REF/photograph['file'])==photograph['sha256']
        sources['photos'][photograph['file']]=photograph['sha256']
        sources['side']={k:photograph[k]for k in ('file','sha256','origin','uv','back','scale','rect','offset','absoluteRect')}
    if check.is_file():
        prior=read(check)
        if prior['sources']==sources:
            assert digest(work/'audit'/prior['file'])==prior['sha256']
            print('Current',label,flush=True)
            return
    shots={}
    link=root/('.'+subject+'.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve()==link
    try:
        if not removable:
            os.link(original,link)
        for side in (0,1):
            if removable:
                fitting(code,side)
            else:
                fit.open_scene(path if side else link)
                assert not any(lib.is_missing for lib in bpy.data.libraries)
                if side:
                    assert fit.inspect(code,doc,layer['packet'])==layer['groups']
            expose(side,sources,shots,device,jobs,keys+SCOPE)
    finally:
        if link.is_file() and not link.is_symlink() and link.samefile(original):
            link.unlink()
    assert digest(released)==sources['current'] and digest(original)==sources['parent']
    payload=dict(sources=sources,shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(BOARD),str(root),str(work)],
                   input=json.dumps(payload,allow_nan=False).encode('utf8'),check=True,cwd=HERE.parents[1])
    assert read(check)['sources']==sources


if __name__ == '__main__':
    mode, engine, *codes = ed.args[2:]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU', 'OPTIX')
    assert codes and (mode == 'print' or len(codes) == 1)
    for name in codes:
        evaluate(name, mode, engine)
