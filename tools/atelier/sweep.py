"""Slide a physical inspection arch across fixed, packed Cycles scenes.

There are no image transforms, cross-fades or frame interpolators. The asset
being moved is the 3D set of area lights. Keep the camera and sampling seed
fixed so a change in highlight shape can be attributed to the surface.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import time

import bpy

from comparison import KEYS
from framing import inspection_arch
from grid import GRID
from lights import inspection_panels
from light_groups import combine_linear
from motion import complete
from photography import configure
from sweep_spec import COUNT, FPS, cases, station


def write_setup(scene, path, *, save=True):
    # Every integer frame is keyed explicitly, for repeatable inspection
    # in Blender as well as a direct mapping to the player's timeline.
    rig=inspection_arch(0.)
    scene.frame_start=1
    scene.frame_end=COUNT
    scene.render.fps=FPS
    scene.render.fps_base=1.
    scene.render.use_motion_blur=False
    for i in range(COUNT):
        for strip in rig:
            strip.location.x=station(i)
            strip.keyframe_insert(data_path='location',index=0,frame=i+1,group='Longitudinal position')
    scene.frame_set(COUNT//2+1)
    bpy.context.view_layer.update()
    scene.render.filepath='//Frames/'+path.stem+'-'
    if not save:return rig
    bpy.context.preferences.filepaths.save_version=0
    if scene.get('Atelier series')=='track':
        bpy.context.preferences.filepaths.file_preview_type='NONE'
        from portable_paths import local_images
        from track_library import share
        local_images()
        share(scene,path)
    # Keep packed textures relative even when the working drive is not
    # the same as the archive drive on Windows.
    if scene.get('Atelier series')=='track':
        from track_library import save_staged
        save_staged(path)
    else:
        bpy.ops.wm.save_as_mainfile(filepath=str(path),compress=True,relative_remap=False)
    return rig


def configure_shot(scene,options):
    configure(options)
    scene.render.use_persistent_data=True
    scene.cycles.use_animated_seed=False
    scene.cycles.adaptive_threshold=.022
    # As for the W17 tracking shot, omit the still lens's mix with the
    # raw, noisy exposure. Use the full denoised Cycles result per frame.
    scene.render.use_compositing=False
    scene.view_layers[0].cycles.denoising_store_passes=False
    scene.render.image_settings.compression=14
    if options.device!='CPU' and scene.cycles.device!='GPU':
        raise RuntimeError('Requested rendering device is unavailable')


def encode(frames,destination):
    partial=destination.with_suffix('.partial.mp4')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-y','-framerate',str(FPS),
                    '-start_number','0','-i',str(frames/'%04d.png'),'-frames:v',str(COUNT),
                    '-map','0:v:0','-an','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
                    '-c:v','libx264','-crf','15','-preset','slow','-threads','6','-g','10',
                    '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',
                    '-movflags','+faststart',str(partial)],check=True)
    partial.replace(destination)


def render_case(key,base,options):
    output=options.destination/'Sweeps'
    frames=options.frames/key
    frames.mkdir(parents=True,exist_ok=True)
    movie=output/(key+'.mp4')
    project=output/(key+'.blend')
    stamp=frames/'parameters.json'
    record=dict(name=key,source=base.relative_to(options.root).as_posix(),
                sha256=sha256(base.read_bytes()).hexdigest(),width=options.width,
                samples=options.samples,fixedSamples=options.base_samples,frameCount=COUNT,fps=FPS,
                exposure=options.exposure,device=options.device,renderer=bpy.app.version_string,
                metres=[station(i) for i in range(COUNT)],lamps=[p._asdict() for p in inspection_panels()])
    identity=json.dumps(record,sort_keys=True,ensure_ascii=False,indent=2)+'\n'
    if options.reproduce:
        # Protect both the installed project and the original encoded
        # movie. Reconstruct reference frames only, in the scratch slot.
        from sweep_spec import original_capture
        match=original_capture(options.reproduce,key,identity)
        if match!=dict(source=record['sha256'],scene=sha256(project.read_bytes()).hexdigest(),
                       video=sha256(movie.read_bytes()).hexdigest()):
            raise ValueError('Archived inputs no longer match '+key)
        if (frames/'encoded.json').exists():raise ValueError('Occupied raw output directory')
    if stamp.exists():
        if stamp.read_text(encoding='utf-8')!=identity:
            raise ValueError(f'Incompatible capture parameters. Review the existing capture for {key} before reusing this slot.')
    elif any(frames.glob('*.png')):
        raise ValueError('Cannot resume a sequence without its parameter record')
    else:
        stamp.write_text(identity,encoding='utf-8',newline='\n')
    selected=options.frame if options.frame else range(COUNT)
    remaining=[n for n in selected if not complete(frames/f'{n:04d}.png',options.width)]
    start=time.monotonic()
    if remaining or not project.is_file() or options.setup:
        if options.track:
            from track_library import start_sweep
            start_sweep(base)
        else:
            bpy.ops.wm.open_mainfile(filepath=str(base),load_ui=False,use_scripts=False)
        scene=bpy.context.scene
        if scene.render.engine!='CYCLES' or scene.get('Atelier • microfinish')!=1:
            raise ValueError('Please use a packed Atelier feature or paint scene')
        if bool(scene.get('Atelier series')=='track')!=options.track:
            raise ValueError('Requested series and source do not match')
        if options.track and not (scene['Atelier circuit'] and scene['Atelier view']=='hero'):
            raise ValueError('Circuit sweeps require the complete racing livery')
        configure_shot(scene,options)
        rig=write_setup(scene,project,save=not options.reproduce)
        if options.setup:
            print(key,'inspection rig ready',flush=True)
            return
        if remaining and options.base_samples:
            combine_linear(scene,rig,frames,options.base_samples,sha256(identity.encode()).hexdigest())
        for i,n in enumerate(remaining):
            scene.frame_set(n+1)
            assert all(abs(light.location.x-station(n))<.00001 for light in rig)
            frame=frames/f'{n:04d}.png'
            scene.render.filepath=str(frame)
            bpy.ops.render.render(write_still=True)
            if not complete(frame,options.width):
                raise ValueError(frame)
            elapsed=time.monotonic()-start
            print(key,n+1,'of',COUNT,'x',station(n),'elapsed',round(elapsed,2),
                  's, average',round(elapsed/(i+1),2),'s',flush=True)
    if options.reproduce:return
    if not options.frame:
        if not all(complete(frames/f'{n:04d}.png',options.width) for n in range(COUNT)):
            raise RuntimeError('Missing a full Cycles frame')
        signature=frames/'encoded.json'
        info=dict(source=record['sha256'],scene=sha256(project.read_bytes()).hexdigest())
        if not remaining and signature.exists() and movie.exists():
            known=json.loads(signature.read_text(encoding='utf-8'))
            if known==dict(info,video=sha256(movie.read_bytes()).hexdigest()):
                print('Verified prior movie',movie,flush=True)
                return
        encode(frames,movie)
        info['video']=sha256(movie.read_bytes()).hexdigest()
        signature.write_text(json.dumps(info,indent=2)+'\n',encoding='utf-8')
        print('Completed',movie,round(time.monotonic()-start,1),'s',flush=True)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path,help='The folder containing Studio')
    parser.add_argument('frames',type=Path,help='A dedicated, resumable working directory')
    parser.add_argument('--destination',type=Path,help='Save Sweeps alongside Studio by default')
    parser.add_argument('--take',nargs='+',choices=[c.code.replace(' ','-') for c in GRID]+list(KEYS))
    parser.add_argument('--frame',nargs='+',type=int,help='Only render these zero-based frames')
    parser.add_argument('--track',action='store_true',help='11 circuit liveries, full car under the inspection arch')
    parser.add_argument('--reproduce',type=Path,help='Rebuild comparison frames only for a preserved capture manifest')
    parser.add_argument('--setup',action='store_true',help='Only create editable animated Blender files')
    parser.add_argument('--samples',type=int,default=56)
    parser.add_argument('--base-samples',type=int,default=192,
                        help='Cache the steady lighting in a linear EXR. 0 traces both light groups at once.')
    parser.add_argument('--width',type=int,default=1600)
    parser.add_argument('--threads',type=int,default=7)
    parser.add_argument('--device',default='CUDA',choices=('CUDA','OPTIX','METAL','CPU','HIP'))
    parser.set_defaults(exposure=-1.7,format='PNG')
    opts=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    if opts.base_samples<0 or min(opts.width,opts.threads,opts.samples)<1 or opts.width%16 or any(i not in range(COUNT) for i in opts.frame or ()):
        parser.error('Use a positive 16-pixel aligned width and valid frame indices')
    if opts.reproduce and (opts.setup or not opts.take or len(opts.take)!=1):
        parser.error('Reproduce one preserved --take at a time without --setup')
    opts.root=opts.root.resolve()
    opts.destination=(opts.destination or opts.root).resolve()
    (opts.destination/'Sweeps').mkdir(exist_ok=True,parents=True)
    opts.frames=opts.frames.resolve()
    for key,path in cases(opts.root,opts.track):
        if not opts.take or key in opts.take:
            render_case(key,path,opts)
