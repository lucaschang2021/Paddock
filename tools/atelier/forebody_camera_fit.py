"""Check the full mobile camera path without publishing cameras or images."""
import sys,os,bpy
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import track_studio as studio
import forebody_outfit as outfit
import forebody_cap_field as cap
import forebody_front_field as field
import forebody_cockpit_bind as s
import forebody_enamel as enamel
from forebody_installation import replace,shoulders

def survey(o,code,view):
    scene=studio.setup(o,code,view)
    outfit.seat(scene,o.models,code)
    work=Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    registration=outfit.read(work/'checks'/(code+'-Register.json'))
    drift=cap.increment(o.models,code)
    for q in cap.on_car(scene,drift).values():
        ob=field.find(scene,q)
        field.attach(ob,field.shape(ob.data,q))
        field.check(ob,q)
    pool=s.create(o.models,registration)
    shoulders(scene,o.models,code,view,registration,pool)
    s.match(scene,registration,pool,replace,True)
    if view not in studio.PAINTS:
        enamel.apply(scene,code,replace)
    for q in cap.on_car(scene,drift,True).values():
        field.check(field.find(scene,q,True),q)
    result=s.evaluate(scene,True)
    assert all(entry['custom']for entry in result.values())
    print('Camera ready',code,view,len(scene.objects),scene.get('Finish groups'),flush=True)

if __name__=='__main__':
    args=studio.arguments()
    assert __debug__ and args.no_render and not args.save
    for key in args.cars:
        for view in args.views:
            assert view!='angle'
            survey(args,key,view)
    bpy.ops.wm.read_factory_settings(use_empty=True)
