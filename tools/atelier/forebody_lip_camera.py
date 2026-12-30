"""Two calibrated views of the installed Halo, inlet, camera bar and aerials.

The subject is framed in the source photograph. We do not fit the render to
the mouth, the camera ends, the aerials or the Halo. The VF-26 and R26 tool inspections
open the immediate snapshots to isolate the two vanes and the antenna plinths.
"""
from pathlib import Path
import json
import os
import subprocess
import sys

import bpy
from mathutils import Vector
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forebody_lip_pass as fit
import forebody_throat_pass as duct
import forebody_radio_pass as radio
import forebody_pickup_pass as arm
from forebody_lip_pass import ed, surface_deck
from forebody_fairing_camera import record, lens, stripe, wire
from forebody_fairing_pass import prior as previous
from forebody_sakhir_pass import clay_camera
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_lip_chart.py'
PROOF = work/'profile'
CHECK = work/'checks'
REF = work.parent/'shared'/'reference'
IMAGES = ('Primary','Alternate')
SCOPE = ('Clay','Zebra','Wire')

# Keep the wheel-based optical calibration, moving the crop only.
# (centre relative to the existing junction frame, width and top offset).
ROOFS = {
    'W17':      (.43,1.00,-.245), 'SF-26':  (.640,1.02,-.321),
    'MCL40':    (.578,.96,-.177), 'RB22':   (.59,1.01,-.315),
    'AMR26':    (.54,1.00,-.311), 'A526':   (.55,.94,-.203),
    'FW48':     (.46,1.00,-.317), 'VCARB-03':(.545,1.03,-.25),
    'VF-26':    (.44,1.00,-.236), 'R26':    (.385,.96,-.214),
    'MAC-26':   (.43,1.00,-.281),
}


def opening(code,box):
    x,y,u,v=box
    centre,scale,dz=ROOFS[code]
    length=u-x
    unit=round(length*scale/3)
    left=round(x+centre*length-unit*1.5)
    top=max(0,round(y+dz*length))
    return left,top,left+unit*3,top+unit*2


def alternate(code,b):
    t=np.array(b['lens'],float)
    width,height=b['size']
    t[4:]*=width/b['width']
    frame,back,d,k,uv=lens.vectors(t)
    v=np.array([.040,.496,0.])
    centre=frame@v*k/(1.-np.dot(v,back)/d)+uv
    # Half the driver and the complete housing where the photograph permits.
    unit=min(width//3,height//2,round(k*1.073/3))
    left=max(0,min(width-3*unit,round(centre[0]-unit*1.5)))
    top=max(0,min(height-2*unit,round(centre[1]-unit)))
    return ('alternate',t,(left,top,left+3*unit,top+2*unit),b['file'],(0,0))


def attachment(data):
    # Fix offset, roll and scale to the unchanged camera housing. Never
    # optimise one of the two cameras against a moving feature.
    frames={}
    for shot,key,name,box in (
        ('Primary','bra','gp-audi-4.webp',(1379,157,1709,377)),
        ('Alternate','barca','gp-barcelona-0.webp',(1830,238,2070,398))):
        seen=data['views'][key]
        t=np.array(seen['lens'],float)
        t[4:]*=seen['scale']
        s,dx,dy,r=seen['pose']
        pivot=np.array(seen['centre'])
        t[5:]=(t[5:]-pivot-[dx,dy])@np.linalg.inv([[s,r],[-r,s]])+pivot
        t[4]/=np.hypot(s,r)
        t[2]-=np.degrees(np.arctan2(r,s))
        frames[shot]=('bracket',t,box,name,(0,0))
    return frames


def configure(code,key,view,width,high,bracket=False):
    tooling=key in SCOPE
    sc=bpy.data.scenes[ed.title(code,5 if tooling else 2)]
    show(sc)
    # Frame markers on the workshop tour bind the production camera again
    # during render. This is an unsaved, isolated diagnostic session.
    sc.timeline_markers.clear()
    if tooling:
        sc.frame_set(1)
        show(sc)
        eye=clay_camera(sc,code,width)
        offset=Vector((-1.80,.385,.314))
        shift=read(ed.register(code))['shift']
        if bracket:
            offset=Vector((-.91,-1.676,.518))
            centre=Vector((shift+.155,-.171,.949))
        elif code=='R26':
            offset=Vector((-1.61,.925,.544))
            centre=Vector((shift+.200,0.,1.089))
        else:
            centre=Vector((shift+.115,0.,.897))
        eye.location=centre+offset
        eye.rotation_euler=(-offset).to_track_quat('-Z','Y').to_euler()
        eye.data.ortho_scale=.202 if bracket else .382
        sc.render.resolution_y=width*2//3
        sc.view_layers[0].material_override=None
        if key=='Zebra':
            sc.view_layers[0].material_override=stripe()
        elif key=='Wire':
            mat=wire()
            for n in mat.node_tree.nodes:
                if n.type=='WIREFRAME':
                    n.inputs[0].default_value=.52
            sc.view_layers[0].material_override=mat
        extras=dict(point=list(centre),axis=list(offset))
    else:
        _,t,box,name,origin=view
        assert not any(origin)
        eye=lens.camera(sc,view,width)
        if t[3]>10.:
            eye.data.clip_start=float(t[3])-5.
        extras=dict(file=name,sha256=digest(REF/name),rect=list(box),
                    lens=[float(a) for a in t])
    sc.render.engine='CYCLES'
    sc.render.film_transparent=False
    sc.render.use_simplify=False
    c=sc.cycles
    c.samples=({'Primary':108,'Alternate':108,'Clay':72,'Zebra':12,'Wire':10}[key]
               if high else 10)
    c.seed=4162
    c.max_bounces=6
    c.use_denoising=key not in ('Zebra','Wire')
    c.use_adaptive_sampling=c.use_denoising and high
    bpy.context.view_layer.update()
    return sc,extras


def expose(side,source,shots,device,jobs,which):
    code=source['code']
    high=source['quality']=='print'
    width=1536 if high else 792
    bracket='pickup' in source
    for key in which:
        sc,extras=configure(code,key,jobs.get(key),width,high,bracket)
        settings=record(sc,device)
        if key not in shots:
            shots[key]=dict(rig=settings,setup=extras,frames=[])
        view=shots[key]
        assert settings==view['rig'] and extras==view['setup'], (code,key,settings,view['rig'])
        assert settings['width']==width and settings['height']*3==width*2
        frame=PROOF/f'Lip-{key}-{side}.png'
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
                assert sc.camera.data.type=='ORTHO' and abs(sc.camera.data.ortho_scale-(.202 if bracket else .382))<1.e-6
            assert frame.stat().st_size>3000, (code,key,'blank')
            with note.open('w',encoding='utf8') as fp:
                json.dump(dict(signature=sig,sha256=digest(frame)),fp,allow_nan=False)
        view['frames'].append(dict(file=frame.name,sha256=digest(frame),receipt=digest(note)))


def evaluate(code,quality,device,bracket=False):
    path=ed.path(code)
    doc=surface_deck(root,code)
    needs=code in fit.lip.SCHEDULE
    issued='entryLip' in doc
    assert not issued or needs
    if needs and not issued:
        assert quality=='test'
        for f in (path,ed.receipt(code)):
            fit.retain(f)
    original=previous(path)
    base=doc['fairing']['parent']
    assert digest(original)==base
    secondary=read(CHECK/'Secondary.json')['cars'][code]
    key,t,box,name,offset=next(j for j in lens.layout(code) if j[0]=='halo')
    jobs=dict(Primary=(key,t,opening(code,box),name,offset),Alternate=alternate(code,secondary))
    assert digest(REF/secondary['file'])==secondary['sha256']
    mast=next(x['surface'] for x in read(CHECK/'InstalledHeads.json')['cars'] if x['code']==code)
    tips=mast['tips'] if code!='R26' else read(root/'Checks/R26-Radio.json')['photo']['tipsMM']
    profile=dict(span=round(mast['span'],3),windows=len(mast['windows']),
                 spacing=round(tips[1][2]-tips[0][2],3))
    source=dict(code=code,quality=quality,parent=base,current=doc['sha256'],cameraRevision=2,
                tool=digest(Path(__file__)),chart=digest(BOARD),reverse=secondary['lens'],
                lens=digest(HERE/'forebody_tip_lens.py'),register=digest(ed.register(code)),
                photos={j[3]:digest(REF/j[3]) for j in jobs.values()},profile=profile,
                band=fit.lip.signature(code) if needs else None)
    if bracket:
        assert code=='R26' and 'pickup' in doc
        original=arm.prior(path)
        base=doc['pickup']['parent']
        record=root/'Checks/R26-Pickup.json'
        assert digest(original)==base
        jobs=attachment(read(record)['photo'])
        source.update(parent=base,pickup=digest(record),photos={j[3]:digest(REF/j[3]) for j in jobs.values()})
    assert len(source['photos'])==2
    before=[(original,IMAGES)]
    tools=()
    if code=='VF-26':
        source['priorDuct']=doc['duct']['parent']
        assert digest(duct.prior(path))==source['priorDuct']
        before.append((duct.prior(path),SCOPE))
        tools=SCOPE
    if code=='R26':
        if 'radio' in doc:
            source['priorRadio']=doc['radio']['parent']
        else:
            assert quality=='test'
            for f in (path,ed.receipt(code)):
                radio.retain(f)
            source['priorRadio']=doc['sha256']
        assert digest(radio.prior(path))==source['priorRadio']
        source['instrument']=digest(root/'Checks/R26-Radio.json')
        before.append((original if bracket else radio.prior(path),SCOPE))
        tools=SCOPE
    note=CHECK/(code+('-Pickup' if bracket else '-Roof')+('Study.json' if quality=='print' else 'Trial.json'))
    if note.is_file():
        prior=read(note)
        if prior['sources']==source:
            assert prior['sha256']==digest(work/'audit'/prior['file'])
            print('Current',code,flush=True)
            return
    shots={}
    link=root/('.'+code+'-Inlet.link.blend')
    for f,parts in before:
        assert not link.exists() and not link.is_symlink() and link.resolve()==link
        try:
            os.link(f,link)
            fit.open_scene(link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            expose(0,source,shots,device,jobs,parts)
        finally:
            if link.is_file() and not link.is_symlink() and link.samefile(f):
                link.unlink()
    fit.open_scene(path)
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    if issued:
        assert fit.inspect(code,doc)==doc['entryLip']['groups']
    elif needs:
        fit.prepare(code,doc)
    if code=='R26':
        if 'pickup' in doc:
            layer=doc['pickup']
            assert arm.inspect(code,doc,layer['packet'])==layer['groups']
        elif 'radio' in doc:
            layer=doc['radio']
            assert radio.inspect(code,doc,layer['packet'])==layer['groups']
        else:
            radio.prepare(code,doc)
    expose(1,source,shots,device,jobs,IMAGES+tools)
    assert digest(original)==base and digest(path)==doc['sha256']
    payload=dict(sources=source,shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(BOARD),str(root),str(work)],
                   input=json.dumps(payload,allow_nan=False).encode('utf8'),
                   check=True,cwd=HERE.parents[1])
    assert read(note)['sources']==source


if __name__=='__main__':
    mode,engine,*codes=ed.args[2:]
    assert __debug__ and mode in ('test','print') and engine in ('CPU','OPTIX') and codes
    for code in codes:
        bracket=code=='R26-Pickup'
        code='R26' if bracket else code
        assert code in ROOFS
        evaluate(code,mode,engine,bracket)
