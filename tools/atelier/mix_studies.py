"""Trace the three individual GLB colour options of each car at the viewer's default lens."""
from argparse import ArgumentParser, Namespace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from colourways import colours
from framing import pose
from grid import GRID
from photography import shoot

# A 16:10 viewport in clean mode. Use the same orbit as preview.html, not
# the slightly longer lens of the factory hero prints.
LENS=dict(view=0,yaw=-.733,pitch=.318,centre=[-.268,.408,0.],aspect=1.6,span=5.96/1.015)
HERE=Path(__file__).resolve().parent


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def take(opt,car,index,folder,product,stills,signature):
    code=car.code.replace(' ','-')
    model=opt.root/'GLB'/(code+'.glb')
    name=f'{code}-mix{index}'
    png=product/(name+'.png')
    jpg=stills/(name+'.jpg')
    record=folder/(name+'.json')
    settings=dict(team=car.id,model=code,number=index,glb=digest(model),
                  paint=colours(car.id)['mixes'][index-1],livery='season',lens=LENS,
                  width=opt.width,height=round(opt.width/LENS['aspect']),samples=opt.samples,
                  renderer='Cycles',version=bpy.app.version_string,inputs=signature)
    if record.exists() and png.exists() and jpg.exists():
        old=json.loads(record.read_text(encoding='utf-8'))
        if old==dict(settings,png=digest(png),jpg=digest(jpg)):
            print('Verified',name,flush=True)
            return old
    with TemporaryDirectory(dir=folder) as tmp:
        directory=Path(tmp)
        frame=directory/'lens.json'
        frame.write_text(json.dumps(LENS),encoding='utf-8')
        options=Namespace(car=model,out=directory,hdri=opt.hdri,stills=directory,frame=frame,season=False,
                          mix=index,width=opt.width,samples=opt.samples,threads=opt.threads,device=opt.device,
                          format='PNG',exposure=-1.7,no_haze=False,save=False,save_hero=False,
                          no_render=False,microfinish=True)
        shoot(options,'hero')
        scene=bpy.context.scene
        assert scene.render.engine=='CYCLES' and scene.get('Atelier • microfinish')==1
        assert scene.cycles.samples==opt.samples and scene.view_settings.view_transform=='AgX'
        assert scene.camera and not scene.camera.data.dof.use_dof
        origin,rotation,distance=pose(LENS)
        lens=scene.camera.data
        assert (scene.camera.location-origin).length<.00001
        assert all((a-b).length<.00001 for a,b in zip(scene.camera.matrix_world.to_3x3(),rotation))
        assert abs(lens.lens-lens.sensor_width*distance/LENS['span'])<.0001
        assert scene.render.resolution_x==settings['width'] and scene.render.resolution_y==settings['height']
        materials=[m for m in bpy.data.materials if m.users and m.name.startswith('Livery.')]
        assert materials and all(m.name.split('.')[1]==f'mix{index}' for m in materials)
        assert all(f'mix{index}{ext}.png' in bpy.data.images for ext in ('','-rm'))
        for dst in (png,jpg):
            new=directory/(code+'-custom'+dst.suffix)
            assert new.stat().st_size>20000
            new.replace(dst)
    row=dict(settings,png=digest(png),jpg=digest(jpg))
    record.write_text(json.dumps(row,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return row


def render(opt):
    opt.root=opt.root.resolve()
    opt.hdri=opt.hdri.resolve()
    product=opt.root/'Paints'
    folder=opt.root/'Checks'/'Mixes'
    stills=opt.stills.resolve()
    for p in (product,folder,stills):
        p.mkdir(exist_ok=True,parents=True)
    signature={f:digest(HERE/f) for f in ['photography.py','microfinish.py','framing.py','lights.py']}
    signature['HDR']=digest(opt.hdri)
    rows=[take(opt,car,k,folder,product,stills,signature) for car in GRID
          if not opt.team or opt.team==car.id for k in ([opt.mix] if opt.mix else [1,2,3])]
    assert len({row['png'] for row in rows})==len(rows)==len({row['jpg'] for row in rows})
    if len(rows)==len(GRID)*3:
        (folder.parent/'Mixes.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(len(rows),'distinct Cycles finishes',flush=True)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--hdri',type=Path,required=True)
    parser.add_argument('--stills',type=Path,required=True)
    parser.add_argument('--width',type=int,default=2560)
    parser.add_argument('--samples',type=int,default=96)
    parser.add_argument('--threads',type=int,default=7)
    parser.add_argument('--device',choices=['AUTO','CPU','CUDA','OPTIX','HIP','METAL'],default='AUTO')
    parser.add_argument('--team',choices=[c.id for c in GRID])
    parser.add_argument('--mix',type=int,choices=[1,2,3])
    render(parser.parse_args())
