"""Study the intake foot and Halo layup in two independent lighting directions."""
from pathlib import Path
import json
import os
import subprocess
import sys
import bpy
import numpy as np

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import forebody_lip_camera as studio
from forebody_lip_camera import ed,digest,root,work,read,surface_deck,IMAGES,CHECK,REF
BOARD=HERE/'forebody_collar_chart.py'


def expose(side,source,shots,device,jobs,which):
    code=source['code']
    high=source['quality']=='print'
    width=1536 if high else 792
    for key in which:
        sc,extras=studio.configure(code,key,jobs[key],width,high)
        settings=studio.record(sc,device)
        if key not in shots:
            shots[key]=dict(rig=settings,setup=extras,frames=[])
        view=shots[key]
        assert settings==view['rig'] and extras==view['setup'], (code,key,settings,view['rig'])
        assert settings['width']==width and settings['height']*3==width*2
        frame=studio.PROOF/f'Collar-{key}-{side}.png'
        note=frame.with_suffix('.json')
        assert all(p.resolve()==p and not p.is_symlink() for p in (frame,note))
        sig=dict(code=code,source=source,rig=settings,side=side,key=key,content=extras)
        if frame.is_file():
            assert note.is_file() and read(note)['sha256']==digest(frame)
        if not frame.exists() or read(note)['signature']!=sig:
            print('Inspect',code,key,side,width,settings['samples'],flush=True)
            sc.render.filepath=str(frame)
            previous_eye=sc.camera
            bpy.ops.render.render(write_still=True,scene=sc.name)
            assert sc.camera==previous_eye and not sc.timeline_markers
            assert frame.stat().st_size>3000, (code,key,'blank')
            with note.open('w',encoding='utf8') as fp:
                json.dump(dict(signature=sig,sha256=digest(frame)),fp,allow_nan=False)
        view['frames'].append(dict(file=frame.name,sha256=digest(frame),receipt=digest(note)))


def evaluate(code,quality,device):
    import forebody_collar_pass as fit
    boxes={
        'FW48':[(1016,8,2027,682),(1623,350,2112,676)],
        'MAC-26':[(1027,96,2008,750),(717,90,1311,486)],
        'AMR26':[(1175,64,2168,726),(1260,932,1848,1324)]}[code]
    path,receipt=ed.path(code),ed.receipt(code)
    doc=surface_deck(root,code)
    layer=doc['collar']
    parent=layer['parent']
    original=fit.prior(path)
    assert digest(original)==parent
    label=code+'-Collar'+('Study' if quality=='print' else 'Trial')
    check=CHECK/(label+'.json')
    profiles=read(CHECK/(code+'-RoofStudy.json'))['shots']
    sources=dict(code=code,quality=quality,parent=parent,current=doc['sha256'],recipe=layer['recipe'],
                 tool=digest(Path(__file__)),chart=digest(BOARD),register=digest(ed.register(code)),
                 lens=digest(HERE/'forebody_tip_lens.py'),studio=digest(Path(studio.__file__)),photos={})
    jobs={}
    for key,box in zip(IMAGES,boxes,strict=True):
        photo=profiles[key]['setup']
        name=photo['file']
        assert digest(REF/name)==photo['sha256']
        sources['photos'][name]=photo['sha256']
        assert (box[2]-box[0])*2==(box[3]-box[1])*3
        jobs[key]=('entry',np.array(photo['lens'],float),box,name,(0,0))
    if check.is_file():
        prior = read(check)
        if prior['sources'] == sources:
            assert digest(work/'audit'/prior['file']) == prior['sha256']
            print('Current', label, flush=True)
            return
    shots = {}
    link = root/('.'+code+'-Collar.link.blend')
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        # The link shares the snapshot bytes and gives the relative
        # libraries the same parent folder for this one comparison.
        os.link(original, link)
        for side in (0, 1):
            fit.open_scene(path if side else link)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                status=fit.inspect(code,doc)
                assert status==layer['groups']
            else:
                assert fit.prior(receipt).is_file() and digest(fit.prior(receipt)) == layer['record']
                assert read(fit.prior(receipt))['sha256'] == parent
            expose(side,sources,shots,device,jobs,IMAGES)
    finally:
        if link.is_file() and not link.is_symlink() and link.samefile(original):
            link.unlink()
    assert digest(path) == doc['sha256'] and digest(original) == parent
    payload = dict(sources=sources, shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(BOARD), str(root), str(work)],
                   input=json.dumps(payload, allow_nan=False).encode('utf8'),
                   check=True, cwd=HERE.parents[1])
    assert read(check)['sources'] == sources


if __name__ == '__main__':
    mode, engine, *codes = ed.args[2:]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU', 'OPTIX')
    assert codes and (mode == 'print' or len(codes) == 1)
    for name in codes:
        evaluate(name, mode, engine)
