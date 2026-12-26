"""Three matched photographic pairs and three surface inspection pairs.

Run with track_studio.py arguments. Output goes into the pre-existing rolling
proof directory, never the GLB or Studio folder. No .blend is written here.
"""
from hashlib import sha256
from pathlib import Path
import json
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix,Vector
import numpy as np

HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))
from track_r26_interface import verify,toggle
from track_studio import arguments,setup,digest
from track_projection import lens,project


def reframe(scene,pose,width,box,source_width):
    # Cropping a fixed sensor. Preserve the world-space entrance pupil,
    # perspective, aperture diameter and original calibration.
    centre,frame,back,d,k,origin=lens(pose)
    cx,cy,size=np.array(box)*(width/source_width)
    camera=scene.camera
    def conv(p):
        return Vector((p[0],-p[2],p[1]))
    camera.location=conv(centre+d*back)*.001
    camera.rotation_euler=Matrix((conv(frame[0]),conv(-frame[1]),conv(back))).transposed().to_euler()
    data=camera.data
    data.sensor_fit='HORIZONTAL'
    data.sensor_width=36.
    f=36.*k*d/size
    if data.dof.use_dof:data.dof.aperture_fstop*=f/data.lens
    data.lens=f
    data.shift_x=(cx-origin[0])/size
    data.shift_y=(origin[1]-cy)/size
    scene.render.resolution_y=round(scene.render.resolution_x*.625)
    bpy.context.view_layer.update()
    points=np.array([[x,y,z] for x in (-250,450,870) for y in (160,544) for z in (-700,-335,665)])
    ideal=(project(pose,points)-[cx,cy])/size
    observed=np.array([world_to_camera_view(scene,camera,conv(p)*.001)[:2] for p in points])
    delta=float(np.max(abs((observed-.5)*[1.,-.625]-ideal)))*scene.render.resolution_x
    if delta>.1:raise ValueError(f'Camera discrepancy {delta}')
    return delta


def inspect_material(mode):
    material=bpy.data.materials.new('Inspection • '+mode)
    material.use_nodes=True
    tree=material.node_tree
    def node(kind):
        return tree.nodes.new('ShaderNode'+kind)
    wire=tree.links.new
    shader=tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value=(.54,.53,.502,1.)
    shader.inputs['Roughness'].default_value=.441
    shader.inputs['Coat Weight'].default_value=.051
    if mode=='zebra':
        # Reflected strip field. Its motion is driven by the evaluated
        # normals of the switchable mesh, not UV stripes on a texture.
        geometry=node('NewGeometry')
        reflection=node('VectorMath')
        reflection.operation='REFLECT'
        wire(geometry.outputs['Incoming'],reflection.inputs[0])
        wire(geometry.outputs['Normal'],reflection.inputs[1])
        tilt=node('VectorMath')
        tilt.operation='DOT_PRODUCT'
        wire(reflection.outputs[0],tilt.inputs[0])
        tilt.inputs[1].default_value=(.47,-.31,.826)
        length=node('Math')
        length.operation='MULTIPLY'
        length.inputs[1].default_value=26.3
        wire(tilt.outputs['Value'],length.inputs[0])
        phase=node('Math')
        phase.operation='SINE'
        wire(length.outputs[0],phase.inputs[0])
        ramp=node('ValToRGB')
        a,b=ramp.color_ramp.elements
        a.position=.02
        a.color=(.004,.005,.007,1.)
        b.position=.09
        b.color=(1.4,1.4,1.37,1.)
        wire(phase.outputs[0],ramp.inputs['Fac'])
        emit=node('Emission')
        wire(ramp.outputs[0],emit.inputs['Color'])
        wire(emit.outputs['Emission'],tree.nodes['Material Output'].inputs['Surface'])
    if mode=='wire':
        wireframe=node('Wireframe')
        wireframe.use_pixel_size=True
        wireframe.inputs['Size'].default_value=.83
        dye=node('MixRGB')
        dye.inputs[1].default_value=(.541,.555,.568,1.)
        dye.inputs[2].default_value=(.004,.007,.010,1.)
        wire(wireframe.outputs[0],dye.inputs[0])
        wire(dye.outputs[0],shader.inputs['Base Color'])
    return material


def slots(scene):
    group=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    return [slot for ob in group.all_objects if ob.type=='MESH' for slot in ob.material_slots
            if slot.material and slot.material.name.startswith('Livery.')]


def pair(scene,folder,mode,shift,samples,car='R26',switch=toggle):
    def gauge():
        return dict(pose=[*scene.camera.location,*scene.camera.rotation_euler],
                    lens=scene.camera.data.lens,shift=shift,
                    principal=[scene.camera.data.shift_x,scene.camera.data.shift_y],
                    dimensions=[scene.render.resolution_x,scene.render.resolution_y],
                    world=scene.world.name if scene.world else None,
                    source=[(o.name,*o.location,*o.rotation_euler,o.data.energy)
                            for o in scene.objects if o.type=='LIGHT'],
                    transform=scene.view_settings.view_transform,look=scene.view_settings.look,
                    exposure=scene.view_settings.exposure,frame=scene.frame_current,
                    samples=scene.cycles.samples,seed=scene.cycles.seed)
    files={}
    scene.cycles.samples=samples
    scene.cycles.use_denoising=mode not in ('wire','zebra')
    scene.cycles.adaptive_threshold=.021 if mode not in ('wire','zebra') else .00
    scene.render.use_persistent_data=True
    for on in (False,True):
        switch(scene,on)
        name='after' if on else 'before'
        if not on:measurement=gauge()
        else:assert gauge()==measurement
        path=folder/(car+'-study-'+mode+'-'+name+'.png')
        scene.render.filepath=str(path)
        print('Exposing',path.name,flush=True)
        bpy.ops.render.render(write_still=True)
        files[name]=digest(path)
    if files['before']==files['after']:raise ValueError('No visible change in '+mode)
    return dict(images=files,lighting=sha256(json.dumps(measurement,sort_keys=True).encode()).hexdigest(),
                shift=round(shift,5),samples=samples)


def third_day(scene):
    # The wheel-only pose is a different session. Remove the survey rack
    # and tyre smoke. Use one warm long return for both assembled shells.
    from photography import fixture
    gear=scene.collection.children['R26 • Removable pressure rakes']
    gear.hide_render=True
    for o in scene.collection.children['Survey • audi'].objects:
        if o.type=='MESH' and not o.name.startswith('Course • riding surface'):
            o.hide_render=True
    suns=[]
    for o in scene.objects:
        if o.type!='LIGHT':continue
        if o.data.type=='SUN':
            suns.append(o)
            o.location=(-5.24,-3.72,5.7)
            o.rotation_euler=(-o.location).to_track_quat('-Z','Y').to_euler()
            o.data.energy=6.82
            o.data.color=(1.,.927,.793)
        else:o.data.energy*=.29
    assert len(suns)==1
    fixture('Day 3 • pit wall',(-5.11,3.19,2.88),(.135,.662,.495),(3.755,.443),
            327.,(1.,.955,.891),along=(1.,1.,0.))
    fixture('Day 3 • sky',(-1.62,2.71,4.01),(-.41,.56,.35),(5.48,4.64),
            358.,(.869,.943,1.),along=(1.,0.,0.))
    fixture('Day 3 • desert shoulder',(.094,6.752,1.428),(.405,.61,.412),(5.35,1.03),
            174.,(1.,.845,.681),along=(1.,0.,0.))
    scene.view_settings.exposure+=.067
    scene.camera.data.dof.use_dof=False
    bpy.context.view_layer.update()


def main(o):
    folder=o.out
    root=o.models.parent
    assert folder.resolve() not in (root.resolve(),(root/'Studio').resolve(),o.models.resolve())
    case=json.loads((root/'Checks/R26-Rear.json').read_bytes())
    views={}
    for view,file,box,w in (
        ('angle','oblique.json',(994,868,910),3200.),
        ('survey','support_views.json',(1354,867,1430),2700.)):
        obs=next(r for r in json.loads((HERE/file).read_bytes()) if r['id']=='audi')
        scene=setup(o,'R26',view)
        details=verify(scene)
        shift=reframe(scene,obs['lens'],obs.get('frame',[768])[0],box,w)
        views[view]=pair(scene,folder,view,shift,o.samples)
    # The third camera uses wheel landmarks only. Only change lighting
    # between sessions, never inside a comparison pair.
    third_day(scene)
    shift=reframe(scene,case['poses'][0]['camera'],768,(1542,1322,1100),3200.)
    views['rear']=pair(scene,folder,'rear',shift,o.samples)
    targets=slots(scene)
    assert len(targets)>3
    for mode in ('clay','zebra','wire'):
        paint=inspect_material(mode)
        for slot in targets:
            slot.link='OBJECT'
            slot.material=paint
        views[mode]=pair(scene,folder,mode,shift,min(o.samples,44 if mode!='wire' else 27))
    result=dict(schema=1,glb=digest(root/'GLB/R26.glb'),
                step=digest(root/'STEP/R26-Bahrain.step'),
                kit=digest(root/'Checks/R26-Bahrain.json'),station=digest(root/'Checks/R26-Rear.json'),
                width=o.width,height=round(o.width*.625),views=views,fit=details,
                sources={f:digest(HERE/f) for f in ('track_r26_kit.py','track_r26_proof.py',
                         'track_r26_interface.py','track_daylight.py','track_reflector.py',
                         'track_session_print.py','track_studio.py','track_road.py','track_shutter.py')})
    proof=folder/'R26-study.json'
    pending=proof.with_suffix('.pending')
    pending.write_text(json.dumps(result,separators=(',',':'),allow_nan=False)+'\n',encoding='utf8')
    pending.replace(proof)
    print('R26 •',len(views),'matched pairs',details,flush=True)


if __name__=='__main__':
    main(arguments())
