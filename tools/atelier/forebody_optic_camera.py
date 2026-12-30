"""Driver-band review using the wheel lenses with the front photos untouched."""
import json
import os
from pathlib import Path
import subprocess
import sys
import bpy

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import forebody_optic_pass as change
from forebody_optic_pass import ed,fit,surface_deck
from forebody_fairing_camera import lens,record

ROOT=ed.root
WORK=ed.work
PROFILE=WORK/'profile'
REF=WORK.parent/'shared'/'reference'
RINGS=WORK/'checks'/'OpticRings.json'
BOARD=HERE/'forebody_optic_chart.py'


def crop(plan):
    x,y,r,b=plan['reference']
    half=round(.854*(r-x))
    half+=half%2
    a,c=round((x+r)/2),round((y+b)/2)
    return [a-half,c-half//2,a+half,c+half//2]


def exposure(code,source,plate,device,quality,packet,side):
    # Use the gallery MCL40 and daylight AMR26. Both use the yellow
    # identification band of the respective reference driver.
    slot=2 if code in ('MCL40','AMR26') else 1
    width,spp=((1248,96) if quality=='print' else (704,10))
    if code=='MCL40':
        from forebody_optic_stand import exposure as gallery
        scene=gallery(ROOT,WORK,code,packet,plate,device,width,spp,side)
    else:
        scene=bpy.data.scenes[ed.title(code,slot)]
    ed.show(scene)
    box=crop(packet)
    assert ed.digest(REF/packet['file'])==packet['photo']
    view=('receiver',packet['lens'],box,packet['file'],(0,0))
    optic=lens.camera(scene,view,width)
    optic.data.clip_start=packet['lens'][3]-4.2
    assert optic.data.clip_start>15.
    scene.cycles.samples=spp
    scene.cycles.seed=1248
    scene.cycles.max_bounces=5
    scene.cycles.use_adaptive_sampling=quality=='print'
    scene.cycles.use_denoising=True
    rig=record(scene,device)
    rig.update(slot=slot,lens=optic.data.lens,clip=optic.data.clip_start,region=box)
    assert rig['width']==width==rig['height']*2
    if not side:
        plate.update(rig=rig,file=packet['file'],sha256=packet['photo'],frames=[])
    else:
        assert plate['rig']==rig
    dest=PROFILE/('Optics-'+code+'-'+str(side)+'.png')
    tag=dest.with_suffix('.json')
    assert all(not p.is_symlink() and p.resolve()==p for p in (dest,tag))
    stamp=dict(code=code,side=side,sources=source,rig=rig)
    if dest.exists():
        assert ed.read(tag)['sha256']==ed.digest(dest)
    if not dest.exists() or ed.read(tag)['source']!=stamp:
        scene.render.filepath=str(dest)
        bpy.ops.render.render(write_still=True,scene=scene.name)
        assert dest.stat().st_size>3000
        with tag.open('w',encoding='utf8') as f:
            json.dump(dict(source=stamp,sha256=ed.digest(dest)),f,allow_nan=False)
    plate['frames'].append(dict(file=dest.name,sha256=ed.digest(dest),record=ed.digest(tag)))


def evaluate(quality,device):
    source=dict(quality=quality,rings=ed.digest(RINGS),tool=ed.digest(Path(__file__)),
                lens=ed.digest(HERE/'forebody_tip_lens.py'),chart=ed.digest(BOARD),authors=fit.authors(),
                gallery=ed.digest(HERE/'forebody_optic_stand.py'))
    packets=ed.read(RINGS)
    portraits={}
    for code in sorted(fit.CODES,key=lambda k:k!='MCL40'):
        path=ed.path(code)
        doc=surface_deck(ROOT,code)
        issued='service' in doc
        if not issued:
            assert quality=='test'
            for p in (path,ed.receipt(code)):
                change.retain(p)
        parent=change.prior(path)
        old=ed.digest(parent)
        assert old==(doc['service']['parent'] if issued else doc['sha256'])
        proof=dict(source,original=old,current=(doc['sha256'] if issued else None))
        packet=packets[code]
        assert packet['authors']==fit.recipe()
        link=ROOT/('.'+code+'-Optics.link.blend')
        assert not link.exists() and not link.is_symlink() and link.resolve()==link
        plate=dict(source=proof)
        try:
            os.link(parent,link)
            for side in range(2):
                change.open_scene(path if side else link)
                assert not any(lib.is_missing for lib in bpy.data.libraries)
                if side:
                    if issued:
                        layer=doc['service']
                        assert packet==layer['packet']
                        groups=change.inspect(code,doc,packet)
                        assert groups==layer['groups']
                    else:
                        actual,groups=change.prepare(code,doc)
                        assert actual==packet
                    slot='2' if code in ('MCL40','AMR26') else '1'
                    plate['section']=groups[slot]
                exposure(code,proof,plate,device,quality,packet,side)
        finally:
            if link.is_file() and not link.is_symlink() and link.samefile(parent):
                link.unlink()
        assert old==ed.digest(parent) and ed.digest(path)==doc['sha256']
        portraits[code]=plate
        print('Captured',code,quality,packet['sides'],flush=True)
    portraits={code:portraits[code] for code in fit.CODES}
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(BOARD),str(WORK)],
                   input=json.dumps(dict(sources=source,cars=portraits),allow_nan=False).encode(),
                   check=True,cwd=HERE.parents[1])


if __name__=='__main__':
    quality,device=ed.args[2:]
    assert __debug__ and quality in ('test','print') and device in ('CPU','OPTIX')
    evaluate(quality,device)
