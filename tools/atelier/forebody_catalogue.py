"""Render the GLB together with its verified Display parts. One named PNG or light sweep at a time.

Never copy a heavy scene to stage it. Verified phone prints are exported
right after each camera, before opening a second shot. Interrupted sweeps
resume only if model, sampling, exposure, light path and frame hashes match.
"""
from pathlib import Path
import json,sys,os,subprocess,time
import bpy
sys.dont_write_bytecode=True
source=Path(__file__).resolve().parent
sys.path.insert(0,str(source))
import track_studio as studio
import forebody_outfit as outfit
from sweep import configure_shot,write_setup,encode
from sweep_spec import COUNT,FPS,station
from motion import complete
from light_groups import combine_linear
from edition import ASSETS,TRACK
from lights import inspection_panels

read=lambda path:json.loads(path.read_bytes())
hashfile=studio.digest
python=Path(os.environ['ATELIER_FIT_PY']).resolve()


def publish(path,row):
    tmp=path.with_suffix('.pending')
    assert not path.is_symlink() and not tmp.exists() and not tmp.is_symlink()
    tmp.write_text(json.dumps(row,ensure_ascii=False,sort_keys=True,indent=1,allow_nan=False),
                   encoding='utf8')
    tmp.replace(path)


def remove(path,base):
    assert path.parent.resolve()==base.resolve() and not path.is_symlink()
    if path.is_file():path.unlink()


def checked(options,code,key,glb):
    meta=options.out.parent/'checks'/(code+'-portable.json')
    target=ASSETS/'Stills'/(code+'-'+key+('.mp4' if key=='light'else '.jpg'))
    assert target.is_file() and not target.is_symlink()
    item=read(meta).get(target.name) if meta.is_file() else None
    if item:
        assert item['mobile']==hashfile(target)
        return (item['glb']==glb and item.get('display')==options.display
                and item['exposure'].get('method')==hashfile(source/'forebody_outfit.py')
                and item['tool']==hashfile(source/'forebody_media.py'))
    return False


def phone(options,code,key,glb):
    subprocess.run([str(python),'-B',str(source/'forebody_media.py'),str(options.models),
                    str(options.out.parent),'encode',code,key],check=True,cwd=source.parents[1])
    assert checked(options,code,key,glb)


def prints(options,code,glb):
    assert not options.no_render and not options.save
    for view in options.views:
        assert view in ('hero','front','cockpit','feature','side','angle','survey','mix1','mix2','mix3')
        if checked(options,code,view,glb):
            print('Current',code,view,flush=True)
            continue
        base=options.out/(code+'-'+view+'.png')
        receipt=base.with_suffix('.json')
        assert not base.is_symlink() and not receipt.is_symlink()
        if base.is_file() or receipt.is_file():
            # A print may have succeeded before a phone encoder interruption.
            assert base.is_file() and receipt.is_file()
            prior=read(receipt)
            assert prior['code']==code and prior['scene']==view and prior['png']==hashfile(base)
            # Resume the encoder only if the signed scene and camera are
            # still current. Never let a stale print block its replacement.
            if (prior['glb']!=glb or prior['display']!=options.display or
                prior['method']!=hashfile(source/'forebody_outfit.py') or
                prior['resolution'][0]!=options.width or prior['samples']!=options.samples):
                print('Superseded staging pair',code,view,flush=True)
                remove(base,options.out)
                remove(receipt,options.out)
        if not base.exists():outfit.exposure(options,code,view,base,receipt)
        phone(options,code,view,glb)
        remove(base,options.out)
        remove(receipt,options.out)


def sweep(options,code,glb):
    base=options.out.parent/'frames'
    assert base.is_dir()and not base.is_symlink()
    register=base/'photometry.json'
    progress=base/'roll.json'
    movie=base/'travelling.mp4'
    frames=[base/f'{n:04d}.png' for n in range(COUNT)]
    files=frames+[register,progress,movie,base/'constant.exr',base/'constant.json']
    assert all(not p.is_symlink()for p in files)
    assert not (base/'travelling.partial.mp4').exists()
    assert not (base/'constant.partial.exr').exists()
    assert 32<=options.samples<=96 and options.width>=1152 and options.width%16==0
    current=checked(options,code,'light',glb)
    if current and not register.exists():
        print('Installed sweep',code,flush=True)
        return
    fixed=160
    data=dict(code=code,glb=glb,display=options.display,method=hashfile(source/'forebody_outfit.py'),base=fixed,count=COUNT,fps=FPS,width=options.width,
              samples=options.samples,exposure=options.exposure,renderer=bpy.app.version_string,
              device=options.device,hdri=hashfile(options.hdri),algorithm=hashfile(Path(__file__)),
              gallery=hashfile(source/'forebody_gallery.py'),studio=hashfile(source/'track_studio.py'),
              panels=[q._asdict()for q in inspection_panels()],positions=[[station(n)]for n in range(COUNT)])
    data=json.loads(json.dumps(data,allow_nan=False))
    if register.is_file():assert read(register)==data
    else:
        assert not any(p.exists()for p in files)
        publish(register,data)
    previous=read(progress)if progress.exists()else {}
    if not current:
        remaining=[]
        for i,p in enumerate(frames):
            if not p.exists() or not complete(p,options.width) or previous.get(p.name)!=hashfile(p):
                if p.exists():remove(p,base)
                remaining.append(i)
        if remaining:
            scene=outfit.frame(options,code,'hero')
            assert scene['Display model']==options.display
            assert scene['Atelier • microfinish']==1 and scene['Atelier circuit']
            assert scene['Source model SHA-256']==glb
            configure_shot(scene,options)
            rig=write_setup(scene,base/'light.blend',save=False)
            combine_linear(scene,rig,base,fixed,hashfile(register))
            start=time.monotonic()
            for pos,n in enumerate(remaining):
                scene.frame_set(n+1)
                assert all(abs(q.location.x-station(n))<.00001 for q in rig)
                frame=frames[n]
                assert not frame.exists() and not frame.is_symlink()
                scene.render.filepath=str(frame)
                bpy.ops.render.render(write_still=True)
                if not complete(frame,options.width):raise ValueError(frame)
                previous[frame.name]=hashfile(frame)
                publish(progress,previous)
                elapsed=time.monotonic()-start
                print('Sweep',code,n+1,'/',COUNT,'s/frame',round(elapsed/(pos+1),2),flush=True)
            bpy.ops.wm.read_factory_settings(use_empty=True)
        assert len(previous)==len(frames)
        assert all(complete(p,options.width) and previous[p.name]==hashfile(p)for p in frames)
        encode(base,movie)
        phone(options,code,'light',glb)
    assert checked(options,code,'light',glb)
    for item in files:remove(item,base)
    print('Cleared verified sequence',code,flush=True)


if __name__=='__main__':
    opts=studio.arguments()
    mode=os.environ.get('ATELIER_MOBILE_PASS','prints')
    assert mode in ('prints','sweep')
    assert TRACK and __debug__ and python.is_file() and opts.out.name=='profile'
    assert opts.out.parent.name=='latest' and opts.out.parent.parent.name=='paddock_atelier'
    assert opts.models.name=='Forebody' and not opts.out.is_symlink()
    for k in opts.cars:
        approved=read(opts.out.parent/'checks'/(k+'-revised-Surfaces.json'))['row']
        assert approved==read(opts.models/'Surfaces.json')[k]
        assert approved['sha256']==hashfile(opts.models/(k+'.glb'))
        opts.display=outfit.installed(opts.models,k)['installed']
        globals()[mode](opts,k,approved['sha256'])
