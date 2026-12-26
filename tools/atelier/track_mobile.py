"""Build small iOS editions from the checked full-resolution exposures.

Run with ATELIER_SERIES=track. Only files named by the manifest are read.
Writes one JPEG or one clip at a time. Raw lighting frames are not required.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import math
import subprocess

from PIL import Image, ImageChops, ImageStat
import numpy as np

from edition import TRACK, ASSETS
from film_check import decode
from grid import GRID
from pack_track import MOBILE_VIEWS
from sweep_spec import COUNT, FPS


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def publish(path, content):
    """Never overwrite another hard link and never leave a working copy."""
    tmp=path.with_suffix('.pending'+path.suffix)
    if tmp.exists() or tmp.is_symlink() or path.is_symlink():
        raise ValueError('Review unexpected file '+str(tmp))
    try:
        tmp.write_bytes(content)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def stamp(path):
    return json.loads(path.read_text(encoding='utf8'))


def print_jpeg(src, dst, width):
    with Image.open(src) as im:
        image=im.convert('RGB')
    if image.width>width:
        image=image.resize((width,round(image.height*width/image.width)),Image.Resampling.LANCZOS)
    data=BytesIO()
    # Preserve the chromatic edges of the sponsor lettering and tyre rings.
    image.save(data,'JPEG',subsampling=0,quality=94,optimize=True,progressive=True)
    content=data.getvalue()
    with Image.open(BytesIO(content)) as restored:
        assert restored.size==image.size and restored.mode=='RGB'
        rms=ImageStat.Stat(ImageChops.difference(image,restored)).rms
        error=sum(v*v for v in rms)/3.
        score=10*math.log10(255**2/max(error,1.e-12))
        if score<32.:raise ValueError(f'JPEG error {src.name} {score:.2f} dB')
    publish(dst,content)
    return dict(size=list(image.size),dB=round(score,3))


def metadata(path):
    raw=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
        '-show_entries','stream=width,height,nb_frames,avg_frame_rate,pix_fmt,codec_name,duration',
        '-of','json',str(path)])
    row=json.loads(raw)['streams'][0]
    assert int(row['nb_frames'])==COUNT and row['avg_frame_rate']==f'{FPS}/1',row
    assert row['pix_fmt']=='yuv420p' and row['codec_name']=='h264',row
    assert abs(float(row['duration'])-COUNT/FPS)<.001,row
    return [row['width'],row['height']]


def film(src, dst):
    dims=metadata(src)
    if abs(dims[0]/dims[1]-1.6)>.003:raise ValueError(dims)
    tmp=dst.with_suffix('.pending.mp4')
    if tmp.exists() or tmp.is_symlink() or dst.is_symlink():
        raise ValueError('Review unexpected file '+str(tmp))
    try:
        subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-n','-threads','3',
            '-i',str(src),'-map','0:v:0','-an','-vf','scale=1024:640:flags=lanczos,format=yuv420p',
            '-c:v','libx264','-crf','16','-preset','slow','-threads','4','-g','10',
            '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',
            '-movflags','+faststart',str(tmp)],check=True)
        size=metadata(tmp)
        assert size==[1024,640]
        original=decode(src,COUNT,FPS,384,240,rgb_first=True)
        phone=decode(tmp,COUNT,FPS,384,240,rgb_first=True)
        errors=[np.square(a.astype('f')-b).mean() for a,b in zip(original,phone)]
        minimum=10*math.log10(255**2/max(1.e-12,max(errors)))
        if minimum<32.:raise ValueError(f'Clip error {src.name} {minimum:.2f} dB')
        tmp.replace(dst)
        return dict(size=size,frames=COUNT,fps=FPS,dB=round(minimum,3))
    finally:
        tmp.unlink(missing_ok=True)


def build(root, width, movies):
    folder=ASSETS/'Stills'
    folder.mkdir(parents=True,exist_ok=True)
    report=root/'Checks/Mobile.json'
    old=stamp(report) if report.is_file() else {}
    assets={}
    video={e['name']:e['video'] for e in stamp(root/'Checks/Sweeps.json')['movies']} if movies else {}
    def export(src,dst,expected,is_movie=False):
        if digest(src)!=expected:raise ValueError('Stale render '+src.name)
        item=old.get('assets',{}).get(dst.name,{})
        if (not dst.is_file() or item.get('source')!=expected or item.get('mobile')!=digest(dst)
                or old.get('width')!=width or old.get('tool')!=digest(Path(__file__))):
            item=film(src,dst) if is_movie else print_jpeg(src,dst,width)
            item.update(mobile=digest(dst),source=expected)
        assets[dst.name]=item
    for car in GRID:
        code=car.code.replace(' ','-')
        model=digest(root/'GLB'/(code+'.glb'))
        for view in MOBILE_VIEWS:
            key=code+'-'+view
            photo=stamp(root/'Studio'/(key+'.json'))
            if photo['glb']!=model or photo['scene']!=view:raise ValueError(key)
            export(root/'Studio'/(key+'.png'),folder/(key+'.jpg'),photo['png'])
        if movies:
            export(root/'Sweeps'/(code+'.mp4'),folder/(code+'-light.mp4'),video[code],True)
        print(code,len(assets),flush=True)
    if len({row['mobile'] for row in assets.values()})!=len(assets):raise ValueError('Duplicate prints')
    data=dict(width=width,tool=digest(Path(__file__)),assets=assets)
    publish(report,(json.dumps(data,indent=2)+'\n').encode())
    print('Minimum PSNR',min(row['dB'] for row in assets.values()),'dB',flush=True)


if __name__=='__main__':
    ap=ArgumentParser()
    ap.add_argument('track',type=Path)
    ap.add_argument('--width',type=int,default=1920)
    ap.add_argument('--movies',action='store_true')
    opts=ap.parse_args()
    if not TRACK or not __debug__:raise ValueError('Use ATELIER_SERIES=track with assertions enabled')
    if opts.width<640 or opts.width%16:raise ValueError('Use a multiple of 16 at least 640')
    build(opts.track,opts.width,opts.movies)
