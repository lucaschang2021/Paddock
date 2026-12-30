"""Shoot test-day bodywork through the same two-wheel lens used in Elevation."""
from pathlib import Path
import hashlib
import os
import json
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
CARS=('RB22','VF-26')


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def source(root,work,code):
    assert code in CARS
    note=root/'Checks/Sakhir.json'
    base=work/'checks'/(code+'-Elevation.json')
    ref=read(base)
    kit=read(note)
    assert ref['sources']['current']==kit['sources'][code]['mesh']==sha(root/(code+'-Surface.blend'))
    assert kit['sha256']==sha(root/kit['file'])
    assert kit['sources'][code]['update']==sha(root/'Checks'/(code+'-Sakhir.json'))
    assert kit['packets'][code]['source']==sha(root/(code+'-Sakhir.step'))
    assert ref['sources']['tool']==sha(HERE/'forebody_elevation_camera.py')
    assert ref['sources']['quality']=='print' and ref['rig']['samples']==128
    return dict(code=code,book=kit['sha256'],note=sha(note),elevation=sha(base),lens=ref['sources']['photo'],
                rig=ref['rig'],tool=sha(Path(__file__)))


def checked(root,work,code):
    path=work/'checks'/(code+'-SakhirSide.json')
    snap=read(path)
    assert snap['sources']==source(root,work,code)
    assert snap['file']==code+'-SakhirSide.webp'
    assert sha(work/'audit'/snap['file'])==snap['sha256']
    return snap


def issue(root,work,job):
    from PIL import Image
    from forebody_joint_plate import publish,write_json
    src=job['sources']
    code=src['code']
    assert src==source(root,work,code)
    path=work/'profile'/'Sakhir-side.png'
    assert path.resolve()==path and sha(path)==job['exposure']
    output=work/'audit'/(code+'-SakhirSide.webp')
    note=work/'checks'/(code+'-SakhirSide.json')
    prior=read(note) if note.exists() else {}
    with Image.open(path) as pic:
        assert pic.size==tuple(t*3 for t in src['lens']['frame'])
        rgb=pic.convert('RGB')
        assert all(high-low>140 for low,high in rgb.getextrema())
        size=list(pic.size)
    h=publish(output,rgb,prior.get('sha256'))
    write_json(note,dict(job,file=output.name,dimensions=size,sha256=h))
    checked(root,work,code)
    assert sha(path)==job['exposure']
    path.unlink()
    print('Test side',code,size,h,flush=True)


def expose():
    import bpy
    from forebody_sakhir_pass import args,root,work,kit,NOTE,BOOK,recipe
    from forebody_surface import show
    from forebody_elevation_camera import registered,aim
    device,*codes=args[2:]
    assert __debug__ and device in ('OPTIX','CPU')
    book=read(NOTE)
    assert book['authors']==kit.authors() and book['sources']==recipe() and book['sha256']==sha(BOOK)
    # Use the actual moving scene. The static exhibit is stored at frame
    # one, without the pan and with a separate compositing graph.
    for code in (codes or CARS):
        src=source(root,work,code)
        note=work/'checks'/(code+'-SakhirSide.json')
        if note.is_file() and read(note)['sources']==src:
            checked(root,work,code)
            continue
        photo,job=registered(code)
        assert photo==src['lens']
        deck=read(root/'Checks'/(code+'-Surface.json'))
        assert deck['sha256']==book['sources'][code]['mesh']
        bpy.ops.wm.open_mainfile(filepath=str(root/deck['file']),load_ui=False,use_scripts=False)
        sc=bpy.data.scenes[deck['scenes']['1']['name']]
        show(sc)
        kit.install(sc,root,code,book['packets'][code]['source'])
        assert sc.frame_current==2 and not any(lib.is_missing for lib in bpy.data.libraries)
        rig=aim(sc,job,True,device)
        rig=json.loads(json.dumps(rig,allow_nan=False))
        assert rig==src['rig'],{k:(rig[k],src['rig'][k]) for k in rig if rig[k]!=src['rig'][k]}
        path=work/'profile'/'Sakhir-side.png'
        assert path.resolve()==path and not path.exists()
        print('Expose',sc.name,rig['width'],rig['samples'],flush=True)
        sc.render.filepath=str(path)
        bpy.ops.render.render(write_still=True,scene=sc.name)
        out=dict(sources=src,scene=sc.name,exposure=sha(path))
        subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(Path(__file__)),str(root),str(work)],
                       input=json.dumps(out,allow_nan=False).encode('utf8'),check=True,cwd=HERE.parents[1])
        assert checked(root,work,code)['exposure']==out['exposure']


if __name__=='__main__':
    if '--' in sys.argv:
        expose()
    else:
        issue(*map(Path,sys.argv[1:]),json.load(sys.stdin.buffer))
