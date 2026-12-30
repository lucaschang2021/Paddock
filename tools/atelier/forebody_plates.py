"""Whole-body, registered clay views. Blender only holds one assembly.
A single reusable lossless staging frame is encoded and verified immediately.
"""
import os,sys,json,subprocess,hashlib
from pathlib import Path
import bpy
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from white_build import select_camera,set_device
from track_library import save_staged

CUTS={
 'side':(2688,64),'front':(1920,64),'top':(2432,64),
 'fore45':(2368,72),'rear45':(2320,72),
 'nose':(1792,72),'link':(1792,72),'inlet':(1728,68),
 'cockpit':(1792,72),'cowl':(1728,68),'hinge':(1728,68),'exit':(1728,68),
 'T-Cam':(1696,72),'arch':(1920,20),'archWire':(1920,20),
 'Linkage':(1728,64),'LinkageTravel':(1728,64),'noseTravel':(1792,72),
 'RIS':(1648,64),'hub':(1648,64),'caliper':(1744,64),
 'Rocker':(1728,64),'Latch':(1712,64),'edge':(1728,68)
}
PREVIOUS={'side','front','top','fore45','nose','link','cockpit','arch','archWire'}
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def signatures(sc):
    return dict(lights=sorted([list((q.name,float(q.data.energy),list(q.location),list(q.rotation_euler)))
                               for q in sc.objects if q.type=='LIGHT']),
                seed=sc.cycles.seed,color=sc.view_settings.view_transform,
                look=sc.view_settings.look,exposure=sc.view_settings.exposure,
                world=sc.world.name,camera=list(sc.camera.location),axis=list(sc.camera.rotation_euler),
                span=sc.camera.data.ortho_scale,frame=sc.frame_current)


def ready(images,id,spec,stamp):
    if not stamp.is_file():return False
    item=read(stamp).get(id,{})
    if id.split('-')[0] in SERVICE and item.get('rig',{}).get('inspection')!=SERVICE[id.split('-')[0]]:return False
    return item.get('geometry')==spec and (images/item['file']).is_file() and sha(images/item['file'])==item.get('sha256')


def arch_scene(parent,assembly,code,view,w):
    """An isolated Halo inspection in each independently saved assembly.

    Both editions use the same cockpit datum and the same reflection
    vector. Reuse the original mesh, bevel and transform. Everything in
    the temporary scene is released when the next assembly opens.
    """
    from mathutils import Vector
    from grid import GRID
    from track_setup import PROFILES
    if str(assembly/'Source') not in sys.path:sys.path.insert(0,str(assembly/'Source'))
    from gauges import world,wire,stripe
    car=next(c for c in GRID if c.code.replace(' ','-')==code)
    sc=bpy.data.scenes.new(code+' / '+view)
    sc.world=world()
    sc.render.engine='CYCLES'
    set_device(sc,'OPTIX')
    sc.cycles.use_denoising=False
    sc.cycles.use_adaptive_sampling=False
    sc.cycles.max_bounces=1
    sc.cycles.seed=7410
    sc.render.threads_mode='FIXED'
    sc.render.threads=6
    sc.render.film_transparent=False
    sc.render.use_motion_blur=False
    sc.render.image_settings.color_mode='RGB'
    sc.render.image_settings.color_depth='8'
    sc.view_settings.view_transform='AgX'
    sc.view_settings.look='AgX - Medium High Contrast'
    sc.view_settings.exposure=-.38
    sc.render.resolution_x=w
    sc.render.resolution_y=960
    label='Halo inspection'
    data=bpy.data.cameras.new(label)
    camera=bpy.data.objects.new(label,data)
    data.type='ORTHO'
    data.ortho_scale=.942
    sc.collection.objects.link(camera)
    sc.camera=camera
    x=(PROFILES[car.id].cockpit[0]-car.front)*.001
    centre=Vector((x+.248,0.,.727))
    camera.location=centre+Vector((-.522,1.,.258)).normalized()*6.
    camera.rotation_euler=(centre-camera.location).to_track_quat('-Z','Y').to_euler()
    rows=[]
    mat=stripe()if view=='arch'else wire()
    for obj in parent.objects:
        name=obj.get('Part','')
        if obj.type!='MESH' or not name.startswith('Halo'):continue
        inst=obj.copy()
        sc.collection.objects.link(inst)
        inst.parent=None
        inst.matrix_world=obj.matrix_world
        assert len(inst.material_slots)
        for slot in inst.material_slots:
            slot.link='OBJECT'
            slot.material=mat
        rows.append(name)
    assert {'Halo','Halo post','Halo fairing'}.issubset(rows),rows
    bpy.context.window.scene=sc
    sc.frame_set(1)
    bpy.context.view_layer.update()
    return sc


THROAT_AXIS={'W17':'21/17','MCL40':'24/17','SF-26':'30/17','RB22':'30/8',
             'AMR26':'21/17','A526':'21/17','FW48':'24/17','VCARB-03':'30/8',
             'VF-26':'27/17','R26':'12/17','MAC-26':'21/13'}
SERVICE={'inlet':'throat-1','exit':'pit-2','edge':'pit-2','caliper':'rotor-3','Rocker':'rotor-3'}


def rig_inspection(sc,view,w,throat=None):
    """Transient changes only. No part is moved and no .blend is saved.
    The two underbody views use a real inspection pit and low return panel.
    """
    from mathutils import Vector
    travel={'noseTravel':'nose','LinkageTravel':'Linkage'}
    select_camera(sc,travel.get(view,view),w)
    sc.frame_set(25 if view in travel else 1)
    bpy.context.view_layer.update()
    excluded=[]
    def remove(item):
        if not item.hide_render:
            item.hide_render=True
            excluded.append(item)
    panels=[]
    spares=[]
    study=None
    if view=='inlet':
        # Cross the real opening from upstream. The legacy 58-degree side
        # inspection mostly sees the outside of the cheek. Look down the
        # duct and keep both wheel assemblies installed, including uprights.
        import math
        code=sc['Chassis']
        if throat is None:raise ValueError('Missing measured throat centre')
        yaw,elevation=map(int,throat['ray'].split('/'))
        assert 12<=yaw<=42 and 4<=elevation<=17
        a,b=map(math.radians,(yaw,elevation))
        eye=Vector((-math.cos(a)*math.cos(b),math.sin(a)*math.cos(b),math.sin(b)))
        focus=Vector(throat['focus'])
        target=focus+Vector((.130,.057,-.073))
        cam=sc.camera
        assert cam.data.type=='ORTHO'
        cam.data.ortho_scale=1.318
        cam.location=target+10.*eye
        cam.rotation_euler=(-eye).to_track_quat('-Z','Y').to_euler()
        lamp=bpy.data.lights.new('Inlet inspection','AREA')
        lamp.shape='RECTANGLE'
        lamp.size,lamp.size_y=.39,.052
        lamp.energy=9.
        lamp.color=(.93,.974,1.)
        beam=bpy.data.objects.new('Inspection • core slit',lamp)
        sc.collection.objects.link(beam)
        beam.location=focus+Vector((-.766,.221,.135))
        beam.rotation_euler=(focus-beam.location).to_track_quat('-Z','Y').to_euler()
        panels.append(beam)
        # A narrow strip picks up the metal in the actual radiator stack.
        # Restrict the material override to this temporary inspection.
        from white_materials import build
        study=build('Inspection • radiator','777572',.34,.76,.02,1500.,.000026,'brushed')
        for q in sc.objects:
            if q.get('Part')!='Radiator lamella':continue
            for slot in q.material_slots:
                spares.append((slot,slot.link,slot.material))
                slot.link='OBJECT'
                slot.material=study
        assert len(spares)>=10, (code,len(spares))
    if view in ('exit','edge'):
        remove(sc.objects['Ground • Z = 0 m'])
        lamp=bpy.data.lights.new('Pit return','AREA')
        lamp.shape='RECTANGLE'
        lamp.size,lamp.size_y=(1.77,.34) if view=='exit' else (2.36,.26)
        lamp.energy=129. if view=='exit' else 96.
        lamp.color=(.89,.934,1.)
        beam=bpy.data.objects.new('Inspection pit • strip',lamp)
        sc.collection.objects.link(beam)
        beam.location=Vector((4.87,-.62,-.231)if view=='exit'else(2.27,1.86,-.365))
        aim=Vector((3.34,.0,.15)if view=='exit'else(2.27,.711,.088))
        beam.rotation_euler=(aim-beam.location).to_track_quat('-Z','Y').to_euler()
        panels.append(beam)
        low=bpy.data.lights.new('Vertical relief','AREA')
        low.shape='RECTANGLE'
        low.size,low.size_y=.24,1.02
        low.energy=87. if view=='exit' else 42.
        low.color=(1.,.96,.864)
        strip=bpy.data.objects.new('Inspection pit • return',low)
        sc.collection.objects.link(strip)
        strip.location=Vector((4.2,1.066,-.245)if view=='exit' else(1.036,1.464,-.175))
        strip.rotation_euler=(aim-strip.location).to_track_quat('-Z','Y').to_euler()
        panels.append(strip)
    if view in ('caliper','Rocker'):
        # The front tyre and complete rim are removed for the service view.
        # Also withdraw the detachable brake shroud to expose the caliper.
        kit={'Slick','Tyre sidewall rib','Rim barrel','Rim bright lip',
             'Valve grommet','Valve ring','Pressure sensor','Sensor port',
             'Tyre valve','Valve cap','Brake shroud','Outboard disc','Centre return',
             'Centre colour ring','Forged web rib','Drive lobe','Axle end dome',
             'Lock witness','Disc mounting washer','Disc fastener','Fastener hex',
             'Centre lock','Axle nut socket'}
        for q in sc.objects:
            name=q.get('Part','')
            if not (name in kit or name.startswith('Tyre size stamp ')):continue
            middle=q.matrix_world@(sum((Vector(v)for v in q.bound_box),Vector((0,0,0)))/8.)
            if middle.x<.48 and middle.y>.25:remove(q)
        assert sum(q.get('Part')=='Slick' for q in excluded)==1
        assert sum(q.get('Part')=='Brake shroud'for q in excluded)==1
        assert sum(q.get('Part')=='Outboard disc' for q in excluded)==1
        # Distinguish the graphite friction faces and the cooling
        # passages from the titanium bell in this inspection view only.
        from white_materials import build
        study=build('Service • carbon friction face','414144',.493,.094,.014,1650.,.000032)
        for q in sc.objects:
            if q.get('Part','') not in ('Rotor outboard face','Rotor inboard face',
                'Rotor cooling vane','Caliper inner pad','Caliper outer pad'):continue
            if q['Group'] not in (8,9):continue
            for slot in q.material_slots:
                spares.append((slot,slot.link,slot.material))
                slot.link='OBJECT'
                slot.material=study
        assert spares
        if view=='caliper':
            # Recenter on the actual front rotor. The longitudinal origin
            # in the white assembly is the team's own front wheel centre.
            cam=sc.camera
            cam.data.ortho_scale=.622
            cam.location.x+=(.05-((cam.matrix_world@Vector((0.,0.,-10.))).x))
    bpy.context.view_layer.update()
    def restore():
        for slot,link,old in spares:
            slot.material=old
            slot.link=link
        if study and not study.users:bpy.data.materials.remove(study)
        for q in excluded:q.hide_render=False
        for panel in panels:
            data=panel.data
            bpy.data.objects.remove(panel,do_unlink=True)
            if not data.users:bpy.data.lights.remove(data)
        sc.frame_set(1)
        bpy.context.view_layer.update()
    return restore


def pass_one(base,assembly,root,code,source,prior,shot_list):
    stem='base' if prior else 'fitted'
    models=base if prior else assembly
    model=models/(code+'.blend'if prior else source['file'])
    key=source['original'] if prior else source['sha256']
    assert sha(model)==key
    archive=root/'latest'/'audit'
    stage=root/'latest'/'profile'
    study=root/'latest'/'checks'
    record=study/(code+'-clay.json')
    jobs=[]
    for view in shot_list:
        if prior and view not in PREVIOUS:continue
        if ready(archive,view+'-'+stem,key,record):continue
        jobs.append(view)
    if not jobs:return
    bpy.ops.wm.open_mainfile(filepath=str(model),load_ui=False,use_scripts=False)
    sc=bpy.context.scene
    set_device(sc,'OPTIX')
    assert sc['Chassis']==code and not bpy.data.libraries
    assert sc.render.engine=='CYCLES'
    sc.frame_set(1)
    sc.render.threads_mode='FIXED'
    sc.render.threads=6
    sc.render.use_persistent_data=True
    main=sc
    for view in jobs:
        w,n=CUTS[view]
        reset=None
        if view in ('arch','archWire'):
            sc=arch_scene(main,assembly,code,view,w)
        else:
            sc=main
            bpy.context.window.scene=sc
            throat=None
            if view=='inlet':
                plate=read(assembly/'Throats.json')['rows'][code]
                axis=THROAT_AXIS[code]
                assert plate['scores'][axis]>plate['original'],(code,axis)
                throat={'focus':plate['focus'],'ray':axis}
            reset=rig_inspection(sc,view,w,throat)
        sc.cycles.samples=n
        path=stage/'clay-registered.png'
        assert not path.is_symlink()and not path.exists()
        sc.render.filepath=str(path)
        sc.render.image_settings.file_format='PNG'
        sc.render.image_settings.compression=15
        sc.render.resolution_percentage=100
        print('Clay',code,stem,view,w,n,flush=True)
        anchor=signatures(sc)
        if view in SERVICE:anchor['inspection']=SERVICE[view]
        if view=='inlet':
            anchor['axisDegrees']=axis
            anchor['radiatorRays']=[plate['original'],plate['scores'][axis]]
        if not prior and view in PREVIOUS:
            before=read(record)[view+'-base']
            assert before['rig']==anchor,(code,view,before['rig'],anchor)
        try:
            bpy.ops.render.render(write_still=True)
            assert path.is_file()
            subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(assembly/'Source'/'clay_proof.py'),code,
                            view,stem,key,json.dumps(anchor,separators=(',',':')),str(w),str(n)],check=True)
        finally:
            assert path.parent.resolve()==stage.resolve()and not path.is_symlink()
            if path.exists():path.unlink()
            if reset:reset()


if __name__=='__main__':
    assembly,root,*codes=sys.argv[sys.argv.index('--')+1:]
    assembly,root=Path(assembly),Path(root)
    table=read(assembly/'Assembly.json')
    base=assembly.parent/'Track'/'White'
    subset=os.environ.get('ATELIER_PLATES','').split()or list(CUTS)
    assert set(subset)<=set(CUTS)
    for k in codes or list(table):
        for prior in [True,False]:
            pass_one(base,assembly,root,k,table[k],prior,subset)
