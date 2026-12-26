"""Validate the animated light rig and its H.264 transfer in a clean Blender process."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

import bpy
from mathutils import Vector
import numpy as np

from comparison import KEYS
from film_check import decode
from lights import blender, inspection_panels
from scene_check import check_paint, check_rig
from sweep_spec import cases, FPS, COUNT, station

SAMPLE=(320,200)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_scene(path):
    bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
    scene=bpy.context.scene
    assert scene.world and scene.render.engine=='CYCLES'
    assert scene.get('Atelier • microfinish')==1
    assert scene.camera and scene.camera.type=='CAMERA'
    return scene


def lens(scene):
    cam=scene.camera
    return dict(name=cam.name,position=list(cam.location),direction=list(cam.rotation_euler),
                focalLength=cam.data.lens,sensor=cam.data.sensor_width,
                focus=cam.data.dof.focus_distance if cam.data.dof.use_dof else None)


def texture_hashes():
    images=[img for img in bpy.data.images if img.source=='FILE' and img.users]
    assert len(images)>=3 and all(img.packed_file and img.filepath.startswith('//') for img in images)
    return {img.name:sha256(img.packed_file.data).hexdigest() for img in images}


def inspect_lamps(scene):
    names={o.name for o in scene.objects if o.type=='LIGHT' and o.name.startswith('Inspection ')}
    specs=list(inspection_panels())
    assert names=={lamp.name for lamp in specs}
    rig=[]
    for source in specs:
        origin=Vector(blender(source.source))
        ob=scene.objects[source.name]
        lamp=ob.data
        assert ob.animation_data and ob.animation_data.action and not ob.hide_render
        assert lamp.type=='AREA' and lamp.shape=='RECTANGLE'
        assert abs(lamp.energy-source.power[0])<.001
        assert abs(lamp.size-source.size[0])+abs(lamp.size_y-source.size[1])<1e-5
        assert all(abs(a-b)<1e-5 for a,b in zip(lamp.color,source.colour))
        normal=(origin-Vector(blender(source.aim))).normalized()
        assert (normal-ob.matrix_world.to_3x3().col[2]).length<1e-5
        assert (Vector(blender(source.axis))-ob.matrix_world.to_3x3().col[0]).length<1e-5
        rig.append((ob,origin))
    start=scene.camera.matrix_world.copy()
    largest=.0
    for i in range(COUNT):
        scene.frame_set(i+1)
        assert scene.camera.matrix_world==start
        for ob,origin in rig:
            desired=origin+Vector((station(i),0.,0.))
            largest=max(largest,(ob.matrix_world.translation-desired).length)
    if largest>1e-5:
        raise ValueError('Animated emitter deviates from specified station')
    return largest


def fixed_lights(scene):
    # Retain the real energy, tint, beam dimensions and transform of each
    # studio light in the delivered scene when adding the moving arch.
    lights={}
    for ob in scene.objects:
        if ob.type!='LIGHT' or ob.name.startswith('Inspection '):continue
        light=ob.data
        assert light.type=='AREA' and not ob.hide_render
        lights[ob.name]=[light.energy,light.size,light.size_y,*light.color,
                         *(x for row in ob.matrix_world for x in row)]
    assert len(lights)>=6
    return lights


def check_scene(path,source,track=False):
    template=read_scene(source)
    baseline=lens(template)
    original=texture_hashes()
    if track:
        lights=fixed_lights(template)
        assert template.get('Atelier series')=='track'
        assert template['Atelier circuit'] and template['Atelier view']=='hero'
        base=template['Source model SHA-256']
        model=template['Atelier model']
        assert model.replace(' ','-')==path.stem
    scene=read_scene(path)
    assert lens(scene)==baseline
    assert texture_hashes()==original
    if track:
        assert scene.get('Atelier series')=='track' and scene.get('Track finishing')==1
        assert scene['Atelier model']==model and scene['Source model SHA-256']==base
        assert scene['Atelier circuit'] and scene['Atelier view']=='hero'
        static=fixed_lights(scene)
        assert static.keys()==lights.keys()
        assert all(np.allclose(lights[k],static[k],rtol=1.e-6,atol=1.e-6) for k in lights)
    else:
        assert check_rig(scene)=='studio'
    assert not scene.render.use_motion_blur and not scene.render.use_compositing
    assert not scene.cycles.use_animated_seed and scene.cycles.use_denoising
    assert scene.frame_start==1 and scene.frame_end==COUNT
    assert scene.render.fps/scene.render.fps_base==FPS
    assert scene.render.filepath.replace('\\','/')=='//Frames/'+path.stem+'-'
    assert scene.view_settings.view_transform=='AgX' and abs(scene.view_settings.exposure+1.7)<1e-5
    name=source.stem.rsplit('-',1)[0]
    car=scene.collection.children[name+' • Vehicle']
    assert len(car.children)==12
    triangles=sum(len(ob.data.polygons) for ob in car.all_objects if ob.type=='MESH')
    assert triangles>200000
    if path.stem in KEYS:
        check_paint(source,[img for img in bpy.data.images if img.name in original])
    error=inspect_lamps(scene)
    return dict(name=path.stem,vehicle=name,source=digest(source),project=digest(path),triangles=triangles,
                camera=baseline,packed=original,maxPositionErrorMetres=error,samples=scene.cycles.samples,
                size=[scene.render.resolution_x,scene.render.resolution_y])


def check_movie(path,row,frames,reproduce=None):
    info=json.loads(subprocess.check_output([
        'ffprobe','-v','error','-select_streams','v:0','-show_frames','-show_streams',
        '-show_entries','stream=codec_name,width,height,pix_fmt,r_frame_rate,duration,color_space:frame=best_effort_timestamp_time,key_frame',
        '-of','json',str(path)]))
    expected=['h264',*row['size'],'yuv420p',f'{FPS}/1','bt709']
    stream=info['streams'][0]
    if [stream[k] for k in ('codec_name','width','height','pix_fmt','r_frame_rate','color_space')]!=expected:
        raise ValueError(stream)
    times=[float(x['best_effort_timestamp_time']) for x in info['frames']]
    assert len(times)==COUNT and max(abs(i/FPS-t) for i,t in enumerate(times))<1.e-5
    assert abs(float(stream['duration'])-COUNT/FPS)<1.e-5
    keys=[i for i,entry in enumerate(info['frames']) if entry['key_frame']]
    assert keys[0]==0 and max(np.diff(keys+[COUNT]))<=10
    data=decode(path,COUNT,FPS,*SAMPLE,rgb_first=True)
    y=data.astype('f')@np.array([.2126,.7152,.0722],dtype='f')
    change=np.abs(np.diff(y,axis=0)).mean((1,2))
    levels=y.mean((1,2))
    high=float(np.abs(np.diff(levels,n=2)).max())
    touched=int((np.ptp(y,axis=0)>20.).sum())
    if touched<350 or high>4. or change.min()<=0. or change.max()>14.:
        raise ValueError(f'Check footage at {path}: {touched}, {high}, {change.min()}, {change.max()}')
    row.update(video=digest(path),movingPixels=touched,maxLevelCurvature=high,
               minFrameChange=float(change.min()),maxFrameChange=float(change.max()))
    if not frames:
        return
    folder=frames/row['name']
    stamp=json.loads((folder/'parameters.json').read_text(encoding='utf-8'))
    if reproduce:
        from sweep_spec import original_capture
        signature=original_capture(reproduce,row['name'],(folder/'parameters.json').read_text(encoding='utf8'))
    else:
        signature=json.loads((folder/'encoded.json').read_text(encoding='utf-8'))
    assert signature=={key:row[key] for key in ('source','video')}|{'scene':row['project']}
    assert stamp['sha256']==row['source'] and stamp['samples']==row['samples']
    assert stamp['metres']==[station(i) for i in range(COUNT)]
    row.update(fixedSamples=stamp['fixedSamples'],renderer=stamp['renderer'],device=stamp['device'])
    if stamp['fixedSamples']:
        record=json.loads((folder/'constant.json').read_text(encoding='utf-8'))
        assert record['image']==digest(folder/'constant.exr')
        assert record['capture']==sha256((folder/'parameters.json').read_text(encoding='utf-8').encode()).hexdigest()
        row['fixedExposure']=record['image']
    raw=decode(folder/'%04d.png',COUNT,FPS,*SAMPLE,rgb_first=True)
    if np.any((raw[1:]==raw[:-1]).all((1,2,3))):
        raise ValueError('Duplicate source frame')
    mse=np.array([np.square(a.astype('f')-b).mean() for a,b in zip(raw,data)])
    psnr=10.*np.log10(255**2/np.maximum(1e-9,mse))
    if psnr.min()<32.:
        raise ValueError(f'Check frame {int(psnr.argmin())} at {psnr.min():.2f} dB')
    row.update(minRGBPSNR=float(psnr.min()),medianRGBPSNR=float(np.median(psnr)))


EVIDENCE_FIELDS=('fixedSamples','renderer','device','fixedExposure','minRGBPSNR','medianRGBPSNR')
PROVENANCE=('name','source','project','video','size','samples')


def receipt(row,folder,fresh,*,reproduce=False):
    """Keep the measurement, bound to the three immutable inputs, after retiring the raw frames."""
    path=folder/(row['name']+'.json')
    if fresh:
        folder.mkdir(exist_ok=True,parents=True)
        data={k:row[k] for k in PROVENANCE+EVIDENCE_FIELDS if k in row}
        method='rgb24-replay-v1' if reproduce else 'rgb24-native-v1'
        data.update(frameCount=COUNT,fps=FPS,comparison=method,sampleSize=list(SAMPLE))
        pending=path.with_suffix('.partial')
        pending.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        pending.replace(path)
    elif not path.exists():
        row['rawComparison']='unavailable'
        return
    data=json.loads(path.read_text(encoding='utf8'))
    if (data['comparison'] not in ('rgb24-native-v1','rgb24-replay-v1') or data['frameCount']!=COUNT or data['fps']!=FPS
            or data['sampleSize']!=list(SAMPLE) or not 32.<=data['minRGBPSNR']<=data['medianRGBPSNR']
            or any(data[k]!=(list(row[k]) if k=='size' else row[k]) for k in PROVENANCE)):
        raise ValueError(f'Unrelated or invalid raw-frame comparison: {path}')
    row.update({k:data[k] for k in EVIDENCE_FIELDS if k in data})
    row['rawComparison']='current' if fresh else 'recorded'
    row['frameOrigin']='reconstructed' if data['comparison']=='rgb24-replay-v1' else 'original'


def validate(opts):
    output=(opts.destination or opts.root).resolve()
    rows=[]
    for key,source in cases(opts.root.resolve(),opts.track):
        if opts.take and key not in opts.take:
            continue
        target=output/'Sweeps'/key
        row=check_scene(target.with_suffix('.blend'),source,opts.track)
        if not opts.setup:
            check_movie(target.with_suffix('.mp4'),row,opts.frames,opts.reproduce)
            if opts.receipts:
                receipt(row,opts.receipts,bool(opts.frames),reproduce=bool(opts.reproduce))
        print(key,row['size'],row['triangles'],'triangles,',COUNT,'light positions',
              (f"{row['minRGBPSNR']:.2f} dB" if 'minRGBPSNR' in row else 'decoded video only'),flush=True)
        rows.append(row)
    assert rows
    if not opts.take:
        expected=11 if opts.track else 17
        assert len(rows)==expected
        if not opts.track:
            assert len({json.dumps(r['camera']) for r in rows if r['name'] in KEYS})==1
            assert len({json.dumps(r['camera']) for r in rows})==12
        else:
            assert len({r['vehicle'] for r in rows})==11
        assert len({r['project'] for r in rows})==expected
        if not opts.setup:
            assert len({r['video'] for r in rows})==expected
            assert len({tuple(r['size']) for r in rows})==1
    if not opts.setup and not opts.take:
        report=dict(fps=FPS,frameCount=COUNT,totalFrames=len(rows)*COUNT,sampleSize=SAMPLE,
                    comparison='Native RGB24 conversion before equal-area reduction for both inputs',
                    startMetres=station(0),endMetres=station(COUNT-1),stepMetres=station(71),movies=rows)
        (output/'Checks').mkdir(exist_ok=True)
        (output/'Checks/Sweeps.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n',
                                                encoding='utf-8')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--destination',type=Path)
    parser.add_argument('--frames',type=Path)
    parser.add_argument('--reproduce',type=Path,help='Compare reconstructed frames to the exact original capture manifest')
    parser.add_argument('--receipts',type=Path,help='Record or recheck raw-frame metrics against matched file hashes')
    parser.add_argument('--take',nargs='+')
    parser.add_argument('--track',action='store_true',help='11 circuit liveries, full car under the inspection arch')
    parser.add_argument('--setup',action='store_true')
    opts=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    if opts.reproduce and (not opts.frames or opts.setup or not opts.take or len(opts.take)!=1):
        parser.error('Compare one preserved --take with its reconstructed --frames')
    validate(opts)
