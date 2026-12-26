"""Practical lighting and set dressing for the measured track cameras."""
import math

import bpy
from mathutils import Vector

from photography import arithmetic as op, fixture, material, node, noise, remap, split, tinted, wire
from microfinish import linked,ramp,vec
from track_finish import blend,relief

def sky_only(scene,temperature,limit=3.1):
    # A single solar shadow. The road HDRI already contains a compact
    # disc exceeding 100,000 in scene-linear units. Keep the sky, clouds
    # and track horizon but let the separately aimed Sun supply the disc.
    # The limit is applied to incoming world radiance before ray tracing.
    t=scene.world.node_tree
    bg=t.nodes.get('Background')
    sky=linked(bg,'Color')
    dome=vec(t,'MINIMUM',sky,(limit,limit,limit))
    tint=vec(t,'MULTIPLY',dome,temperature)
    wire(t,bg,'Color',tint)
    scene.world['Direct sun']='Separate 0.58 degree Sun light'
    scene.world['Radiance ceiling']=limit


def bounce(scene,team):
    # Broad fill represents pit fascia, concrete paddock and sky near the
    # lens. The fixtures are reflected in the coat, but have soft edges
    # on rubber. No colour or luminance is sampled from the reference.
    height,power,temp,ev={
        'mercedes': (3.1,697,(.535,.714,1.),.058),
        'ferrari': (4.86,567,(.823,.923,1.),.711),
        'mclaren': (4.39,894,(.933,.966,1.),.194),
        'redbull': (4.2,859,(.878,.936,1.),.529),
        'aston_martin': (3.96,961,(.862,.967,1.),.366),
        'alpine': (5.61,711,(.846,.916,1.),.113),
        'williams': (4.97,639,(.579,.779,1.),.117),
        'rb': (4.74,1106,(1.,.938,.882),.707),
        'haas': (4.24,622,(.814,.837,1.),-.134),
        'audi': (4.78,303,(.864,.928,1.),.141),
        'cadillac': (4.57,827,(1.,.987,.955),.505)
    }[team]
    scene.view_settings.exposure+=ev
    scene.view_settings.look='AgX - Medium High Contrast'
    fixture('Concrete return',(-5.38,-1.69,height),(-.84,0,.54),
            (7.76,3.73),power,temp,along=(0.,1.,0.))
    if team in ('mercedes','mclaren','williams','haas','alpine'):
        fixture('Overcast • strip',(-2.2,4.92,2.81),(-.6,0.,.63),
                (7.34,2.67),power*.607,temp,along=(1.,0.,0.))
    if team in ('mercedes','mclaren','williams','audi','haas'):
        fixture('Paddock fill',(.149,-4.38,1.971),(-.13,0.,.44),
                (5.38,2.76),power*.627,temp,along=(1.,0.,0.))
    if team in ('redbull','aston_martin','rb','audi','cadillac','ferrari'):
        sun=bpy.data.lights.new('Late sun • cloud break','SUN')
        sun.angle=math.radians(1.46)
        sun.energy={'audi':7.98,'cadillac':10.2,'ferrari':9.81,
                    'redbull':5.86,'aston_martin':6.1,'rb':5.71}[team]
        sun.color=(1.,.907,.81)
        ob=bpy.data.objects.new(sun.name,sun)
        scene.collection.objects.link(ob)
        y=3.86 if team in ('audi','cadillac','rb') else -3.2
        ob.location={'ferrari':(-2.767,4.48,5.34),'audi':(-.87,6.86,5.91),
                     'cadillac':(-1.6,5.6,4.62),'rb':(-5.66,-1.2,4.3)}.get(team,(-2.62,y,4.86))
        ob.rotation_euler=(Vector((.2,.0,.33))-ob.location).to_track_quat('-Z','Y').to_euler()
    if team in ('mercedes','audi','aston_martin','redbull','cadillac'):
        # A narrow break in the grandstand returns a continuous line of
        # light to a shoulder that curves away from both the lens and sky.
        watts={'audi':794.,'mercedes':474.,'aston_martin':637.,'redbull':480.,'cadillac':689.}
        fixture('Upper shoulder • metal strip',(2.41,2.68,3.74),(-1.3,.2,.583),
                (3.48,.143),watts[team],(.897,.933,1.),along=(1.,0.,0.))
    if team=='audi':
        fixture('Long skyline',(4.63,-.472,2.86),(-.74,0.,.553),
                (.196,4.71),436.,(.962,.964,1.),along=(0.,1.,0.))
    if team in ('redbull','rb','aston_martin','mclaren','williams','cadillac','ferrari'):
        # Tall sections of pale grandstand face the nose at the exit.
        # They reflect in the convex upper wing spars and front corner
        # of the tub without lifting the black floor or wet shadows.
        fixture('Grandstand bounce',(-3.62,.28,5.36),(-2.23,0.,.266),
                (3.49,1.663),628.,(.911,.951,1.),along=(0.,1.,0.))
    if team=='alpine':
        fixture('Intermittent sun',(4.69,2.122,5.87),(-1.,0.,.37),
                (1.24,3.84),483.,(1.,.718,.922),along=(0.,1.,0.))


def emitter(name,rgb,power):
    m,t,b=material(name)
    wire(t,b,'Base Color',rgb)
    wire(t,b,'Emission Color',rgb)
    wire(t,b,'Emission Strength',power)
    return m


def wet_spray(stage):
    # One height field modulates a continuous, widening volume. The crests
    # start behind the wheels. A mist tail decays beyond the focus plane.
    m,t,b=material('Spray • droplets')
    t.nodes.remove(b)
    pos=node(t,'NewGeometry').outputs['Position']
    x,sy,z=split(t,pos)[:]
    y=op(t,'ABSOLUTE',sy)
    dx=ramp(t,x,-1.87,6.53,0.,1.)
    root=op(t,'ABSOLUTE',op(t,'SUBTRACT',y,.873))
    width=remap(t,dx,.104,2.52)
    peak=op(t,'DIVIDE',root,op(t,'MULTIPLY',width,1.23))
    stripe=ramp(t,peak,.22,1.72,1.,0.)
    high=op(t,'DIVIDE',z,remap(t,dx,.215,2.57))
    puffs=noise(t,vec(t,'MULTIPLY',pos,(.671,1.916,1.525)),1.61,5.12,.621)
    plume=ramp(t,op(t,'ADD',high,remap(t,puffs,-.94,.82)),.041,1.75,1.,0.)
    fade=op(t,'MULTIPLY',ramp(t,x,-1.77,-.85),ramp(t,x,10.71,13.682,1.,0.))
    wake=ramp(t,x,.467,3.11,.353,1.54)
    doors=op(t,'MULTIPLY',ramp(t,z,2.7,4.11,1.,0.),ramp(t,y,3.08,4.54,1.,0.))
    density=op(t,'MULTIPLY',stripe,plume)
    for weight in [wake,fade,doors,ramp(t,puffs,.164,.735,.118,2.053)]:
        density=op(t,'MULTIPLY',density,weight)
    haze=node(t,'VolumeScatter')
    wire(t,haze,'Color',(.803,.837,.961,1.))
    wire(t,haze,'Density',op(t,'MULTIPLY',density,1.264))
    wire(t,haze,'Anisotropy',.264)
    wire(t,next(n for n in t.nodes if n.type=='OUTPUT_MATERIAL'),'Volume',haze.outputs[0])
    m.cycles.volume_step_rate=.246
    stage.slab('Spray • wake',m,6.,0.,2.098,16.,9.3,4.259)
    film,ft,fb=material('Wet • ground mist')
    ft.nodes.remove(fb)
    z=split(ft,node(ft,'NewGeometry').outputs['Position'])[2]
    thin=node(ft,'VolumeScatter')
    wire(ft,thin,'Density',ramp(ft,z,0.,.394,.043,.0001))
    wire(ft,thin,'Color',(.624,.728,.998,1.))
    wire(ft,thin,'Anisotropy',.373)
    wire(ft,next(n for n in ft.nodes if n.type=='OUTPUT_MATERIAL'),'Volume',thin.outputs[0])
    stage.slab('Rain • surface veil',film,-6.16,0.,.221,7.19,6.21,.502)
    fixture('Rain • spray',(5.39,-.384,1.45),(1.99,.15,.644),
            (1.41,.83),865.,(.851,.869,1.),along=(0.,1.,0.))
    fixture('Rear rain lamp',(2.26,0.,.469),(5.,0.,.653),(.152,.079),34.,
            (1.,.008,.002),along=(0.,1.,0.))


def scuffed_rubber(material,team,kit=None):
    # Real asphalt deposits a light grey, powdery haze on a used slick
    # and rolls the softened shoulders into short circumferential streaks.
    # The stripes, small pickup and circumferential seams rotate with
    # the upright. The low-frequency variation survives the long lens.
    t=material.node_tree
    b=t.nodes.get('Principled BSDF')
    if b is None:return
    base=linked(b,'Base Color')
    mono=node(t,'RGBToBW')
    wire(t,mono,0,base)
    painted=ramp(t,mono.outputs[0],.057,.245)
    ink=team in ('aston_martin','redbull','mclaren')
    wet=team=='haas' and kit is None
    if kit is not None:
        from track_compounds import sidewall
        base=sidewall(t,base,kit)
    elif team in ('ferrari','audi','cadillac'):
        # Bare sidewalls on the February Bahrain test references.
        base=blend(t,painted,base,(.009,.011,.015,1.))
    elif ink or wet:
        hue=(.69,.006,.011,1.) if ink else (.028,.304,.067,1.)
        base=blend(t,painted,base,tinted(t,base,hue))
    else:
        base=blend(t,painted,base,tinted(t,base,(.743,.743,.743,1.)))
    pos=node(t,'TexCoord').outputs['Object']
    normal=node(t,'NewGeometry').outputs['Normal']
    side=op(t,'ABSOLUTE',split(t,normal)[1])
    contact=ramp(t,side,.146,.684,1.,0.)
    drag=vec(t,'MULTIPLY',pos,(.541,3.83,.484))
    rub=noise(t,drag,7.63,4.42,.712)
    fines=noise(t,drag,122.,3.11,.637)
    dust=op(t,'MULTIPLY',ramp(t,rub,.27,.77,.62,1.86),remap(t,fines,.329,1.54))
    dust=op(t,'ADD',dust,op(t,'MULTIPLY',ramp(t,fines,.628,.774),1.261))
    # Softened rubber sticks in larger clumps close to the shoulders.
    ball=node(t,'TexVoronoi',feature='F1',label='Marbles on the tread')
    wire(t,ball,'Vector',vec(t,'MULTIPLY',pos,(.904,1.6,.886)))
    wire(t,ball,'Scale',49.)
    speck=ramp(t,ball.outputs['Distance'],.064,.318,1.,0.)
    rip=op(t,'MULTIPLY',speck,ramp(t,rub,.414,.672,.06,.85))
    dust=op(t,'MULTIPLY',dust,remap(t,rip,1.,.293))
    incidence={'mercedes':.033,'ferrari':.00335,'mclaren':.015,'redbull':.00281,
               'aston_martin':.0045,'alpine':.0258,'williams':.0191,'rb':.0077,
               'haas':.00097,'audi':.00117,'cadillac':.0213}[team]
    if kit is not None:incidence=kit[2]
    lift=tinted(t,(.892,.932,1.,1.),op(t,'MULTIPLY',dust,incidence))
    loaded=vec(t,'ADD',base,lift)
    wire(t,b,'Base Color',blend(t,contact,base,loaded))
    spec={'mercedes':.406,'mclaren':.41,'alpine':.362,'williams':.356,
          'cadillac':.49,'rb':.28}.get(team,.118)
    if kit is not None:spec=kit[3]
    wire(t,b,'Specular IOR Level',op(t,'ADD',linked(b,'Specular IOR Level'),
                                  op(t,'MULTIPLY',contact,spec)))
    grooves=op(t,'MULTIPLY',contact,remap(t,rub,-.134,.104))
    wire(t,b,'Roughness',op(t,'ADD',linked(b,'Roughness'),grooves))
    wire(t,b,'Normal',relief(t,linked(b,'Normal'),rip,.00291,contact,'Track debris'))
    if wet:
        y=split(t,pos)[1]
        channel=op(t,'SINE',op(t,'MULTIPLY',y,math.tau/.0472))
        height=ramp(t,channel,-.797,-.372)
        wire(t,b,'Normal',relief(t,linked(b,'Normal'),height,.0041,contact,'Wet rib channels'))
        wire(t,b,'Coat IOR',1.333)
        wire(t,b,'Coat Weight',.179)
        wire(t,b,'Coat Roughness',.315)


def compound(team,view='angle'):
    from track_compounds import outfit
    kit=outfit(team,view)
    for m in bpy.data.materials:
        if m.name.startswith('Slick.') and m.users:scuffed_rubber(m,team,kit)
        if m.name=='Wheel lock' and team in ('ferrari','audi') and m.users:
            t=m.node_tree
            wire(t,t.nodes.get('Principled BSDF'),'Base Color',(.043,.047,.052,1.))


def pit_exit(stage,pigment):
    # The reference is shot out of the shaded garage towards a very bright
    # apron. Clamp overhead spill with real negative fill, then let the
    # daylight hit the sidewalls through the open sides. A fine scatter
    # above the concrete lifts the black point towards the cool sky.
    dark=pigment('Paddock canopy',(.011,.022,.047,1.),.84)
    stage.slab('Canopy • blue black',dark,-.56,.36,2.851,9.61,7.88,.058)
    panel=emitter('Pit exit • white apron',(.696,.866,1.,1.),19.46)
    stage.slab('Start of apron',panel,-6.33,.16,.0034,4.26,10.6,.0011)
    stage.slab('Pit exit • fascia',panel,9.41,0.,1.47,.06,30.,2.94)
    stage.slab('Pit apron',panel,9.41,0.,.0037,14.87,27.,.001)
    mist,t,b=material('Mild atmospheric scattering')
    t.nodes.remove(b)
    haze=node(t,'VolumeScatter')
    wire(t,haze,'Color',(.287,.523,1.,1.))
    wire(t,haze,'Density',.0061)
    wire(t,haze,'Anisotropy',.239)
    wire(t,next(n for n in t.nodes if n.type=='OUTPUT_MATERIAL'),'Volume',haze.outputs[0])
    stage.slab('Pit exit • morning veil',mist,-4.72,0.,1.043,11.47,5.68,2.1)
    fixture('Pit opening',(-2.209,-4.11,1.293),(-2.,0.,.3),
            (3.408,1.081),1222.,(.339,.656,1.))
    fixture('Pit wall return',(-2.04,4.32,.966),(-1.89,0.,.519),
            (3.71,.72),918.,(.461,.697,1.))


# Powers are unitless factors for whole light groups, never corrections
# applied to screen regions. Refit with light_basis.py and road_solver.py.
ROAD_POWERS={
    'mercedes':{'Concrete return':2.7865,'Overcast':0.8858,'Paddock fill':0.7693,'Upper shoulder':1.0029,'Pit opening':0.5653,'Pit wall return':0.6649,'World':0.4584},
    'ferrari':{'Concrete return':0.8715,'Late sun':0.5495,'Grandstand bounce':0.6711,'World':0.797},
    'mclaren':{'Concrete return':0.713,'Overcast':1.328,'Paddock fill':2.8782,'Grandstand bounce':0.9849,'Bay':2.8782,'World':0.6467},
    'redbull':{'Concrete return':1.1098,'Late sun':0.5684,'Upper shoulder':1.0042,'Grandstand bounce':1.5355,'World':0.6119},
    'aston_martin':{'Concrete return':0.8044,'Late sun':0.5559,'Upper shoulder':0.7735,'Grandstand bounce':0.7441,'World':1.1725},
    'alpine':{'Concrete return':2.3455,'Overcast':1.0863,'Intermittent sun':0.47,'World':0.9752},
    'williams':{'Concrete return':0.6584,'Overcast':0.9562,'Paddock fill':1.0154,'Grandstand bounce':0.6515,'World':1.2252},
    'rb':{'Concrete return':0.8408,'Late sun':0.5758,'Grandstand bounce':0.8258,'World':2.1815},
    'haas':{'Concrete return':1,'Overcast':1,'Paddock fill':1,'Rain':1,'Rear rain lamp':1,'World':1},
    'audi':{'Concrete return':1.5716,'Paddock fill':0.9669,'Late sun':0.9869,'Upper shoulder':0.3475,'Long skyline':2.4535,'World':1.0101},
    'cadillac':{'Concrete return':0.581,'Late sun':1.8212,'Upper shoulder':0.4653,'Grandstand bounce':0.6648,'World':2.1815},
}


def balance(scene,team):
    power=ROAD_POWERS.get(team)
    if power is None:return
    names={'World'}
    for ob in scene.objects:
        if ob.type!='LIGHT':continue
        key=ob.name.split(' • ')[0].split('.')[0]
        names.add(key)
        ob.data.energy*=power[key]
    if set(power)!=names:raise ValueError((team,'Road light groups',names))
    bg=scene.world.node_tree.nodes.get('Background')
    bg.inputs['Strength'].default_value*=power['World']
