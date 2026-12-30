"""Publish a new mobile exposure immediately after a reviewed Cycles render.

One current PNG or one sequence is allowed in staging. No .blend is copied.
The originals in the Track library and versioned app baselines are untouched.
"""
from argparse import ArgumentParser
from pathlib import Path
import os,json
os.environ.setdefault("ATELIER_SERIES","track")
from track_mobile import (digest,stamp,publish,film,print_jpeg,GRID,MOBILE_VIEWS,
                          TRACK,ASSETS,COUNT,FPS,metadata)
from PIL import Image,ImageStat

from forebody_installation import installed, surface_deck
from subprocess import PIPE, run

def assembly(root,code):
    """Verify actual recipe files even on hosts separating Pillow and bpy.

    The signed paint-band modules import the Blender mesh reader. Keep their
    input hashes identical on both paths and transfer only the fields
    required for print validation. No raster or model is sent over stdout.
    """
    host=os.environ.get('ATELIER_CAD_PY')
    if not host:
        deck=surface_deck(root,code)
        return installed(root,code,deck),deck
    worker=Path(host)
    assert worker.is_file() and worker.is_absolute() and __debug__
    proc=run([str(worker),'-B','-X','utf8','-c',_CHECK,str(root),code],
             cwd=Path(__file__).resolve().parent,check=True,stdout=PIPE)
    out,=[line[9:] for line in proc.stdout.splitlines() if line.startswith(b'ATELIER: ')]
    row=json.loads(out)
    assert row['code']==code and row['file']==code+'-Surface.blend'
    assert len(row['installed'])==64 and row['sha256']==digest(root/row['file'])
    return row,row


_CHECK="""
import json,sys
from pathlib import Path
from forebody_installation import installed,surface_deck
base=Path(sys.argv[1])
key=sys.argv[2]
assert __debug__ and base.name=='Forebody' and base.is_absolute()
scene=surface_deck(base,key)
item=installed(base,key,scene)
print('ATELIER: '+json.dumps(dict(code=scene['code'],file=scene['file'],
    sha256=scene['sha256'],installed=item['installed'])),flush=True)
"""


def model(root,code):
    shape=stamp(root/'Surfaces.json')[code]
    assert shape['sha256']==digest(root/(code+'.glb')) and shape['variants']==5
    return shape['sha256']


def dirs(root,location):
    study=location/'checks'
    target=ASSETS/'Stills'
    for path in (study,root/'Checks',location/'profile',location/'audit',location/'frames',target):
        assert path.is_dir() and not path.is_symlink()
    return study,target


def encode(root,location,code,view):
    study,target=dirs(root,location)
    key=code+'-'+view
    movie=view=='light'
    name=key+('.mp4' if movie else '.jpg')
    host=target/name
    assert host.is_file() and not host.is_symlink() and view in (*MOBILE_VIEWS,'light')
    before=digest(host)
    glb=model(root,code)
    if movie:
        src=location/'frames'/'travelling.mp4'
        data=stamp(location/'frames'/'photometry.json')
        assert data['code']==code and data['glb']==glb and data['count']==COUNT
        assert data['fps']==FPS and data['samples']>=32 and data['base']>=140
        assert metadata(src)==[data['width'],int(data['width']*.625)]
        dates=[v[0]for v in data['positions']]
        assert len(dates)==COUNT and all(a<b for a,b in zip(dates,dates[1:]))
        assert (dates[0],dates[-1])==(-3.5,3.5)
    else:
        src=location/'profile'/(key+'.png')
        data=stamp(src.with_suffix('.json'))
        assert data['scene']==view and data['glb']==glb
        assert data['samples']>=96 and data['resolution'][0]>=2400
    kit,deck=assembly(root,code)
    assert data['display']==kit['installed']
    assert data['method']==digest(Path(__file__).with_name('forebody_outfit.py'))
    if view=='angle':
        assert data['assembly']==deck['sha256']==digest(root/deck['file'])
    assert src.is_file() and not src.is_symlink()
    if not movie:
        assert data['png']==digest(src)
        with Image.open(src)as im:
            assert list(im.size)==data['resolution'] and im.format=='PNG'
            assert min(ImageStat.Stat(im.convert('RGB')).stddev)>12.
    dest=study/(code+'-portable.json')
    files=stamp(dest)if dest.exists()else {}
    entry=files.get(name)
    if (entry and entry.get('tool')==digest(Path(__file__)) and entry['source']==digest(src) and entry['mobile']==before
            and entry.get('display')==data['display'] and entry['exposure']==data):
        print('Already checked',name,flush=True)
        return
    item=film(src,host) if movie else print_jpeg(src,host,1920)
    item.update(source=digest(src),mobile=digest(host),glb=glb,view=view,prior=before,
                tool=digest(Path(__file__)),display=data['display'],exposure=data)
    files[name]=item
    publish(dest,json.dumps(files,ensure_ascii=False,indent=1,allow_nan=False).encode())
    assert host.is_file() and digest(host)==item['mobile']
    print('Verified',name,item['dB'],'dB',host.stat().st_size,'bytes',flush=True)


def verify(root,location,movies=True):
    study,target=dirs(root,location)
    result={}
    for car in GRID:
        code=car.code.replace(' ','-')
        glb=model(root,code)
        kit,deck=assembly(root,code)
        data=stamp(study/(code+'-portable.json'))
        for view in list(MOBILE_VIEWS)+(['light']if movies else []):
            name=code+'-'+view+('.mp4' if view=='light' else '.jpg')
            d=data[name]
            source=d['exposure']
            assert d['glb']==source['glb']==glb and d['view']==view
            assert d['display']==source['display']==kit['installed']
            assert source['method']==digest(Path(__file__).with_name('forebody_outfit.py'))
            assert d['tool']==digest(Path(__file__))
            if view=='angle':
                assert source['assembly']==deck['sha256']==digest(root/deck['file'])
            path=target/name
            assert not path.is_symlink() and digest(path)==d['mobile']
            assert d['dB']>=32.
            if view=='light':
                assert metadata(path)==d['size'] and d['frames']==COUNT and d['fps']==FPS
            else:
                with Image.open(path)as img:
                    assert list(img.size)==d['size'] and img.format=='JPEG' and img.width==1920
                    img.verify()
            result[name]={k:v for k,v in d.items() if k!='exposure'}
    assert len(set(e['mobile']for e in result.values()))==len(result)==11*(10+int(movies))
    if movies:
        assert {p.name for p in target.iterdir() if p.suffix in ('.jpg','.mp4')}==set(result)
    payload=dict(width=1920,tool=digest(Path(__file__)),assets=result)
    destination=root/'Checks'/('Mobile.json' if movies else 'Stills.json')
    publish(destination,(json.dumps(payload,indent=1,allow_nan=False)+'\n').encode())
    print('Verified',len(result),'installed exposures. Minimum PSNR',
          min(x['dB'] for x in result.values()),flush=True)


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('location',type=Path)
    p.add_argument('job',choices=('verify','stills','encode'))
    p.add_argument('car',nargs='?',choices=[c.code.replace(' ','-')for c in GRID])
    p.add_argument('view',nargs='?',choices=list(MOBILE_VIEWS)+['light'])
    opt=p.parse_args()
    assert TRACK and __debug__
    if opt.job in ('verify','stills'):verify(opt.root.resolve(),opt.location.resolve(),opt.job=='verify')
    else:encode(opt.root.resolve(),opt.location.resolve(),opt.car,opt.view)
