"""Find an unobstructed lens for a high shoulder. Never save the master."""
import sys,os,json,math
from pathlib import Path
if __name__=='__main__' and len(sys.argv)==4:
    import forebody_joint_plate as page
    assert sys.argv[3]=='VCARB-03'
    page.LABEL[83]='后支座   ·   临时隐去外肩'
    page.plate(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),sys.argv[3])
    sys.exit(0)

import bpy
from mathutils import Vector
src=Path(__file__).resolve().parent
sys.path.insert(0,str(src))
i=sys.argv.index('--')
root,work,mode,code=sys.argv[i+1:]
root,work=Path(root),Path(work)
assert work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest' and code=='VCARB-03'
# Read the checked studio, including the corresponding original camera.
sys.argv[i+2:]=['verify']
import forebody_joint_studio as rig
sc,=[s for s in bpy.data.scenes if s.get('Model')==code]
rig.switch(sc,83)
graph=bpy.context.evaluated_depsgraph_get()
cam=sc.camera
pin=next(o for o in sc.objects if o.get(rig.GEO_CODE)==707)
focus=pin.location.copy()+Vector((0.,0.,.002))
rays=[focus+Vector((x*.003,y*.003,.001))for x in (-1,0,1) for y in (-1,0,1)]
def visible(point):
    q=[]
    for spot in rays:
        hit,where,n,k,ob,_=sc.ray_cast(graph,point,(spot-point).normalized(),distance=.93)
        q.append(ob.get(rig.GEO_CODE)if hit else -1)
    return q

eyes=[cam.location.copy(),Vector((.226,-.351,1.239)),Vector((.331,-.312,1.239)),
      Vector((.165,-.221,1.245)),Vector((.425,-.231,1.169)),Vector((.161,-.114,1.246)),
      Vector((.308,-.103,1.197)),Vector((.171,-.245,1.245))]
obstructed=[visible(e)for e in eyes]
assert all(set(r)=={849}for r in obstructed)
panel=next(o for o in sc.objects if o.get(rig.GEO_CODE)==849)
panel.hide_set(True)
bpy.context.view_layer.update()
tests=[visible(e)for e in eyes]
for n,hit in enumerate(tests):print('Camera',n,'occlusion',hit,flush=True)
if mode!='scan':
    selection=int(mode)
    assert tests[selection].count(707)==len(rays)
    cam.location=eyes[selection]
    aim=focus+Vector((.009,.001,-.009))
    rig.point(cam,aim)
    cam.data.shift_y=.016
    cam.data.lens=103.
    panel.hide_set(False)
    for f in (1,42,66,83,101):
        panel.hide_render=f==83
        rig.render(sc,f,1600,40,rig.stage/('Joint-%d.png'%f))
    script=Path(__file__)
    cmd=[os.environ['ATELIER_FIT_PY'],'-B',str(script),str(root),str(work),code]
    rig.subprocess.run(cmd,check=True,cwd=src.parents[1],timeout=120)
    ledger=work/'checks'/(code+'-Joint.json')
    receipt=rig.get(ledger)
    receipt['serviceView']=dict(frame=83,lens=103.,eye=list(eyes[selection]),target=list(aim),shift=.016,
        rays=len(rays),hits=tests[selection],original=obstructed[0],removedAt83=849,script=rig.sha(Path(__file__)))
    rig.write(ledger,receipt)
    assert rig.sha(rig.target)==receipt['scene']
