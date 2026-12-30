"""Probe a fitted studio with a live, removable cockpit swap. Never save."""
from pathlib import Path
import os,sys,bpy,json
from hashlib import sha256
args=sys.argv[sys.argv.index('--')+1:]
root,work=map(Path,args[:2])
here=Path(__file__).resolve().parent
sys.path[:0]=[str(here),str(root/'Source')]
import forebody_cockpit_bind as s
from studio import show,replace

for code in args[2:]:
    p=root/(code+'-Front.blend')
    if not p.is_file():p=root/(code+'-Finish.blend')
    bpy.ops.wm.open_mainfile(filepath=str(p),load_ui=False,use_scripts=False)
    sc,=[a for a in bpy.data.scenes if not a.library and '01  ' in a.name]
    show(sc)
    reg=s.read(work/'checks'/(code+'-Register.json'))
    assert reg['process']==s.digest(here/'forebody_registration.py')
    print('Align',code,sc.name,flush=True)
    listing=s.locate(sc,reg)
    print('Found',code,len(listing),flush=True)
    pool=s.create(root,reg)
    s.match(sc,reg,pool,replace,True)
    record=s.evaluate(sc,True)
    assert len(record)==len(listing)
    print('Seated',code,flush=True)
