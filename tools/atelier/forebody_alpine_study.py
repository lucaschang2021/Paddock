"""Compare the A526 shoulder assembly from the three registered angles.

Photograph the original and fitted part in the same scene conditions.
The Blender camera background never enters the render buffer.
"""
from pathlib import Path
import json
import os
import subprocess
import sys

import bpy

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import forebody_alpine_studio as studio
from forebody_fairing_camera import record
from forebody_port_study import samples
from forebody_surface import args, root, work, read, digest, show

CHART=HERE/'forebody_alpine_plate.py'
TARGET=work/'audit/A526-HornsStudy.webp'
RESULT=work/'checks/A526-HornsStudy.json'


def settings(sc,device,mat,kind):
    show(sc)
    lines=kind in ('Zebra','Wire')
    sc.render.resolution_x=1536
    sc.render.resolution_y=768
    sc.render.resolution_percentage=100
    sc.render.film_transparent=False
    sc.render.use_simplify=False
    sc.view_layers[0].material_override=mat
    sc.cycles.samples={'Paint':96,'Clay':56,'Zebra':16,'Wire':14}[kind]
    sc.cycles.use_denoising=not lines
    sc.cycles.use_adaptive_sampling=not lines
    bpy.context.view_layer.update()
    assert not sc.timeline_markers and not sc.render.use_compositing and not sc.render.use_sequencer
    return record(sc,device)


def expose(mode,device):
    source=studio.inputs()
    book=read(studio.NOTE)
    assert book['sources']==source and book['sha256']==digest(studio.BOOK)
    stamp=dict(studio=digest(studio.NOTE),drawing=digest(studio.PART),
               library=book['sha256'],authors={s:digest(HERE/s) for s in (
                   Path(__file__).name,CHART.name,'forebody_port_study.py','forebody_fairing_camera.py')})
    assert TARGET.is_file()==RESULT.is_file()
    if RESULT.is_file():
        assert read(RESULT)['sources']==stamp and read(RESULT)['sha256']==digest(TARGET)
        return
    bpy.ops.wm.open_mainfile(filepath=str(studio.BOOK),load_ui=False,use_scripts=False)
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    deck=studio.guides(False)
    report=dict(code=studio.CODE,sources=stamp,references=deck,shots={})
    materials=samples()
    for key in studio.KEYS:
        for kind,mat in materials.items():
            if kind!='Paint' and key!='Alternate':
                continue
            label=key if kind=='Paint' else kind
            for i in (0,1):
                scene=bpy.data.scenes[studio.title(key,i)]
                p=settings(scene,device,mat,kind)
                assert studio.bench.reproject(scene,deck[key])<.04
                view=report['shots'].setdefault(label,dict(rig=p,frames=[]))
                assert p==view['rig'] and scene['Variant']==i and scene['Pair']==key
                assert scene['Photo pixels']==deck[key]['png']
                print('Registered',label,i,p['width'],p['samples'],flush=True)
                if mode=='probe':
                    continue
                png=work/'profile'/f'Horn-{label}-{i}.png'
                tmp=png.with_suffix('.json')
                assert all(f.resolve()==f and not f.is_symlink() for f in (png,tmp))
                sig=dict(sources=stamp,index=i,label=label,rig=p)
                if png.is_file():
                    assert tmp.is_file() and read(tmp)==dict(signature=sig,sha256=digest(png))
                else:
                    assert not tmp.exists()
                    scene.render.filepath=str(png)
                    bpy.ops.render.render(write_still=True,scene=scene.name)
                    assert record(scene,device)==p and studio.bench.reproject(scene,deck[key])<.04
                    with tmp.open('x',encoding='utf8') as out:
                        json.dump(dict(signature=sig,sha256=digest(png)),out,allow_nan=False)
                view['frames'].append(dict(file=png.name,sha256=digest(png),note=digest(tmp)))
    assert source==studio.inputs() and book['sha256']==digest(studio.BOOK)
    if mode=='print':
        subprocess.run([studio.PY,'-B',str(CHART),str(root),str(work)],
                       input=json.dumps(report,allow_nan=False).encode(),check=True,cwd=HERE.parents[1])
        assert digest(TARGET)==read(RESULT)['sha256']


if __name__=='__main__':
    action,engine=args[2:]
    assert __debug__ and action in ('probe','print') and engine in ('CPU','OPTIX')
    expose(action,engine)
