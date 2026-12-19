"""Render the W17 material study from three packed, editable Cycles sets.

The camera moves in the original 3D scenes. Fixed lights, geometry, noise seed
and materials let the viewer follow reflections across panels throughout a take.
"""
from argparse import ArgumentParser
import math
from pathlib import Path
from shutil import copyfile
import json
import struct
import subprocess
import time

import bpy
from mathutils import Matrix, Vector

from microfinish import apply
from optics import overhead, wet_lights

TAKES = [('front',48), ('cockpit',60), ('hero',84)]
FPS=24


def complete(path,width):
    """Do not resume from half-written frames after an interruption."""
    if not path.exists() or path.stat().st_size<36:
        return False
    with path.open('rb') as handle:
        head=handle.read(24)
        handle.seek(-12,2)
        end=handle.read(12)
    return (head.startswith(b'\x89PNG\r\n\x1a\n') and
            struct.unpack_from('>II',head,16)==(width,round(width*.625)) and
            end[4:8]==b'IEND')


def lens_at(cam,view,u):
    # A small ease keeps velocity across the cuts without a hard acceleration.
    t=.46*u+.54*u*u*(3-2*u)
    if view=='front':
        centre=(-1.62+.04*t,0,.468-.004*t)
        radius=9.5
        yaw=-math.pi/2+.115*t
        pitch=-.00285+.052*t
        span=2.115+.223*t
    elif view=='cockpit':
        centre=(.088+.76*t,-.072*(1-t),.523)
        radius=5.2
        yaw=-.216+.26*t
        pitch=1.092+.47*t
        span=2.216+.225*t
    else:
        centre=(-.374+.104*t,0,.418-.039*t)
        radius=10.25
        yaw=-.984+.474*t
        pitch=.401-.202*t
        span=5.42+.489*t
    right=Vector((math.cos(yaw),math.sin(yaw),0.))
    rear=Vector((math.sin(yaw)*math.cos(pitch),-math.cos(yaw)*math.cos(pitch),math.sin(pitch)))
    cam.location=Vector(centre)+radius*rear
    cam.rotation_euler=Matrix((right,rear.cross(right),rear)).transposed().to_euler()
    if cam.data.type=='ORTHO':
        cam.data.ortho_scale=span
    else:
        cam.data.lens=cam.data.sensor_width*radius/span


def render(root,frames,options):
    start=time.monotonic()
    cursor=0
    for view,count in TAKES:
        targets = [0,count//2,count-1] if options.test else range(count)
        targets = [(n,frames/f'{cursor+n:04d}.png') for n in targets
                   if not complete(frames/f'{cursor+n:04d}.png',options.width)]
        cursor+=count
        if not targets:
            continue
        bpy.ops.wm.open_mainfile(filepath=str(root/'Studio'/('W17-'+view+'.blend')),
                                 load_ui=False,use_scripts=False)
        scene=bpy.context.scene
        # Share the material and fixture edits with the 4K stills. Use
        # Cycles' denoised frame directly so the streaks stay stable in motion.
        apply(scene)
        scene.render.use_compositing=False
        scene.view_layers[0].cycles.denoising_store_passes=False
        if view=='front':
            scene.camera.data.dof.aperture_fstop=43
            wet_lights(scene)
        elif view=='cockpit':
            overhead(scene)
        if view=='hero':
            # The last low angle reaches well beyond the still camera's
            # flooring. Extend the mesh in object space to preserve texel size.
            plane=scene.objects['Stage • textured concrete'].data
            for vertex in plane.vertices:
                vertex.co.x*=8
                vertex.co.y*=8
            plane.update()
            scene.camera.data.clip_end=500
        scene.render.resolution_percentage=100
        scene.render.resolution_x=options.width
        scene.render.resolution_y=round(options.width*.625)
        scene.render.use_persistent_data=True
        scene.render.image_settings.file_format='PNG'
        scene.render.image_settings.compression=14
        scene.render.threads_mode='FIXED'
        scene.render.threads=options.threads
        scene.cycles.use_animated_seed=False
        scene.cycles.samples=options.samples
        scene.cycles.adaptive_threshold=.022
        if options.device!='CPU':
            prefs=bpy.context.preferences.addons['cycles'].preferences
            prefs.compute_device_type=options.device
            prefs.refresh_devices()
            for device in prefs.devices:
                device.use=device.type==options.device
            if not any(d.use for d in prefs.devices):
                raise RuntimeError('Requested rendering device is unavailable')
            scene.cycles.device='GPU'
        else:
            scene.cycles.device='CPU'
        for n,output in targets:
            lens_at(scene.camera,view,n/(count-1))
            scene.render.filepath=str(output)
            bpy.ops.render.render(write_still=True)
            print(view,n+1,'of',count,'elapsed',round(time.monotonic()-start,1),'s',flush=True)


def encode(root,frames,width):
    target=root/'Studio'/'W17-motion.mp4'
    count=sum(s for _,s in TAKES)
    if not all(complete(frames/f'{i:04d}.png',width) for i in range(count)):
        raise ValueError('Incomplete or mismatched Cycles frames')
    temp=target.with_suffix('.partial.mp4')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-y','-framerate',str(FPS),'-start_number','0',
                    '-i',str(frames/'%04d.png'),'-frames:v',str(count),
                    '-map','0:v:0','-an','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
                    '-c:v','libx264','-crf','15','-preset','slow','-threads','6','-g','48',
                    '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',
                    '-movflags','+faststart',str(temp)],check=True)
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-select_streams','v:0',
        '-show_entries','stream=width,height,codec_name,nb_read_frames,duration,pix_fmt,r_frame_rate',
        '-of','json',str(temp)]))['streams'][0]
    if (info['codec_name']!='h264' or info['pix_fmt']!='yuv420p' or int(info['nb_read_frames'])!=count
        or info['r_frame_rate']!=f'{FPS}/1' or float(info['duration'])!=count/FPS
        or info['width']!=width or info['height']!=round(width*.625)):
        raise ValueError(info)
    temp.replace(target)
    print('Saved',target,flush=True)
    return target


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('frames',type=Path,help='Dedicated folder for this resolution and lighting setup')
    parser.add_argument('--device',choices=('CPU','CUDA','OPTIX','HIP','METAL'),default='CPU')
    parser.add_argument('--width',type=int,default=1920)
    parser.add_argument('--threads',type=int,default=6)
    parser.add_argument('--samples',type=int,default=56)
    parser.add_argument('--test',action='store_true',help='Only check the beginning, middle and end of each take')
    parser.add_argument('--bundle',type=Path,help='Duplicate the movie into the native AtelierStills folder')
    args=parser.parse_args()
    if args.width<16 or args.width%16 or min(args.samples,args.threads)<1:
        parser.error('Use a positive width divisible by 16 and positive samples and threads')
    if args.bundle and (args.width!=1920 or args.test):
        parser.error('Only a full 1920 × 1200 film can be bundled')
    args.frames.mkdir(exist_ok=True,parents=True)
    render(args.project.resolve(),args.frames.resolve(),args)
    if not args.test:
        movie=encode(args.project.resolve(),args.frames.resolve(),args.width)
        if args.bundle:
            copyfile(movie,args.bundle/movie.name)
