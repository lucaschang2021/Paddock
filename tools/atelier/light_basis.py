"""Measure individual physical fixtures with Cycles light groups.

Use Blender --python tools/atelier/light_basis.py with track_studio arguments
and --views front cockpit, --profiles for side cameras, or --views angle / survey
with exactly one --cars code. EXRs are scene linear diagnostics. The fitted
powers are applied to real area lights before rendering the final photographs.
"""
from pathlib import Path
import json
import re
import sys

import bpy

HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))
from track_studio import setup,arguments


def group_name(light):
    return re.sub(r'\.\d{3}$','',light.name).split(' • ')[0]


def take(o,key):
    record(o,key,setup(o,'W17',key))


def record(o,key,scene):
    view=scene.view_layers[0]
    groups={}
    for ob in scene.objects:
        if ob.type!='LIGHT':continue
        group=group_name(ob)
        shade=groups.setdefault(group,dict(id='L%02d'%len(groups),power=0.,objects=[]))
        if not shade['objects']:view.lightgroups.add(name=shade['id'])
        ob.lightgroup=shade['id']
        shade['power']+=ob.data.energy
        shade['objects'].append(ob.name)
    view.lightgroups.add(name='World')
    scene.world.lightgroup='World'
    print('Groups',key,' '.join(groups),flush=True)
    cycles=scene.cycles
    cycles.use_denoising=False
    cycles.use_adaptive_sampling=False
    cfg=scene.render
    cfg.use_compositing=False
    if hasattr(cfg.image_settings,'media_type'):
        cfg.image_settings.media_type='MULTI_LAYER_IMAGE'
        assert 'EXR' in cfg.image_settings.file_format
    else:
        cfg.image_settings.file_format='OPEN_EXR_MULTILAYER'
    cfg.image_settings.color_mode='RGBA'
    cfg.image_settings.color_depth='32'
    cfg.image_settings.exr_codec='ZIP'
    cfg.filepath=str(o.out/(key+'.exr'))
    metadata=dict(groups=groups,ev=scene.view_settings.exposure,look=scene.view_settings.look,
                  samples=o.samples,width=cfg.resolution_x,height=cfg.resolution_y,
                  model=scene['Source model SHA-256'],blender=bpy.app.version_string)
    if o.views==['survey']:
        metadata.update(code=o.cars[0],view='survey')
        if o.return_study:
            from track_daylight import controls
            team=scene['Atelier team']
            plan=controls(team)
            metadata.update(geometry=team,controls=plan,equipment=json.loads(scene['Test configuration']),
                            coefficients=[plan[k]for k in ('sun','sky','scatter','gap','rail','high')])
    if key=='Road':
        metadata['viewTransform']=scene.view_settings.view_transform
        metadata.update(code=o.cars[0],view='angle')
        if 'Outdoor returns' in scene:
            metadata.update(installed=json.loads(scene['Outdoor returns']))
    (o.out/(key+'.json')).write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf8')
    bpy.ops.render.render(write_still=True)


if __name__=='__main__':
    installed='--installed-angle' in sys.argv
    if installed:sys.argv.remove('--installed-angle')
    profiles='--profiles' in sys.argv
    if profiles:sys.argv.remove('--profiles')
    study='--return-study' in sys.argv
    if study:sys.argv.remove('--return-study')
    opts=arguments()
    opts.return_study=study
    if installed and (profiles or opts.views!=['angle'] or opts.save):
        raise ValueError('--installed-angle requires one road camera and no --save')
    if study and (profiles or opts.views!=['survey']):raise ValueError('Pass --views survey for this study')
    if profiles:
        if not opts.road or opts.width%24:
            raise ValueError('Pass the road data and a width divisible by 48')
        from track_profiles import prepare
        opts.basis=True
        for key in opts.cars:
            record(opts,key,prepare(opts,key))
    elif opts.views==['survey']:
        if len(opts.cars)!=1:raise ValueError('Measure one support camera at a time')
        opts.basis=True
        car=opts.cars[0]
        record(opts,car,setup(opts,car,'survey'))
    elif opts.views==['angle']:
        if len(opts.cars)!=1:raise ValueError('Measure one road car at a time')
        opts.basis=not installed
        record(opts,'Road',setup(opts,opts.cars[0],'angle'))
    else:
        for key in opts.views:
            if key not in ('front','cockpit'):raise ValueError(key)
            take(opts,key)
