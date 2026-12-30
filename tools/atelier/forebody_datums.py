"""Inspect the authored object frame before installing a clay replacement."""
from pathlib import Path
import sys,bpy,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from forebody_surface import work,root,edition,exposure,show,index,register,clay,read,args
from forebody_front_field import coordinates

for c in args[2:]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    deck=index.lens_file(root,c)
    prior=exposure(c,deck,5)
    show(prior)
    for f in (31,1,26):
        prior.frame_set(f)
        bpy.context.view_layer.update()
        rec=read(register(c))
        for r in rec['jobs']:
            ob=clay.component(prior,r)
            m=np.array(ob.matrix_world)
            if np.max(np.abs(m-np.eye(4)))<1.e-6:continue
            print('Datum',c,f,r['id'],ob.name,ob.parent.name if ob.parent else 'free',
                  np.round(m[:3].ravel(),5).tolist(),ob.modifiers.keys(),flush=True)
    print('Scanned',c,flush=True)
