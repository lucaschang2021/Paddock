"""AMR26. Only the cooling kit changes within a pair.

The additional rear viewpoint is a design inspection view. The opposite
photograph is useful for the outer contour, not the number of open vents.
"""
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))
from track_amr_interface import verify,toggle
from track_r26_proof import inspect_material,reframe,pair,slots
from track_studio import arguments,setup,digest

CODE='AMR26'


def low_sun(scene):
    # Second session. The shoulder sees the long, bright pit exit behind
    # the rear tyres. Use the same finite sources on both shells.
    import math
    import bpy
    from photography import fixture
    sun,=[o for o in scene.objects if o.type=='LIGHT' and o.data.type=='SUN']
    sun.location=(3.51,-.672,2.921)
    sun.rotation_euler=(-sun.location).to_track_quat('-Z','Y').to_euler()
    sun.data.energy=8.01
    sun.data.angle=math.radians(.93)
    sun.data.color=(.976,.997,1.)
    for o in scene.collection.children['Survey • aston_martin'].objects:
        if o.type=='MESH' and not o.name.startswith('Course • riding surface'):
            o.hide_render=True
    # Recover the pit-exit kerb from its ground-plane crossing. In the
    # full second photo the far line stays 2.72 m from the centre plane.
    from track_road import Set,pigment,WHITE
    track=Set(scene,'Exit • Aston Martin')
    white=pigment('Pit exit • limestone',WHITE)
    red=pigment('Pit exit • crimson',(.568,.0039,.0052,1.))
    def ribbon(y,w,x0,x1,mat):
        track.ribbon('Pit exit • marking',mat,lambda x:y-.0016*x,x0,x1,0.,w,.00355,.00355,steps=1)
    ribbon(1.568,.161,-23.,24.,white)
    for i in range(-10,10):
        start=.368+2.369*i
        ribbon(1.729,.997,start,start+2.369,red if i%2==0 else white)
    fixture('Pit exit • open end',(4.786,-.631,1.471),(.814,-.292,.548),
            (2.811,1.573),250.,(.067,.992,1.),along=(0.,1.,0.))
    fixture('Pit exit • roof edge',(3.78,-.784,2.384),(.383,-.377,.654),
            (4.046,.385),26.,(.451,.956,.989),along=(0.,1.,0.))
    fixture('Pit exit • open garage',(-1.04,-2.89,2.25),(.52,-.268,.558),
            (5.019,3.3),92.,(.822,.935,1.),along=(1.,0.,0.))
    scene.view_settings.exposure+=.049
    bpy.context.view_layer.update()

def main(o):
    folder=o.out
    root=o.models.parent
    assert folder.resolve() not in (root.resolve(),(root/'Studio').resolve(),o.models.resolve())
    case=json.loads((root/'Checks/AMR26-Vents.json').read_bytes())
    anchor=next(r for r in json.loads((HERE/'support_views.json').read_bytes())
                if r['id']=='aston_martin')
    assert anchor['lens']==case['survey']['lens']
    scene=setup(o,CODE,'survey')
    details=verify(scene)
    views={}
    camera=scene.camera.data
    camera.clip_end=max(400.,camera.clip_end)
    camera.dof.use_dof=False
    def expose(mode,pose,width,box,frame,samples):
        delta=reframe(scene,pose,width,box,frame)
        views[mode]=dict(pair(scene,folder,mode,delta,samples,CODE,toggle),
                         calibration=dict(lens=pose,width=width,crop=box,frame=frame))
    high=anchor['lens'],anchor['frame'][0],(959,816,1060),2700
    opposite=case['opposite']['lens'],3200,(2090,718,1120),3200
    # Elevated and displaced sufficiently to see over the upper rear wing.
    aft=[176.,31.,0.,17.,.54,800.,500.],1600,(752,565,1110),1600
    for mode,rig in (('survey',high),('rear',aft)):
        expose(mode,*rig,o.samples)
    targets=slots(scene)
    assert len(targets)>3
    original=[slot.material for slot in targets]
    for mode in ('clay','zebra','wire'):
        paint=inspect_material(mode)
        for slot in targets:
            slot.link='OBJECT'
            slot.material=paint
        expose(mode,*high,min(o.samples,44 if mode!='wire' else 27))
    for slot,paint in zip(targets,original,strict=True):
        slot.material=paint
    low_sun(scene)
    expose('opposite',*opposite,o.samples)
    result=dict(schema=1,glb=digest(root/'GLB/AMR26.glb'),
                step=digest(root/'STEP/AMR26-Vents.step'),
                kit=digest(root/'Checks/AMR26-Vents.json'),
                width=o.width,height=round(o.width*.625),views=views,fit=details,
                sources={f:digest(HERE/f) for f in ('track_amr_kit.py','track_amr_proof.py',
                         'track_amr_interface.py','track_r26_proof.py','track_daylight.py',
                         'track_session_print.py','track_studio.py','track_road.py',
                         'track_test_lacquer.py','support_views.json')})
    proof=folder/'AMR26-study.json'
    pending=proof.with_suffix('.pending')
    pending.write_text(json.dumps(result,separators=(',',':'),allow_nan=False)+'\n',encoding='utf8')
    pending.replace(proof)
    print('AMR26 •',len(views),'matched pairs',details,flush=True)


if __name__=='__main__':
    main(arguments())
