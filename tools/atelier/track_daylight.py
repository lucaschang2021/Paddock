"""Other calibrated viewing directions on an uncluttered outdoor surface.

This second view is for visual inspection. It uses the stationary wheel
geometry, with removable instrumentation on selected tests. Other cars and motion
blur are excluded. Paint lines are geometry, so they affect the lighting of the body
and can be occluded by the wheels. Photographs are never used as textures.
"""
import math
import bpy
from mathutils import Vector

from photography import fixture
from track_road import (Set, environment, registration, pigment, asphalt,
                        WHITE, RED, GREEN)
from track_weather import sky_only, compound


# Relative asphalt albedo gain, horizon rotation, sky power, sun position
# from centre (Blender axes), direct light energy, exposure correction.
# The horizontal components of each sun vector are relative to a
# unit rise. Check the ground shadow in the elevated view before using
# the coat highlights to make any judgement of surface curvature.
_DAY={
    'mercedes':(2.42,-27.,.96,(.086,-.489,1.),6.4,-.49),
    'ferrari':(3.67,46.,1.01,(-.761,.274,1.),6.3,-.32),
    'mclaren':(0.862,85.,1.18,(-.174,-.407,1.),6.,-.27),
    'redbull':(1.96,98.,1.14,(.827,-.215,1.),3.32,-.32),
    'aston_martin':(7.291,123.,1.96,(.627,.188,1.),8.72,.877),
    'alpine':(10.58,-79.,1.11,(.733,-.553,1.),6.9,-.20),
    'williams':(4.592,-79.,.7,(-1.532,-1.476,1.),8.5,-.46),
    'rb':(4.67,-24.,1.07,(.158,-.403,1.),7.,-.23),
    'haas':(5.328,-23.,1.04,(.321,-.487,1.),7.1,-.34),
    'audi':(3.67,50.,1.07,(.396,-.662,1.),6.7,-.34),
    'cadillac':(2.142,-31.,1.03,(.635,-.324,1.),7.28,-.31),
}

# Ground-plane intersections of two points on the inside kerb edge,
# tabulated as y-intercept and dy/dx, followed by width and repeat (m).
_KERB={
    'mercedes':(1.215,.037,1.303,1.94),
    'ferrari':(5.19,.299,1.04,1.33),
    'rb':(.935,-.038,1.156,1.91),
    'haas':(1.626,-.069,1.185,1.92),
    'audi':(4.67,-.447,1.383,1.92),
    'cadillac':(.738,-.0073,1.31,1.96),
}


def surface(stage,team):
    white=pigment('Test lane • limewash',WHITE)
    def strip(name,mat,y,m,w,start=-34.,end=34.,z=.00355):
        stage.ribbon(name,mat,lambda x:y+m*x,start,end,0.,w,z,z,steps=1)
    if team in _KERB:
        y,m,w,d=_KERB[team]
        red=pigment('Carmine • worn vermilion',(.49,.0028,.0043,1.))
        strip('Kerb • seam',white,y,m,.132)
        for i in range(-12,12):
            strip('Kerb tile',red if i%2 else white,y+.132,m,w-.132,d*i,d*(i+1))
        if team=='ferrari':
            strip('Painted runoff',pigment('Verge • green',GREEN),y+w,m,.76)
    if team=='redbull':
        strip('Pit lane • far',white,-1.401,.01,.178)
    if team=='aston_martin':
        strip('Pit lane • far',white,-2.78,.002,.24)
        strip('Pit lane • near',white,.965,.003,.238)
        dark=pigment('Repair • bitumen',(.004,.0058,.0089,1.),.801)
        dark.node_tree.nodes.get('Principled BSDF').inputs['Specular IOR Level'].default_value=.072
        zinc=pigment('Zinc • trench grill',(.197,.224,.236,1.),.383,.72)
        strip('Drain • channel',dark,1.203,.003,.192,z=.004)
        verts=[]
        faces=[]
        for k in range(-104,104):
            i=len(verts)
            for x,y in ((0.,0.),(.008,0.),(.008,.191),(0.,.191)):
                a=k*.031+x
                verts.append((a,1.203+.003*a+y,.005))
            faces.append((i,i+1,i+2,i+3))
        grid=stage.mesh('Drain • anti-slip bars',zinc,verts,faces)
        grid.modifiers.new('Pressed section','SOLIDIFY').thickness=.0028
        edge=grid.modifiers.new('Rolled edge','BEVEL')
        edge.width=.00065
        edge.segments=2
        strip('Patch at pit entry',dark,1.203,.003,8.)
        strip('Patch at pit exit',dark,-10.78,.002,8.)
    if team=='mclaren':
        strip('Exit line',white,5.027,-.31,.156,5.,25.)
    if team=='alpine':
        strip('Verge',white,-3.19,.091,.158)
        strip('Infield',pigment('Runoff • turf',(.037,.075,.004,1.),.872),-16.19,.091,13.)
        # Twin chequered lines crossing the grid.
        def blocks(name,mat,y0,y1,x0,x1,z):
            corners=[(x+.063*y,y,z) for x,y in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))]
            stage.mesh(name,mat,corners,[(0,1,2,3)])
        blocks('Timing stripe',white,-3.,16.,.282,.986,.004)
        black=pigment('Timing marks',(.012,.014,.021,1.))
        for i in range(-6,30):
            for x in (.35,.688):
                blocks('Timing block',black,i*.502,.249+i*.502,x,x+.226,.0047)


# EV adjustment and power ratios for direct sun, sky and nearby scatter.
# No local image operations. A separate physical path from the main road view.
SUPPORT_LIGHTS={
    'mercedes':(1.3507,1.858,1.019,2.631),
    'ferrari':(1.5652,.25358,1.16394,.061),
    'mclaren':(1.493,.764,1.884,.157),
    'redbull':(2.576,2.288,.269,.675),
    'aston_martin':(-0.198,1.64,.195,.537),
    'alpine':(1.034,1.865,.39,.221),
    'williams':(1.272,.92995,.46417,2.42727),
    'rb':(1.2894,.49,2.918,.066),
    'haas':(1.176,.457,2.462,.074),
    'audi':(1.325,1.96441,.195,.06111),
    'cadillac':(1.228,2.026,.992,.091),
}


# Independent sources for a gap in cloud cover, a bright trackside
# barrier and a higher narrow return. Each is fixed in the world.
# Three broad, off-camera returns. The independent road exposure
# stays fixed throughout the emitter trials.
FILL={
    'mercedes':(.007,.051,.013),
    'ferrari':(.88852,0.,0.),
    'mclaren':(.055,1.286,.025),
    'redbull':(.134,.173,.066),
    'aston_martin':(0.,0.,.515),
    'alpine':(.052,.051,.04),
    'williams':(.04574,0.,0.),
    'rb':(.045,.027,.014),
    'haas':(.01,.048,.453),
    'audi':(.07035,.26196,0.),
    'cadillac':(.02,.047,.015),
}


def controls(team):
    ev,sun,sky,scatter=SUPPORT_LIGHTS.get(team,(0.,1.,1.,1.))
    gap,rail,high=FILL.get(team,(0.,0.,0.))
    if not all(math.isfinite(x) and 0.<=x<=4.5 for x in (sun,sky,scatter,gap,rail,high)):
        raise ValueError('Invalid energy in support view')
    return dict(ev=ev,sun=sun,sky=sky,scatter=scatter,gap=gap,rail=rail,high=high)


def daylight_bank(scene,light):
    p=scene.camera.location
    view=Vector((p.x,p.y,0.)).normalized()
    across=Vector((-view.y,view.x,0.))
    hit=Vector((-.067,.0,.472))
    def card(name,u,v,h,w,d,power,temperature):
        pos=view*u+across*v+Vector((0.,0.,h))
        if power>0.:
            fixture(name,pos,hit,(w,d),power,temperature,along=tuple(across))
    card('Cloud gap',-5.21,1.37,6.47,8.13,2.71,1380.*light['gap'],(.781,.904,1.))
    card('Pit return',5.27,-1.1,1.49,8.56,1.12,673.*light['rail'],(.942,.979,1.))
    card('High ribbon',.357,-3.22,6.64,7.17,1.02,917.*light['high'],(.766,.917,1.))


def aggregate(root,team,albedo):
    from photography import tinted,wire
    from microfinish import linked
    # Measured surfaces vary from ochre aggregate to a cool pit-lane
    # binder. Preserve the normal map, holes and scale of the base scan.
    pigment={
        'mercedes':(.951,.968,.997),'ferrari':(.913,.956,.998),
        'redbull':(.647,.826,1.42),'audi':(.647,.821,.971),
        'williams':(.809,.841,.893),'aston_martin':(.827,.923,.927),
        'alpine':(.924,.932,.849),'haas':(.764,1.033,.948),
        'rb':(.876,.966,.937),'cadillac':(.657,.94,1.17),
    }.get(team,(.831,.876,.896))
    m=asphalt(root,team,gain=albedo)
    t=m.node_tree
    b=t.nodes.get('Principled BSDF')
    diffuse=linked(b,'Base Color')
    # Drier, lighter aggregate scatters the illumination more evenly.
    # Keep the tyre marks, original anisotropy and surface normals.
    if team in ('alpine','mercedes','cadillac','mclaren','haas','rb','redbull'):
        from photography import node
        level={'alpine':(.593,.102),'mercedes':(.184,.032),
               'cadillac':(.237,.026),'mclaren':(.241,.012),
               'haas':(.18,.068),'rb':(.29,.051),'redbull':(.431,.023)}[team]
        mica=node(t,'MixRGB',label='Binder and stone • diffuse return')
        wire(t,mica,0,level[0])
        wire(t,mica,1,diffuse)
        wire(t,mica,2,(level[1],)*3+(1.,))
        diffuse=mica.outputs[0]
    wire(t,b,'Base Color',tinted(t,diffuse,(*pigment,1.)))
    return m

def lockup(stage,team):
    """Small in-scene spray volume at the photographed wheel only.

    Its extent is an art-direction estimate, not a brake simulation.
    Keep the telemetry spars legible in the wide shot. The model records
    no geometry for the atmosphere outside this temporary collection.
    """
    from grid import GRID
    from photography import arithmetic as op,material,node,noise,remap,split,wire
    from microfinish import ramp,vec
    if team not in ('mercedes','mclaren','audi'):return
    front=next(c.front*.001 for c in GRID if c.id==team)
    x0,run,span,drift,loft,power={
        'mercedes':(.151,6.12,.608,.494,1.327,2.16),
        'mclaren':(front-.079,1.427,.241,.207,.543,1.387),
        'audi':(front-.115,.951,.172,.153,.394,1.135),
    }[team]
    # The plume climbs and opens with distance from the patch. Shearing
    # its 3D noise along the wake keeps the near curls fine and compact.
    m,t,b=material('Transient • lock-up haze')
    t.nodes.remove(b)
    pos=node(t,'NewGeometry').outputs['Position']
    x,y,z=split(t,pos)
    u=op(t,'DIVIDE',op(t,'SUBTRACT',x,x0),run)
    spread=ramp(t,u,-.08,.81)
    seed=vec(t,'MULTIPLY',pos,(1.056,1.647,1.736))
    roll=noise(t,seed,2.71 if run>3. else 4.18,4.23,.617)
    shift=op(t,'MULTIPLY',spread,drift)
    centre=op(t,'ADD',shift,.822 if team=='mercedes' else .862)
    offset=op(t,'ADD',op(t,'ADD',centre,y),remap(t,roll,-.28*span,.28*span))
    radius=op(t,'DIVIDE',op(t,'ABSOLUTE',offset),remap(t,spread,.068,span))
    dz=op(t,'DIVIDE',z,remap(t,spread,.079,loft))
    billow=op(t,'ADD',dz,remap(t,roll,-.957,.613))
    strength=ramp(t,u,0.,.135)
    for factor in (ramp(t,u,.523,1.,1.,0.),ramp(t,radius,.18,1.68,1.,0.),
                   ramp(t,billow,.12,1.29,1.,0.),ramp(t,roll,.327,.678,.054,1.942)):
        strength=op(t,'MULTIPLY',strength,factor)
    medium=node(t,'VolumeScatter')
    wire(t,medium,'Color',(.796,.867,.984,1.))
    wire(t,medium,'Density',op(t,'MULTIPLY',strength,power))
    wire(t,medium,'Anisotropy',.176)
    wire(t,next(n for n in t.nodes if n.type=='OUTPUT_MATERIAL'),'Volume',medium.outputs[0])
    m.cycles.volume_step_rate=.647
    dy=3.66*span+drift
    stage.slab('Temporary • tyre plume',m,x0+.5*run,-.844-.5*drift,.9*loft,run,dy,1.816*loft)


def second_view(scene,root,team,basis=False,study=False):
    registration(scene,team,42.,survey=True)
    albedo,rotation,gain,position,power,ev=_DAY[team]
    if study and not basis:raise ValueError('The fixture basis requires --return-study')
    light=controls(team)
    if basis:
        light=controls(None)
        if study:light.update(ev=controls(team)['ev'],gap=1.,rail=1.,high=1.)
    ev+=light['ev']
    power*=light['sun']
    gain*=light['sky']
    environment(scene,root,'straight_morning',rotation,gain)
    # The high camera sees white-painted pit walls and pale pavement.
    # Keep their bounce closer to neutral than the saturated road view.
    from photography import wire
    tint=(1.043,1.016,.978) if team not in ('redbull','audi','haas','williams','cadillac') else (.89,.992,1.176)
    if team=='alpine':tint=(1.036,1.02,1.065)
    world=scene.world.node_tree
    balance=next(n for n in world.nodes if n.label=='Sky • daylight balance')
    wire(world,balance,'Saturation',.29)
    sky_only(scene,tint,2.46)
    stage=Set(scene,'Survey • '+team)
    stage.stretch(aggregate(root,team,albedo),False)
    surface(stage,team)
    sun=bpy.data.lights.new('Test day • direct','SUN')
    sun.energy=power
    sun.color=(1.,.967,.93) if team in ('mercedes','mclaren','redbull') else (.956,.987,1.)
    sun.angle=math.radians(6.91 if team in ('redbull','mclaren') else .81)
    obj=bpy.data.objects.new(sun.name,sun)
    stage.group.objects.link(obj)
    obj.location=position
    obj.rotation_euler=((-Vector(position)).to_track_quat('-Z','Y')).to_euler()
    fixture('Open sky • scatter',(-2.19,-3.88,4.79),(0.,0.,.46),
            (7.21,3.4),272.*light['scatter'],(.727,.898,1.),along=(1.,0.,0.))
    if team=='aston_martin':
        fixture('Pit roof • white lip',(-.41,-3.6,4.27),(.221,.348,.629),
                (6.35,1.015),224.*light['scatter'],(.762,.975,1.),along=(1.,0.,0.))
    daylight_bank(scene,light)
    lockup(stage,team)
    scene.view_settings.exposure+=ev
    scene.view_settings.look='AgX - Medium High Contrast'
    compound(team,'survey')
