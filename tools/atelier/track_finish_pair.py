"""Direct Cycles comparisons against the preserved Track hero scenes.

The two passes use one lighting rig and one lens per target. No project
files are written. Use a single rolling folder for the small PNGs.
"""
from pathlib import Path
import sys
import os
import argparse
import json
import time

import bpy
from mathutils import Vector

HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))
os.environ['ATELIER_SERIES']='track'
from track_studio import CARS,digest,setup
from photography import configure

CAMERAS={
    # aim, camera offset and object-space width in metres
    'flank':((.185,.586,.464),(-1.19,4.32,.86),1.893),
    'keel':((-2.588,.027,.221),(-3.06,2.48,.861),1.137),
    'twill':((.455,.661,.351),(-.613,2.79,.422),.486),
}


def pose(scene,mode,options):
    aim,offset,span=CAMERAS[mode]
    cam=scene.camera
    cam.location=Vector(aim)+Vector(offset)
    cam.rotation_euler=(-Vector(offset)).to_track_quat('-Z','Y').to_euler()
    lens=cam.data
    lens.type='PERSP'
    lens.sensor_fit='HORIZONTAL'
    lens.sensor_width=36.
    lens.lens=36.*Vector(offset).length/span
    lens.dof.use_dof=False
    lens.shift_x=lens.shift_y=0.
    scene.render.resolution_y=options.width*9//16
    rig=[]
    for obj in scene.objects:
        if obj.type!='LIGHT':continue
        lamp=obj.data
        rig.append([obj.name,lamp.type,*list(obj.location),*list(obj.rotation_euler),*lamp.color,
                    lamp.energy,getattr(lamp,'size',0.),getattr(lamp,'size_y',0.)])
    return dict(lights=sorted(rig),eye=list(cam.location),euler=list(cam.rotation_euler),
                lens=lens.lens,sensor=lens.sensor_width,film=scene.view_settings.view_transform,
                look=scene.view_settings.look,ev=scene.view_settings.exposure,seed=scene.cycles.seed,
                samples=scene.cycles.samples,device=scene.cycles.device,
                pixels=[scene.render.resolution_x,scene.render.resolution_y])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('models',type=Path)
    parser.add_argument('baseline',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--hdri',type=Path,required=True)
    parser.add_argument('--cars',nargs='+',choices=list(CARS),default=['RB22','R26','W17'])
    parser.add_argument('--views',nargs='+',choices=list(CAMERAS),default=['flank','keel'])
    parser.add_argument('--samples',type=int,default=64)
    parser.add_argument('--threads',type=int,default=6)
    parser.add_argument('--width',type=int,default=1440)
    parser.add_argument('--device',choices=('CPU','OPTIX','METAL','HIP','CUDA'),default='OPTIX')
    parser.add_argument('--reuse-baseline',action='store_true')
    o=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    assert o.width%16==0 and o.out.is_dir()
    o.exposure=-1.7
    o.no_haze=False
    o.microfinish=True
    o.format='PNG'
    o.season=False
    for code in o.cars:
        start=time.monotonic()
        baseline=o.baseline/(code+'-hero.blend')
        source=digest(baseline)
        target=digest(o.models/(code+'.glb'))
        report=o.out/('Review-'+code+'.json')
        prior=json.loads(report.read_bytes()) if o.reuse_baseline and report.is_file() else {}
        outputs={}
        for revision in ('old','new'):
            if revision=='old':
                bpy.ops.wm.open_mainfile(filepath=str(baseline),load_ui=False,use_scripts=False)
                scene=bpy.context.scene
                assert scene['Source model SHA-256']!=target,code
            else:
                scene=setup(o,code,'hero')
                assert scene['Source model SHA-256']==target,code
            assert scene['Atelier model'].replace(' ','-')==code and scene.get('Atelier circuit')
            configure(o)
            assert scene.cycles.device==('CPU' if o.device=='CPU' else 'GPU')
            for mode in o.views:
                p=o.out/('Review-'+code+'-'+mode+'-'+revision+'.png')
                rig=pose(scene,mode,o)
                res=outputs.setdefault(mode,dict(setup=rig))
                assert rig==res['setup'],(code,mode,'camera/lamp mismatch')
                old=prior.get('views',{}).get(mode,{})
                if not (revision=='old' and prior.get('source')==source and old.get('setup')==rig
                        and p.exists() and digest(p)==old.get(revision)):
                    scene.render.filepath=str(p)
                    bpy.ops.render.render(write_still=True)
                res[revision]=digest(p)
                print('Plate',code,mode,revision,round(time.monotonic()-start,1),flush=True)
        assert source==digest(baseline)
        assert all(r['old']!=r['new'] for r in outputs.values())
        report.write_text(json.dumps(dict(code=code,source=source,target=target,views=outputs),
                                     ensure_ascii=False,indent=1)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
