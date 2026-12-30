"""Photograph the stock lining and its ten optional local replacements.

Use the same 120 x 80 pixel camera guide in each pair. Matte and reflected
line exposures inspect seam tangency. They are real geometry passes with
no comparison guides composited over the render.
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
import forebody_matched as bench
from forebody_fairing_camera import record, stripe, wire
from forebody_surface import args, root, work, read, digest, show

PLATE = HERE/'forebody_port_chart.py'
VIEWS = ('Paint','Clay','Zebra','Wire')


def samples():
    clay=bpy.data.materials.new('Roll hoop / Plaster')
    clay.use_nodes=True
    bs,=(q for q in clay.node_tree.nodes if q.type=='BSDF_PRINCIPLED')
    for name,value in [('Base Color',(.49,.498,.514,1)),('Roughness',.52),
                       ('Coat Weight',.035),('Metallic',.02)]:
        bs.inputs[name].default_value=value
    grid=wire()
    for n in grid.node_tree.nodes:
        if n.type=='WIREFRAME':
            n.inputs[0].default_value=.62
    return dict(Paint=None,Clay=clay,Zebra=stripe(),Wire=grid)


def capture(sc,device,mat,kind,high):
    show(sc)
    line=kind in ('Zebra','Wire')
    n={'Paint':84,'Clay':40,'Zebra':12,'Wire':10}[kind] if high else (4 if line else 8)
    sc.render.resolution_x=1200 if high else 600
    sc.render.resolution_y=sc.render.resolution_x*2//3
    sc.render.film_transparent=False
    sc.render.use_simplify=False
    sc.view_layers[0].material_override=mat
    sc.cycles.samples=n
    sc.cycles.use_denoising=not line
    sc.cycles.use_adaptive_sampling=high and not line
    bpy.context.view_layer.update()
    p=record(sc,device)
    assert p['width']==sc.render.resolution_x and p['samples']==n
    return p


def pair(code,mode,device):
    high=mode=='print'
    plate=work/'audit'/(code+'-PortsStudy.webp')
    note=work/'checks'/(code+'-PortsStudy.json')
    assert plate.exists()==note.exists()
    authors={name:digest(HERE/name) for name in (Path(__file__).name,PLATE.name,
                                                  'forebody_fairing_camera.py')}
    src=bench.stamps([code])
    if high and note.exists():
        receipt=read(note)
        assert receipt['sources']==src and receipt['authors']==authors
        assert digest(plate)==receipt['sha256']
        print('Current',code,flush=True)
        return
    guides=bench.guides([code])
    cards=guides[code]
    guides[code]={k:cards[k] for k in 'AMN'}
    bench.setup([code],guides)
    checked=bench.check([code],guides)
    settings=samples()
    assert cards['M']['png']==cards['N']['png']
    report=dict(code=code,reference=cards['M'],members=checked,sources=src,
                authors=authors,shots={})
    rootdir=work/'profile'
    for i,key in enumerate('MN'):
        scene=bpy.data.scenes[checked[code+'-'+key]['name']]
        for kind in VIEWS:
            p=capture(scene,device,settings[kind],kind,high)
            view=report['shots'].setdefault(kind,dict(rig=p,frames=[]))
            assert view['rig']==p,(code,key,kind)
            assert not scene.timeline_markers and bench.reproject(scene,cards[key])<.04
            if mode=='probe':
                continue
            path=rootdir/f'Port-{kind}-{i}.png'
            info=path.with_suffix('.json')
            assert all(f.resolve()==f and not f.is_symlink() for f in (path,info))
            sig=dict(code=code,rig=p,authors=authors,sources=src,index=i,view=kind)
            if path.exists():
                assert info.is_file() and digest(path)==read(info)['sha256']
            if not path.exists() or read(info)['signature']!=sig:
                eye=scene.camera
                scene.render.filepath=str(path)
                print('Port view',code,kind,key,p['width'],p['samples'],flush=True)
                bpy.ops.render.render(write_still=True,scene=scene.name)
                assert scene.camera==eye and record(scene,device)==p
                assert bench.reproject(scene,cards[key])<.04
                assert path.is_file() and path.stat().st_size>2600
                info.write_text(json.dumps(dict(signature=sig,sha256=digest(path)),allow_nan=False),encoding='utf8')
            view['frames'].append(dict(file=path.name,sha256=digest(path),receipt=digest(info)))
    assert src==bench.stamps([code])
    if mode=='probe':
        print('Port ready',code,flush=True)
        return
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(PLATE),str(root),str(work),mode],
                   input=json.dumps(report,allow_nan=False).encode('utf8'),check=True,cwd=HERE.parents[1])


if __name__=='__main__':
    action,engine,*cars=args[2:]
    assert __debug__ and action in ('probe','test','print') and engine in ('CPU','OPTIX')
    available=[c for c in bench.CARS if c!='VCARB-03']
    assert set(cars)<=set(available) and (action!='test' or len(cars)==1)
    for c in cars or available:
        pair(c,action,engine)
