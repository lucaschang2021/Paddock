"""Render a circuit car, its calibrated road camera and its paint variants.

Run in Blender 5.2 with --background --python tools/atelier/track_studio.py
followed by -- <GLB> <Studio> --road <Lighting> --hdri <studio.hdr>.
No network access. Input image assets have explicit source and hash records.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time

here=Path(__file__).resolve().parent
if str(here) not in sys.path:sys.path.insert(0,str(here))

import bpy
from closeups import closeup
from framing import reframe
from grid import GRID
from microfinish import apply,lens_response
from photography import arrange, configure, prepare_scene, vehicle
from track_finish import finish
from track_library import current_library,share
from track_helmet import fit
from track_road import trackside

SCENES=('hero','front','cockpit','feature','side','angle')
PAINTS=('mix1','mix2','mix3')
VIEWS=SCENES+PAINTS+('paint','wheel','wing','survey')
CARS={car.code.replace(' ','-'):car for car in GRID}


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def check_road(root):
    rows=json.loads((root/'surfaces.json').read_text(encoding='utf-8-sig'))
    for row in rows:
        path=root/row['file']
        if path.parent!=root or path.stat().st_size!=row['bytes'] or digest(path)!=row['sha256']:
            raise ValueError('Unexpected lighting asset '+row['file'])
    return rows



def nose_transfer(scene):
    """Resolve the PETRONAS film independently of the silver flake below.

    The pigment mask comes from the car's own diffuse UV map, before
    highlights and binder. Its extent is limited in chassis space so it
    cannot pick up the turquoise sidepod, camera cap or suspension trim.
    """
    import math
    from photography import node,wire,split,arithmetic as op
    from track_finish import blend
    from microfinish import linked,ramp,vec
    body=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    target,=[o for o in body.children[0].objects if o.type=='MESH' and
             o.material_slots[0].material.name.startswith('W17 • Test finish 0')]
    t=target.material_slots[0].material.node_tree
    bsdf=t.nodes['Principled BSDF']
    image,=[q for q in t.nodes if q.type=='TEX_IMAGE' and q.image.name=='circuit.png']
    def mul(a,b):return op(t,'MULTIPLY',a,b)
    def sub(a,b):return op(t,'SUBTRACT',a,b)
    def field(p,a,b):return mul(ramp(t,p,a-.003,a),ramp(t,p,b,b+.003,1.,0.))
    x,y,z=split(t,node(t,'TexCoord',label='Top transfer • m').outputs['Object'])
    red,g,blue=split(t,image.outputs['Color'])
    shape=mul(field(x,-1.614,-1.255),mul(field(y,-.107,.107),field(z,.529,.643)))
    # The coloured transfer is sRGB (0,156,145). Ignore its white keyline.
    ink=mul(shape,ramp(t,sub(op(t,'MINIMUM',g,blue),red),.024,.213))
    # A diffuse screen print with the grain of the carrier below it.
    # Retain a trace of the flake reflection through the ink.
    pigment=node(t,'BsdfDiffuse',label='Turquoise transfer')
    pigment.inputs['Color'].default_value=(.0001,.225,.236,1.)
    pigment.inputs['Roughness'].default_value=.231
    wire(t,pigment,'Normal',linked(bsdf,'Normal'))
    mix=node(t,'MixShader',label='Ink coverage')
    wire(t,mix,0,mul(ink,.995))
    wire(t,mix,1,bsdf.outputs[0])
    wire(t,mix,2,pigment.outputs[0])
    wire(t,t.nodes['Material Output'],'Surface',mix.outputs[0])

    # The number has a dark keyline on the silver panel in this frame.
    # Inset the existing 63 contour in its own UV map. Keep both
    # counters and the original glyphs without another texture or font.
    number=mul(field(x,-1.267,-.937),mul(field(y,-.119,.119),field(z,.594,.705)))
    def fill(colour):
        r,g,blue=split(t,colour)
        fg=mul(ramp(t,r,.006,.055,1.,0.),ramp(t,g,.009,.049))
        return mul(fg,ramp(t,g,.117,.192,1.,0.))
    stamp=mul(number,fill(image.outputs['Color']))
    core=stamp
    uv=node(t,'TexCoord',label='Number artwork').outputs['UV']
    for i in range(8):
        s=i*math.pi/4.
        offset=(16.*math.cos(s)/image.image.size[0],16.*math.sin(s)/image.image.size[1],0.)
        probe=node(t,'TexImage',image=image.image,label='Inner stroke '+str(i+1))
        wire(t,probe,'Vector',vec(t,'ADD',uv,offset))
        core=op(t,'MINIMUM',core,fill(probe.outputs['Color']))
    key=sub(stamp,core)
    colour=blend(t,key,linked(bsdf,'Base Color'),(.002,.008,.009,1.))
    wire(t,bsdf,'Base Color',blend(t,core,colour,(.524,.555,.58,1.)))
    for label,border,inside in [('Metallic',.057,.825),('Roughness',.264,.194),
                                ('Specular IOR Level',.139,.41),('Coat Weight',.041,.248)]:
        old=linked(bsdf,label)
        edge=op(t,'ADD',old,mul(key,sub(border,old)))
        wire(t,bsdf,label,op(t,'ADD',edge,mul(core,sub(inside,edge))))


def setup(o,code,view):
    o.car=o.models/(code+'.glb')
    o.mix=int(view[-1]) if view in PAINTS else None
    team=CARS[code].id
    if view in ('angle','survey'):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        configure(o)
        scene=bpy.context.scene
        vehicle(o.car,False,None)
        apply(scene)
        finish(scene)
        fit(scene,code)
        if code=='R26':
            from track_r26_kit import install as mount
            scene['Sidebox fit']=json.dumps(mount(scene,CARS[code]),sort_keys=True)
        if view=='angle':
            trackside(scene,o.road,team,basis=getattr(o,'basis',False))
            if not getattr(o,'basis',False):
                from track_reflector import RETURNS,illuminate
                illuminate(scene,RETURNS[team])
                from track_shutter import track
                track(scene,CARS[code])
        else:
            from track_daylight import second_view
            second_view(scene,o.road,team,basis=getattr(o,'basis',False),study=getattr(o,'return_study',False))
        from track_compounds import install
        install(scene,CARS[code],view)
        from track_session_print import install as apply_film
        apply_film(scene,CARS[code],view)
        lens_response(scene,False)
        if code=='AMR26' and view=='survey':
            from track_amr_kit import install as vent
            scene['Vents fit']=json.dumps(vent(scene,CARS[code]),sort_keys=True)
        from track_test_lacquer import install as laminate
        laminate(scene,code,view)
    else:
        camera_view='hero' if view in PAINTS or view=='feature' else view
        scene,_=prepare_scene(o,camera_view)
        if view=='feature':
            pose=dict(closeup(team),aspect=1.6,view=11,series='track')
            cam=scene.camera
            reframe(pose,cam,o.width)
            cam.name='Atelier • '+code+' • detail'
            cam.data.dof.use_dof=True
            cam.data.dof.focus_distance=9.
            cam.data.dof.aperture_fstop=24.
    if scene.get('Atelier series')!='track' or scene['Atelier model'].replace(' ','-')!=code:
        raise ValueError(f'Model mismatch: {code}')
    if bool(scene['Atelier circuit'])!=(view not in PAINTS):
        raise ValueError('Incorrect paint state')
    scene['Atelier view']=view
    scene['Atelier team']=team
    if view=='survey' and not getattr(o,'basis',False):
        from track_test_surface import install as stage
        study=stage(scene,CARS[code],view)
        if study:scene['Course study']=json.dumps(study,sort_keys=True)
        if code=='W17':nose_transfer(scene)
    if code=='W17' and view=='cockpit':
        import track_seat
        scene['Cockpit finish faces']=track_seat.apply(scene)
    scene['Atelier unit']='metre'
    scene['Source model SHA-256']=digest(o.car)
    scene.unit_settings.system='METRIC'
    scene.unit_settings.length_unit='MILLIMETERS'
    scene.unit_settings.scale_length=1.
    if o.device not in ('AUTO','CPU') and scene.cycles.device!='GPU':
        raise RuntimeError('Requested GPU backend is unavailable')
    if code=='W17' and view in ('front','cockpit'):
        from track_bench import headlight,deck
        (headlight if view=='front' else deck)(scene)
    if o.models.name=='Forebody' and 'ATELIER_SWATCH' not in os.environ:
        from forebody_gallery import calibrate
        treatment='stock'
        if code=='W17':treatment='polar' if view=='cockpit' else 'glaze'
        if code=='RB22':treatment='twill'
        calibrate(scene,code,view,trial=treatment)
    return scene


def inventory(scene):
    unlinked=[p.name for p in bpy.data.images if p.users and p.source=='FILE' and not p.packed_file]
    if unlinked:raise ValueError(f'Missing packed assets: {unlinked}')
    meshes=[ob for ob in scene.objects if ob.type=='MESH']
    pose=scene.camera.data
    layers=sorted(p.name for p in bpy.data.images if p.source=='FILE' and p.packed_file)
    return dict(scene=scene['Atelier view'],code=scene['Atelier model'],team=scene['Atelier team'],
                blender=bpy.app.version_string,glb=scene['Source model SHA-256'],images=layers,
                renderDevice=scene.cycles.device,samples=scene.cycles.samples,
                resolution=[scene.render.resolution_x,scene.render.resolution_y],
                triangles=sum(len(m.data.loop_triangles) for m in meshes),objects=len(meshes),
                lamps=sum(o.type=='LIGHT' for o in scene.objects),
                lensMm=pose.lens if pose.type=='PERSP' else None,
                orthoMetres=pose.ortho_scale if pose.type=='ORTHO' else None,
                registration=scene.camera.get('Camera residual at 768px'),
                steeringDeg=scene.get('Estimated steering'),
                frontRestPx=scene.get('Front tyres before'),frontPosedPx=scene.get('Front tyres posed'),
                camera=list(scene.camera.location),rotation=list(scene.camera.rotation_euler))


def pack(scene,path):
    # Blender packs the original source path separately from the image
    # datablock. Keep both relative, including header metadata.
    from portable_paths import local_images
    local_images()
    for m in bpy.data.materials:
        if m.node_tree and m.users:arrange(m.node_tree)
    arrange(scene.world.node_tree)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                region=area.spaces.active
                region.region_3d.view_perspective='CAMERA'
                region.overlay.show_overlays=False
                region.shading.color_type='MATERIAL'
    scene.render.filepath='//'+path.stem+'.png'
    bpy.context.preferences.filepaths.save_version=0
    bpy.context.preferences.filepaths.file_preview_type='NONE'
    if scene['Atelier view']=='hero' and path.stem.endswith('-hero'):
        from track_test_tyres import survey_wheels
        survey_wheels(scene,CARS[scene['Atelier model'].replace(' ','-')],attributes_only=True)
    record=share(scene,path)
    if scene['Atelier view']=='profile':
        from track_test_tyres import check_wheel_fields
        check_wheel_fields(scene,CARS[scene['Atelier model'].replace(' ','-')])
    from track_library import save_staged
    save_staged(path)
    return record


def photograph(o,code,view):
    key=code+'-'+view
    record=o.out/(key+'.json')
    png=o.out/(key+'.png')
    edit=o.out/(key+'.blend')
    save=view in o.save
    from track_compounds import spec
    plan=spec(CARS[code].id,view)
    from track_session_print import edition
    finish=edition(CARS[code].id,view)
    from track_r26_kit import spec as sidebox
    configuration=sidebox(code,view)
    from track_amr_kit import spec as vents
    from track_test_lacquer import spec as lacquer
    bank=vents(code,view)
    treatment=lacquer(code,view)
    from track_test_surface import spec as course
    plan_stamp=course(code,view) if not getattr(o,'basis',False) else None
    transfer=digest(Path(__file__)) if key=='W17-survey' and plan_stamp else None
    if view=='angle':
        from track_reflector import RETURNS,fixture_readback
        from track_shutter import REVISION,check,EXPOSURES
        outdoor=RETURNS[CARS[code].id]
        speed,shutter=EXPOSURES[CARS[code].id]
    if view=='survey':
        from track_daylight import controls
        light=controls(CARS[code].id)
    if o.resume and record.is_file() and png.is_file():
        receipt=json.loads(record.read_text(encoding='utf8'))
        if (receipt.get('png')==digest(png) and receipt.get('glb')==digest(o.models/(code+'.glb'))
            and receipt.get('equipment',{}).get('plan')==plan
            and receipt.get('finish')==finish
            and receipt.get('sidebox')==configuration
            and receipt.get('vents')==bank and receipt.get('laminate')==treatment
            and receipt.get('course')==plan_stamp and receipt.get('noseTransfer')==transfer
            and (view!='survey' or receipt.get('illumination')==light)
            and (view!='angle' or (receipt.get('outdoor')==outdoor and
                 receipt.get('motion',{}).get('revision')==REVISION and
                 receipt['motion']['speedMPS']==speed and receipt['motion']['seconds']==1./shutter))
            and (key not in ('W17-front','W17-cockpit') or
                 (receipt.get('bench')==digest(here/'track_bench.py') and receipt.get('softboxes')))
            and (key!='W17-cockpit' or receipt.get('seat')==digest(here/'track_seat.py'))
            and receipt['resolution'][0]==o.width and receipt['samples']==o.samples
            and (not save or edit.is_file() and receipt.get('blend')==digest(edit)
                and current_library(edit,receipt))):
            print('Current',key,flush=True)
            return
    start=time.monotonic()
    print('Preparing',key,flush=True)
    scene=setup(o,code,view)
    row=inventory(scene)
    if o.models.name=='Forebody':
        row.update(gallery=digest(here/'forebody_gallery.py'),treatment=scene['Forebody light'])
    if configuration:
        row['sidebox']=configuration
        row['fitted']=json.loads(scene['Sidebox fit'])
    if bank:
        row['vents']=bank
        row['installedVents']=json.loads(scene['Vents fit'])
    if treatment:
        if scene['Applied finish']!=treatment['treatment']:raise ValueError('Laminate not applied')
        row['laminate']=treatment
    if transfer:row['noseTransfer']=transfer
    if plan_stamp:
        report=json.loads(scene['Course study'])
        if 'pose' in report:row['surveyPose']=report.pop('pose')
        if report!=plan_stamp:raise ValueError('Surface configuration changed during setup')
        row['course']=report
    if finish:
        row['finish']=json.loads(scene['Session finish'])
        if row['finish']!=finish:raise ValueError('Session film changed during setup')
    if plan:
        gear=json.loads(scene['Test configuration'])
        if gear['plan']!=plan:raise ValueError('Equipment changed during setup')
        row['equipment']=gear
    if key in ('W17-front','W17-cockpit'):
        from track_bench import inspect
        row.update(bench=digest(here/'track_bench.py'),softboxes=inspect(scene))
    if key=='W17-cockpit':
        row.update(seat=digest(here/'track_seat.py'),seatFaces=scene['Cockpit finish faces'])
    if view=='angle':
        row['motion']=check(scene,CARS[code])
        row.update(outdoor=outdoor,fixtures=fixture_readback(scene),exposure=scene.view_settings.exposure,
                   viewTransform=scene.view_settings.view_transform,look=scene.view_settings.look)
    if view=='survey':
        row.update(illumination=light,exposure=scene.view_settings.exposure,
                   viewTransform=scene.view_settings.view_transform,look=scene.view_settings.look)
    if save:
        row['library']=pack(scene,edit)
        row['blend']=digest(edit)
    if not o.no_render:
        scene.render.filepath=str(png)
        print('Exposing',key,row['resolution'],flush=True)
        bpy.ops.render.render(write_still=True)
        row['png']=digest(png)
    row['seconds']=round(time.monotonic()-start,3)
    record.write_text(json.dumps(row,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('Complete',key,row['seconds'],'s',flush=True)


def arguments(*,profiles=False):
    parser=argparse.ArgumentParser(description=__doc__)
    if profiles:
        parser.add_argument('--trial-lights',type=Path,help='Measured returns for --proof-only evaluation')
        parser.add_argument('--proof-only',action='store_true',
                            help='Render profile PNGs and receipts without saving packed Blender projects')
    parser.add_argument('models',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--road',type=Path)
    parser.add_argument('--hdri',type=Path,required=True)
    parser.add_argument('--cars',nargs='+',choices=list(CARS),default=list(CARS))
    parser.add_argument('--views',nargs='+',choices=VIEWS,default=SCENES)
    parser.add_argument('--save',nargs='+',choices=VIEWS,default=[])
    parser.add_argument('--width',type=int,default=2400)
    parser.add_argument('--samples',type=int,default=108)
    parser.add_argument('--threads',type=int,default=6)
    parser.add_argument('--device',choices=['AUTO','CPU','CUDA','OPTIX','HIP','METAL'],default='CPU')
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--no-render',action='store_true')
    arg=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:]
    o=parser.parse_args(arg)
    if o.width%16:parser.error('Use a width divisible by 16 for exact 16:9 and 16:10 framing')
    if 'angle' in o.views or 'survey' in o.views:
        if o.road is None:parser.error('A calibrated shot requires --road')
        o.road=o.road.resolve()
        check_road(o.road)
    o.out=o.out.resolve()
    o.out.mkdir(parents=True,exist_ok=True)
    o.hdri=o.hdri.resolve()
    o.models=o.models.resolve()
    o.exposure=-1.7
    o.format='PNG'
    o.season=False
    o.no_haze=False
    o.microfinish=True
    return o


if __name__=='__main__':
    options=arguments()
    for car in options.cars:
        for view in options.views:
            photograph(options,car,view)
