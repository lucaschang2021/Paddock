"""Fixed-camera on-vehicle proofs. No base library or output photograph is edited."""
from pathlib import Path
from hashlib import sha256
import sys,os,json,bpy,time
argv=sys.argv[sys.argv.index('--')+1:]
root,latest=map(Path,argv[:2])
here=Path(__file__).resolve().parent
sys.path[:0]=[str(here),str(root/'Source')]
from forebody_enamel import apply,identity
from white_build import set_device
from studio import show,replace
from finish_plates import geometry

def digest(p):return sha256(p.read_bytes()).hexdigest()

def proof(code,action,number,width,samples):
    t=time.time()
    front=root/(code+'-Front.blend')
    assembly=front if front.exists()else root/(code+'-Finish.blend')
    assert action in ('study','base','final')
    test=latest/'profile'/(code+'-'+action+str(number)+'.png')
    note=latest/'checks'/(code+'-'+action+str(number)+'.json')
    wanted=dict(source=digest(assembly),process=identity(),studio=digest(Path(__file__)),
                width=width,samples=samples,mode=action,view=number)
    assert not test.is_symlink()and not note.is_symlink()
    if note.is_file()and test.is_file():
        prior=json.loads(note.read_bytes())
        if prior['input']==wanted and digest(test)==prior['sha256']:
            print('Confirmed',test.name,flush=True)
            return
    bpy.ops.wm.open_mainfile(filepath=str(assembly),load_ui=False,use_scripts=False)
    sc,=[q for q in bpy.data.scenes if q.name.startswith(code)and f'{number:02d}  'in q.name and not q.library]
    show(sc)
    assert not any(lib.is_missing for lib in bpy.data.libraries)
    assert all(n.scene==sc for n in sc.compositing_node_group.nodes if n.type=='R_LAYERS')
    before=geometry(sc)
    recipe={} if action=='base'else apply(sc,code,replace)
    show(sc)
    assert geometry(sc)==before
    print('Bound',code,recipe,round(time.time()-t,1),flush=True)
    r=sc.render
    r.use_border=False
    r.resolution_percentage=100
    r.resolution_y=round(width*r.resolution_y/r.resolution_x)
    r.resolution_x=width
    set_device(sc,'OPTIX')
    r.image_settings.file_format='PNG'
    r.image_settings.color_mode='RGB'
    r.image_settings.color_depth='8'
    r.use_persistent_data=False
    sc.cycles.samples=samples
    # A rendered proof and its approval log always occupy the same slot.
    r.filepath=str(test)
    print('Start',code,sc.name,width,samples,sc.cycles.device,flush=True)
    bpy.ops.render.render(write_still=True,scene=sc.name)
    assert test.is_file() and test.stat().st_size>10000
    assert wanted['process']==identity()
    meta=dict(code=code,sha256=digest(test),input=wanted,recipe=recipe,rig=before,
              file=test.name,seconds=round(time.time()-t,1))
    note.write_text(json.dumps(meta,ensure_ascii=False,indent=1),encoding='utf8')
    print('Proof',test.name,meta['seconds'],flush=True)

for code in argv[6:]:proof(code,argv[2],int(argv[3]),int(argv[4]),int(argv[5]))
