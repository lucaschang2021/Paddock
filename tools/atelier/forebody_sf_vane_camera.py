"""Three registered views of the SF-26 and FW48 vanes, plus tooling views."""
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
BOARD=HERE/'forebody_sf_vane_chart.py'


def expose(side,source,shots,device,jobs,which):
    code=source['code']
    high=source['quality']=='print'
    width=1536 if high else 792
    for key in which:
        # The same calibrated camera goes to both versions. Move only
        # the inspection view, from the intake onto the right-hand return.
        studio_key=key if key!='Reverse' else 'Primary'
        sc,extras=studio.configure(code,studio_key,jobs.get(key),width,high)
        if key in SCOPE:
            eye=sc.camera
            shift=read(ed.register(code))['shift']
            offset=Vector((-1.676,-1.02,.512))
            if code=='SF-26':
                centre=Vector((shift+.323,-.074,.969))
            else:
                centre=Vector((shift+.156,-.092,.952))
                offset=Vector((-1.653,-.911,.233))
            eye.location=centre+offset
            eye.rotation_euler=(-offset).to_track_quat('-Z','Y').to_euler()
            eye.data.ortho_scale=.385
            extras=dict(point=list(centre),axis=list(offset))
            bpy.context.view_layer.update()
        settings=studio.record(sc,device)
        if key not in shots:
            shots[key]=dict(rig=settings,setup=extras,frames=[])
        view=shots[key]
        assert settings==view['rig'] and extras==view['setup'], (code,key,settings,view['rig'])
        assert settings['width']==width and settings['height']*3==width*2
        frame=studio.PROOF/f'Vane-{key}-{side}.png'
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
                assert sc.camera.data.type=='ORTHO' and abs(sc.camera.data.ortho_scale-.385)<1.e-6
            assert frame.stat().st_size>3000, (code,key,'blank')
            with note.open('w',encoding='utf8') as fp:
                json.dump(dict(signature=sig,sha256=digest(frame)),fp,allow_nan=False)
        view['frames'].append(dict(file=frame.name,sha256=digest(frame),receipt=digest(note)))


def evaluate(code,quality,device):
    coat=code=='FW48-Copper'
    if coat:
        import forebody_copper_pass as fit
        code='FW48'
    else:
        import forebody_sf_vane_pass as fit
    assert code in ('SF-26','FW48')
    boxes=[(1700,220,2180,540),(1610,180,2150,540),(895,0,1597,468)] if code=='SF-26' else None
    path,receipt=ed.path(code),ed.receipt(code)
    doc=surface_deck(root,code)
    layer=doc['copper' if coat else 'vanes']
    parent=layer['parent']
    original=fit.prior(path)
    label=code+('-Copper' if coat else '-Vanes')+('Study' if quality=='print' else 'Trial')
    check=CHECK/(label+'.json')
    mark=ed.CHECKS/(code+'-Vanes.json')
    data=read(mark)
    job=doc['vanes']['packet']
    assert digest(original)==parent and data['sha256']==digest(root/data['file'])==job['source']
    assert digest(mark)==job['checks']
    sources=dict(code=code,quality=quality,parent=parent,current=doc['sha256'],step=job['source'],
                 checks=job['checks'],tool=digest(Path(__file__)),chart=digest(BOARD),
                 lens=digest(HERE/'forebody_tip_lens.py'),register=digest(ed.register(code)),
                 studio=digest(Path(studio.__file__)),photos={})
    if coat:
        sources['recipe']=layer['recipe']
    jobs={}
    for i,(key,photo) in enumerate(zip(IMAGES+('Reverse',),data['photos'],strict=True)):
        name=photo['file']
        assert digest(REF/name)==photo['sha256']
        sources['photos'][name]=photo['sha256']
        box=boxes[i] if boxes else photo['rect']
        assert (box[2]-box[0])*2==(box[3]-box[1])*3
        eye=np.array(photo['lens'],float)
        if code=='SF-26':
            eye[-2:]-=photo['translation']
        jobs[key]=('entry',eye,tuple(box),name,(0,0))
    if check.is_file():
        prior = read(check)
        if prior['sources'] == sources:
            assert digest(work/'audit'/prior['file']) == prior['sha256']
            print('Current', label, flush=True)
            return
    shots = {}
    link = root/('.'+code+'-Vanes.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        # The link shares the snapshot bytes and gives the relative
        # libraries the same parent folder for this one comparison.
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                status=fit.inspect(code,doc) if coat else fit.inspect(code, doc, job)
                assert status==layer['groups']
            else:
                assert fit.prior(receipt).is_file() and digest(fit.prior(receipt)) == layer['record']
                assert read(fit.prior(receipt))['sha256'] == parent
            expose(side,sources,shots,device,jobs,IMAGES+('Reverse',)+(() if coat else SCOPE))
    finally:
        if link.is_file() and not link.is_symlink() and link.samefile(original):
            link.unlink()
    assert digest(path) == doc['sha256'] and digest(original) == parent
    payload = dict(sources=sources, shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(BOARD), str(root), str(work)],
                   input=json.dumps(payload, allow_nan=False).encode('utf8'),
                   check=True, cwd=HERE.parents[1])
    assert read(check)['sources'] == sources


if __name__ == '__main__':
    mode, engine, *codes = ed.args[2:]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU', 'OPTIX')
    assert codes and (mode == 'print' or len(codes) == 1)
    for name in codes:
        evaluate(name, mode, engine)
