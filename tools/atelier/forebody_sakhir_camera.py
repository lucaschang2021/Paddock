"""Render the mounted and bare intake from the same exterior and inspection eyes."""
from pathlib import Path
import json
import os
import sys
import subprocess
import bpy

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from forebody_sakhir_pass import (args,root,work,read,digest,kit,BOOK,NOTE,name,aim,
                                  clay_camera,show,review,recipe)
from forebody_fairing_camera import record,stripe,wire

BOARD=HERE/'forebody_sakhir_chart.py'
SCRATCH=work/'profile'
LEVELS=('Track','Angle','Clay','Zebra','Wire')


def rig(scene,packet,key,high):
    show(scene)
    w=1360 if high else 680
    if key in ('Track','Angle'):
        aim(scene,packet,key,w)
    else:
        clay_camera(scene,packet['code'],w)
        if key=='Zebra':
            scene.view_layers[0].material_override=stripe()
        if key=='Wire':
            mat=wire()
            for n in mat.node_tree.nodes:
                if n.type=='WIREFRAME':
                    n.inputs[0].default_value=.48
            scene.view_layers[0].material_override=mat
    scene.render.engine='CYCLES'
    scene.render.image_settings.file_format='PNG'
    scene.render.film_transparent=False
    scene.render.use_simplify=False
    c=scene.cycles
    c.samples=({'Track':92,'Angle':96,'Clay':56,'Zebra':12,'Wire':10}[key] if high else 8)
    c.seed=914
    c.use_denoising=key not in ('Zebra','Wire')
    c.use_adaptive_sampling=c.use_denoising and high
    c.max_bounces=5
    bpy.context.view_layer.update()
    assert scene.camera and scene.render.resolution_y*17==w*11
    return scene


def expose(sc,signature):
    key,side=signature['key'],signature['side']
    frame=SCRATCH/f'Sakhir-{key}-{side}.png'
    note=frame.with_suffix('.json')
    assert all(f.resolve()==f and not f.is_symlink() for f in (frame,note))
    if frame.exists():
        assert note.is_file() and read(note)['sha256']==digest(frame)
    if not frame.exists() or read(note)['signature']!=signature:
        print('Exposure',signature['source']['code'],key,side,sc.cycles.samples,flush=True)
        sc.render.filepath=str(frame)
        bpy.ops.render.render(write_still=True,scene=sc.name)
        assert frame.is_file() and frame.stat().st_size>3000
        data=dict(signature=signature,sha256=digest(frame))
        note.write_text(json.dumps(data,allow_nan=False),'utf8')
    return dict(file=frame.name,sha256=digest(frame),receipt=digest(note))


def inspect(code,mode,device,doc):
    high=mode=='print'
    packet=doc['packets'][code]
    out=code+'-Sakhir'+('Study' if high else 'Trial')
    info=work/'checks'/(out+'.json')
    sheet=work/'audit'/(out+'.webp')
    source=dict(code=code,quality=mode,engine=device,model=digest(BOOK),record=digest(NOTE),
                step=packet['source'],cad=packet['checks'],authors={q.name:digest(q) for q in
                (Path(__file__),BOARD,HERE/'forebody_fairing_camera.py',HERE/'forebody_tip_lens.py')})
    if info.exists() and read(info)['sources']==source:
        assert read(info)['sha256']==digest(sheet)
        print('Matched',out,flush=True)
        return
    shots={}
    for key in LEVELS:
        test=[]
        for side in (0,1):
            sc=bpy.data.scenes[name(code,key not in ('Track','Angle'),bool(side))]
            rig(sc,packet,key,high)
            state=record(sc,device)
            if not side:
                shots[key]=dict(rig=state,frames=test)
            assert shots[key]['rig']==state
            test.append(expose(sc,dict(source=source,key=key,side=side,rig=state)))
        assert test[0]['sha256']!=test[1]['sha256']
    data=dict(sources=source,shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(BOARD),str(root),str(work)],
                   input=json.dumps(data,allow_nan=False).encode(),check=True,cwd=HERE.parents[1])
    assert read(info)['sources']==source and read(info)['sha256']==digest(sheet)


if __name__=='__main__':
    mode,device,*codes=args[2:]
    assert __debug__ and mode in ('test','print') and device in ('OPTIX','CPU')
    doc=read(NOTE)
    assert doc['authors']==kit.authors() and doc['sources']==recipe() and doc['sha256']==digest(BOOK)
    bpy.ops.wm.open_mainfile(filepath=str(BOOK),load_ui=False,use_scripts=False)
    assert review(doc['packets'])==doc['entries']
    for code in codes or kit.CODES:
        inspect(code,mode,device,doc)
