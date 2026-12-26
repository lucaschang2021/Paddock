"""Expose a moving side elevation at each surveyed Bahrain camera.

Run with Blender 5.2 and track_studio arguments, using the Profiles output
folder. The same lens and local axes serve both the numeric fit and the image.
All geometry moves in a co-translating camera frame. Shutter times, velocity,
surface paint stations and sun angles are photographic estimates.
"""
import json
import math
from pathlib import Path
import sys
import time

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix,Vector
import numpy as np

HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))
from track_projection import side_lens
from track_library import current_library
from profile_return import recipe,spectrum
from track_studio import (CARS,arguments,configure,digest,vehicle,apply,finish,fit,
                          inventory,lens_response,pack)
from track_road import Set,asphalt,environment,pigment
from track_weather import sky_only
from photography import camera,fixture,node,wire,noise,tinted,remap
from microfinish import vec

STUDIES={p['id']:p for p in json.loads((HERE/'bahrain.json').read_text())['studies']}
SOURCE='https://f1newsjp.com/F1%E3%83%9E%E3%82%B7%E3%83%B3/41535828.html'


def sight(scene,car):
    item=STUDIES[car.id]
    uv,origin,back,k=side_lens(car,item)
    width,height=item['frame']
    centre=uv.T@((np.array(item['frame'])*.5-origin)/k**2)
    def conv(p):
        return Vector((p[0],-p[2],p[1]))
    cam=camera('side')
    cam.name='Bahrain • '+car.code
    cam.location=conv(centre)*.001+conv(back)*72.
    cam.rotation_euler=Matrix((conv(uv[0]/k),conv(-uv[1]/k),conv(back))).transposed().to_euler()
    optics=cam.data
    optics.type='ORTHO'
    optics.ortho_scale=width*.001/k
    optics.sensor_fit='HORIZONTAL'
    optics.clip_end=410.
    optics.dof.use_dof=False
    scene.render.resolution_y=round(scene.render.resolution_x*height/width)
    bpy.context.view_layer.update()
    probes=np.array([(x,y,z) for x in (-2670,car.front,75,1745,2300)
                     for y in (0,400,980) for z in (-932,0,932)],float)
    expected=probes@uv.T+origin
    raw=np.array([tuple(world_to_camera_view(scene,cam,conv(p)*.001)) for p in probes])
    projected=(raw[:,:2]-[0,1])*[width,-height]
    err=float(np.max(np.linalg.norm(projected-expected,axis=1)))
    if err>.03:raise ValueError(f'Camera drift on {car.code}: {err:.5f} px')
    cam['Camera residual at 1200px']=err
    cam['Reference']=SOURCE
    cam['Contact sheet']=item['plate']
    cam['Row']=item['row']
    print('Measured side view',car.code,round(err,6),'px',flush=True)
    return uv,origin


# Survey of coloured bands at the centre of the crop, from the far
# side in. The road is horizontal, including the distant painted areas.
RUNOFF={
    'redbull': ((25,'deep'),(77,'sky'),(150,'gulf'),(211,'aqua')),
    'mercedes': ((43,'deep'),(83,'sky'),(153,'gulf'),(216,'aqua')),
    'mclaren': ((34,'aqua'),(190,'deep'),(195,'sky')),
    'haas': ((27,'deep'),(76,'sky'),(149,'gulf'),(202,'aqua')),
    'ferrari': ((76,'sky'),(145,'gulf'),(208,'aqua')),
    'cadillac': ((29,'aqua'),(170,'deep'),(175,'white')),
    'rb': ((50,'sky'),(129,'gulf'),(174,'aqua')),
    'aston_martin': ((44,'aqua'),(165,'deep'),(170,'white')),
    'williams': ((34,'sand'),(40,'streak'),(166,'sand'),(174,'red'),(181,'white')),
    'audi': ((60,'sky'),(129,'gulf'),(179,'aqua')),
    'alpine': ((63,'sky'),(136,'gulf'),(185,'aqua'))
}
TINT={
    'deep':(.021,.159,.46),'sky':(.021,.393,.87),'gulf':(.003,.214,.269),
    'aqua':(.005,.578,.612),'sand':(.467,.279,.136),'streak':(.186,.134,.091),
    'white':(.779,.781,.754),'red':(.764,.011,.022),'apron':(.791,.593,.337)
}
# HDR rotation, sky power, sun, fill card, exposure, speed, shutter reciprocal.
DAY={
    'mercedes':(-126.,1.27,7.97,332.,-1.75,55.,171),
    'redbull':(-113.,1.32,8.13,339.,-1.63,54.,154),
    'mclaren':(-164.,1.4,8.27,381.,-1.51,57.,147),
    'haas':(-131.,1.26,7.61,452.,-1.29,52.,166),
    'ferrari':(-119.,1.29,7.73,312.,-1.71,54.,149),
    'cadillac':(-151.,1.31,8.13,312.,-1.56,61.,173),
    'rb':(-125.,1.37,7.44,461.,-1.39,57.,166),
    'aston_martin':(-171.,1.41,8.41,369.,-1.63,58.,148),
    'williams':(-102.,1.17,8.61,373.,-1.67,52.,234),
    'audi':(-111.,1.28,8.44,347.,-1.58,58.,164),
    'alpine':(-118.,1.27,8.21,414.,-1.33,53.,158)
}


def paint(name):
    key='Bahrain • '+name
    cached=bpy.data.materials.get(key)
    if cached:return cached
    m=pigment(key,TINT[name]+(1.,))
    t=m.node_tree
    b=t.nodes.get('Principled BSDF')
    pos=node(t,'TexCoord').outputs['Object']
    long=vec(t,'MULTIPLY',pos,(.094,2.96,1.))
    rub=noise(t,long,1.12,3.32,.571)
    wire(t,b,'Base Color',tinted(t,TINT[name]+(1.,),remap(t,rub,.53,1.37)))
    wire(t,b,'Specular IOR Level',.112)
    wire(t,b,'Roughness',remap(t,rub,.571,.877))
    return m


def dressing(scene,root,team,uv,origin):
    x,down,dy=uv[1]*[1000.,1000.,-1000.]
    stage=Set(scene,'Sakhir • '+team)
    road=stage.stretch(asphalt(root,'ferrari'),False)
    road.location.z=-.0021
    cuts=RUNOFF[team]
    def strip(y0,y1,c,z=.001,x0=-39.,x1=39.):
        return stage.ribbon('Run-off • '+c,paint(c),lambda t:0.,x0,x1,y0,y1,z,z)
    start=-106.
    for row,colour in cuts:
        end=(row-origin[1]-.001*down)/dy
        strip(start,end,colour)
        start=end
    # Inner edge, radial depth, centre pixel of a red block, length.
    # The long lens magnifies small changes to the point at which
    # the driver runs close to the painted shoulder.
    kerbs={
        'mercedes':(1.38,.592,586,2.52),'ferrari':(1.49,1.07,346,2.19),
        'mclaren':(1.31,1.52,478,2.23),'redbull':(1.52,.941,329,2.32),
        'aston_martin':(1.14,1.87,146,2.46),'alpine':(1.46,1.22,529,2.33),
        'rb':(1.31,1.24,977,2.41),'haas':(1.59,.991,977,2.26),
        'audi':(1.16,1.411,671,2.27),'cadillac':(2.09,1.47,615,2.32)
    }
    if team!='williams':
        line,span,midpoint,length=kerbs[team]
        strip(line-.082,line,'white')
        strip(line+span,28.,'apron')
        centre=(midpoint-origin[0]+uv[0,2]*1000*(line+.5*span))/(1000*uv[0,0])
        for i in range(-13,14):
            x0=length*(i-.5)+centre
            colour='white' if i%2 else 'red'
            stage.ribbon('Kerb • '+colour,paint(colour),lambda t:0.,x0,x0+length,
                         line,line+span,.0012,.007)
    return stage


def light(scene,root,team):
    rot,sky,sun,fill,ev,_,_=DAY[team]
    environment(scene,root,'curve_afternoon',rot+207.,sky*1.468)
    sky_only(scene,(.624,.797,1.119),3.06)
    scene.view_settings.exposure=ev
    sol=bpy.data.lights.new('Sakhir • sun','SUN')
    sol.angle=math.radians(.58)
    sol.energy=1.61*sun
    sol.color=(1.,.958,.918)
    ob=bpy.data.objects.new(sol.name,sol)
    scene.collection.objects.link(ob)
    ob.location=(-2.12,-4.83,6.15) if team!='williams' else (-4.87,-1.912,5.11)
    ob.rotation_euler=(-ob.location).to_track_quat('-Z','Y').to_euler()
    fixture('Pit wall • diffuse return',(1.31,5.01,2.6),(.18,0.,.29),
            (8.33,2.81),fill*.809,(.586,.761,1.),along=(1.,0.,0.))
    # Long, low reflections from the pit buildings and the far shoulder
    # are distinct from the upper hemisphere. They move with the surface
    # normal. Avoid additional direct suns in this long-lens view.
    fixture('Apron return',(-.33,6.5,.79),(.16,0.,.5),
            (9.77,1.92),fill*.164,(.76,.803,.998),along=(1.,0.,0.))
    fixture('Grandstand',(-2.26,4.79,4.18),(-.16,.2,.43),
            (8.04,.65),fill*.421,(.569,.784,1.),along=(1.,0.,0.))
    fixture('Limestone',(5.77,-.68,3.26),(-.16,.0,.56),
            (1.31,4.81),fill*.683,(1.,.94,.84),along=(0.,1.,0.))
    fixture('Cloud line',(-2.12,-4.63,2.73),(-.16,.0,.53),
            (6.42,1.824),fill*.91,(.738,.933,1.),along=(1.,0.,0.))
    if team!='williams':
        fixture('Kerb return',(-1.46,2.279,.061),(-.34,.8,.47),
                (3.27,.226),fill*.056,(1.,.112,.088),along=(1.,0.,0.))
    fixture('Sunlit sky',(-1.623,-5.33,1.814),(-1.27,.02,.491),
            (4.191,.702),fill*1.18,(.759,.842,.996),along=(1.,0.,0.))
    fixture('Blue wall',(-2.41,3.581,1.62),(-1.53,.271,.48),
            (3.71,.714),fill*.272,(.579,.783,1.),along=(1.,0.,0.))
    fixture('Sky strip',(.64,2.384,5.073),(.1,.39,.614),
            (7.21,.317),fill*.716,(.629,.812,1.),along=(1.,0.,0.))
    fixture('Distant shed',(6.92,1.592,.93),(.1,.32,.471),
            (.81,2.317),fill*.644,(.798,.831,.964),along=(0.,1.,0.))
    fixture('Pit apron',(-5.436,2.93,.362),(-.2,.0,.542),
            (2.44,.336),fill*.214,(1.,.945,.988),along=(0.,1.,0.))


# Independent exposure tests with light_basis.py and profile_solver.py.
# Each column scales an entire physical emitter, including its specular
# trace. The sky column affects the incident radiance before all bounces.
RETURN_NAMES=('Sakhir','Pit wall','Apron return','Grandstand','Limestone','Cloud line',
              'Kerb return','Sunlit sky','Blue wall','Sky strip','Distant shed','Pit apron','World')
GAINS={
    'W17':(1.1246,0.498,0.05,0.2301,0.321,1.0657,0.175,4.4329,3.16,0.197,0.1547,0.4842,1.0005),
    'AMR26':(0.6668,0.148,0.1148,0.6711,0.418,0.209,0.135,0.224,2.43,0.2578,0.1699,0.5275,0.6968),
    'R26':(0.764,0.093,0.071,0.3046,0.6773,0.2987,0.24,0.4469,0.1057,0.1329,4.4383,0.052,0.533),
    'SF-26':(0.7116,0.6455,0.5856,0.1298,0.1031,0.2214,0.2641,0.0873,0.8806,0.0474,0.5358,4.4382,0.409),
    'MCL40':(1.0728,0.8372,0.1063,0.3479,0.6857,0.1875,0.125,0.1744,0.0609,0.2126,4.4383,0.1083,0.4116),
    'RB22':(0.9251,0.0829,0.127,0.3881,2.8548,0.4592,0.2454,1.0238,1.9406,0.6847,1.2576,0.2101,0.4432),
    'A526':(0.9418,0.0968,0.171,0.091,3.5881,0.2573,0.125,0.2116,0.5084,0.0504,0.1871,0.4639,0.4192),
    'FW48':(0.8924,0.4354,0.1038,0.2324,2.132,3.632,0,2.811,2.8597,0.0474,0.2166,1.349,0.4096),
    'VCARB-03':(1.061,0.0496,0.0201,0.5789,0.4734,2.109,0.125,2.138,0.0193,0.7537,0.2577,1.882,0.409),
    'VF-26':(0.8434,0.3588,0.0528,0.1742,0.0719,2.2651,0.125,0.3043,0.0399,0.3827,2.2515,0.0529,0.4095),
    'MAC-26':(1.0034,0.2065,0.1128,2.451,0.2828,2.2187,0.1563,4.4383,1.1633,0.0633,0.2236,0.7704,0.6309),
}


def calibrate(scene,code,custom=None):
    if code not in GAINS:raise ValueError('Unknown lighting setup '+code)
    powers=dict(zip(RETURN_NAMES,GAINS[code],strict=True))
    if custom:
        for name,gain in zip(RETURN_NAMES,custom['power'],strict=True):powers[name]*=gain
    for obj in scene.objects:
        if obj.type=='LIGHT':
            name=obj.name.split(' • ')[0]
            obj.data.energy*=powers[name]
            spectrum(obj.data,name,custom)
    sky=scene.world.node_tree.nodes.get('Background')
    sky.inputs['Strength'].default_value*=powers['World']


def prepare(o,code):
    car=CARS[code]
    source=o.models/(code+'.glb')
    sha=digest(source)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    configure(o)
    scene=bpy.context.scene
    vehicle(source,False,None)
    if (scene.get('Atelier series')!='track' or scene['Atelier model']!=car.code
        or not scene['Atelier circuit']):raise ValueError('Incorrect model or paint')
    if o.device not in ('AUTO','CPU') and scene.cycles.device!='GPU':
        raise RuntimeError('Requested GPU backend is unavailable')
    scene['Atelier view']='profile'
    scene['Atelier team']=car.id
    scene['Atelier unit']='metre'
    scene['Source model SHA-256']=sha
    scene.unit_settings.system='METRIC'
    scene.unit_settings.length_unit='MILLIMETERS'
    apply(scene)
    finish(scene)
    fit(scene,code)
    from track_test_tyres import survey_wheels
    survey_wheels(scene,car)
    uv,origin=sight(scene,car)
    light(scene,o.road,car.id)
    if not getattr(o,'basis',False):calibrate(scene,code,recipe(code,sha,getattr(o,'trial_lights',None),RETURN_NAMES))
    stage=dressing(scene,o.road,car.id,uv,origin)
    from track_shutter import pan
    pan(scene,car,stage.group,*DAY[car.id][-2:])
    lens_response(scene,False)
    from track_telephoto import optics
    optics(scene,car.id)
    return scene


def shoot(o,code):
    car=CARS[code]
    key=o.out/code
    record=Path(str(key)+'.json')
    png=Path(str(key)+'.png')
    edit=Path(str(key)+'.blend')
    source=o.models/(code+'.glb')
    sha=digest(source)
    custom=recipe(code,sha,o.trial_lights,RETURN_NAMES)
    if o.resume and record.exists() and (o.proof_only or edit.exists()) and png.exists():
        row=json.loads(record.read_text(encoding='utf8'))
        from track_shutter import REVISION
        if (row.get('motion',{}).get('revision')==REVISION and row.get('daylight')==custom and row['resolution'][0]==o.width and row['samples']==o.samples
            and row['glb']==sha and (o.proof_only or row.get('blend')==digest(edit) and current_library(edit,row))
            and row.get('png')==digest(png)):
            print('Current',code,flush=True)
            return
    start=time.monotonic()
    print('Preparing profile',code,flush=True)
    scene=prepare(o,code)
    from track_shutter import check
    row=inventory(scene)
    row['motion']=check(scene,car)
    if custom:row['daylight']=custom
    row.update(registration=scene.camera['Camera residual at 1200px'],survey=STUDIES[car.id]['frame'],
               speedMetresPerSecond=scene['Tracking speed m/s'],exposureSeconds=scene['Exposure seconds'],
               plate=scene.camera['Contact sheet'],row=scene.camera['Row'],reference=SOURCE)
    if not o.proof_only:
        row['library']=pack(scene,edit)
        row['blend']=digest(edit)
    if not o.no_render:
        scene.render.filepath=str(png)
        print('Exposing',code,row['resolution'],flush=True)
        bpy.ops.render.render(write_still=True)
        row['png']=digest(png)
    row['seconds']=round(time.monotonic()-start,3)
    record.write_text(json.dumps(row,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('Complete',code,row['seconds'],'s',flush=True)


def report(o):
    profiles=[]
    for code in CARS:
        path=o.out/(code+'.json')
        if not path.is_file():return
        row=json.loads(path.read_text(encoding='utf8'))
        car=CARS[code]
        y=STUDIES[car.id]['frame'][1]
        if (row.get('scene')!='profile' or row['team']!=car.id or row['code']!=car.code
            or row['glb']!=digest(o.models/(code+'.glb')) or row['registration']>.03
            or row['resolution']!=[o.width,round(o.width*y/1200)]
            or row.get('png')!=digest(o.out/(code+'.png'))
            or row.get('blend')!=digest(o.out/(code+'.blend'))):
            raise ValueError('Profile no longer matches '+code)
        profiles.append(row)
    folder=o.out.parent/'Checks'
    folder.mkdir(exist_ok=True)
    summary=dict(profiles=profiles,model='Orthographic side fit, pixels in the original reference crop',
                 samplesPerView=45,maxResidualPx=max(r['registration'] for r in profiles))
    (folder/'Profiles.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':
    opts=arguments(profiles=True)
    if opts.trial_lights and not opts.proof_only:raise ValueError('Unpublished lighting must use --proof-only')
    if opts.proof_only and (opts.no_render or opts.out.name.casefold()=='profiles'
            or any((opts.out/(code+'.blend')).exists() for code in opts.cars)):
        raise ValueError('Use a separate proof directory without projects for --proof-only')
    if not opts.road or opts.width%24:
        raise ValueError('Specify --road and a width divisible by both 16 and 24')
    for key in opts.cars:shoot(opts,key)
    if not opts.proof_only and not opts.no_render and (len(opts.cars)==len(CARS) or opts.out.name=='Profiles'):
        report(opts)
