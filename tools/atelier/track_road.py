"""Calibrated trackside cameras, incident light and physical road sets.

Use in background Blender. The authored road furniture, weather and compound
choices are illustrative, based on visible cues in the reference photographs.
Steering is set only in the photographed pose. Camera geometry is checked
numerically against the unaltered wheel-fit pose before exposure.
"""
import json
import math
from pathlib import Path
from random import Random

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix,Vector
import numpy as np

from photography import arithmetic as op, material, node, noise, remap, split, tinted, wire
from microfinish import linked, ramp, vec
from track_finish import blend,relief
from track_projection import lens,project
from track_pits import garage
from track_weather import wet_spray,emitter,bounce,compound,pit_exit,sky_only

HERE=Path(__file__).resolve().parent
PRESETS={
    # Measured HDR, rotation of the environment (degrees), strength, lens f-stop.
    'mercedes': ('pit', 26., 1.73, 10.2),
    'ferrari': ('curve_afternoon',-48.,.934,8.3),
    'mclaren': ('pit',-32.,4.27,3.1),
    'redbull': ('straight_morning',124.,1.47,4.3),
    'aston_martin': ('straight_morning',127.,1.67,5.1),
    'alpine': ('pit',105.,2.93,6.8),
    'williams': ('pit',12.,3.45,8.3),
    'rb': ('curve_afternoon',-108.,1.24,3.8),
    'haas': ('pit',40.,3.23,6.3),
    'audi': ('curve_afternoon',85.,.754,7.8),
    'cadillac': ('straight_morning',-111.,1.06,9.4)
}
WHITE=(.645,.668,.661,1.)
RED=(.635,.015,.009,1.)
GREEN=(.014,.181,.086,1.)
YELLOW=(.624,.338,.019,1.)


def turning(scene,team,case):
    # Rotate the complete corner (rim, disc, cap, tyre and decals) about
    # the steering axis, leaving suspension pickups and body panels fixed.
    from grid import GRID
    from track_projection import STEER,steered,steering_metrics
    car=next(c for c in GRID if c.id==team)
    body=next(c for c in scene.collection.children if c.name.endswith(' • Vehicle'))
    tyres=[]
    for j,side in enumerate((-1,1)):
        group=body.children[8+j]
        assert group.name.startswith('Front '+('left' if j==0 else 'right'))
        parts=list(group.objects)
        tread=next(p for p in parts if p.data.materials[0].name.startswith('Slick'))
        xyz=np.empty(len(tread.data.vertices)*3,dtype='f')
        tread.data.vertices.foreach_get('co',xyz)
        p=xyz.reshape(-1,3)[:,[0,2,1]].astype(float)*[1000.,1000.,-1000.]
        tyres.append(p)
        point,_,angle=steered(car,side)
        pivot=Vector((point[0],-point[2],point[1]))*.001
        rig=bpy.data.objects.new('Steering • '+group.name,None)
        rig.empty_display_type='CIRCLE'
        rig.empty_display_size=.1
        rig.location=pivot
        rig.lock_location=(True,True,True)
        rig.lock_rotation=(True,True,False)
        rig.lock_scale=(True,True,True)
        group.objects.link(rig)
        for piece in parts:
            piece.parent=rig
            piece.location-=pivot
        rig.rotation_euler[2]=angle
        rig['Deflection • degrees']=math.degrees(angle)
        rig['Pivot • mm']=point.tolist()
        # Check actual geometry matrix against the survey in CAD axes.
        bpy.context.view_layer.update()
        _,rot,_=steered(car,side)
        test=(p[::109]-point)@rot.T+point
        mat=np.array(tread.matrix_world)
        turned=(p[::109][:,[0,2,1]]*[.001,-.001,.001])@mat[:3,:3].T+mat[:3,3]
        residual=np.abs(test-turned[:,[0,2,1]]*[1000.,1000.,-1000.]).max()
        if residual>.002:raise ValueError(f'Unexpected pivot {team} {side}: {residual:.6f} mm')
    before,after=steering_metrics(car,case,tyres)
    if after>before+.008:raise ValueError(f'Worse front outline in turn {team}: {before} to {after}')
    scene['Estimated steering']=float(STEER.get(team,0.))
    scene['Front tyres before']=before
    scene['Front tyres posed']=after
    print('Front tyre outline',team,round(before,3),'to',round(after,3),'px',flush=True)


def registration(scene,team,stop,survey=False):
    from photography import camera
    source='support_views.json' if survey else 'oblique.json'
    observations=json.loads((HERE/source).read_text(encoding='utf8'))
    case=next(c for c in observations if c['id']==team)
    if not survey:turning(scene,team,case)
    width,height=case['frame'] if survey else (768,432)
    pose=case['lens']
    centre,frame,back,d,k,screen=lens(pose)
    def conv(p):
        return Vector((p[0],-p[2],p[1]))
    cam=scene.camera if survey and scene.camera else camera('hero')
    cam.name='Circuit • '+team
    cam.location=conv(centre+d*back)*.001
    cam.rotation_euler=Matrix((conv(frame[0]),conv(-frame[1]),conv(back))).transposed().to_euler()
    optics=cam.data
    optics.sensor_fit='HORIZONTAL'
    optics.sensor_width=36.
    optics.lens=36.*k*d/width
    optics.shift_x=.5-screen[0]/width
    optics.shift_y=(screen[1]-.5*height)/width
    optics.clip_start=.04
    optics.clip_end=max(501.,d*.003)
    optics.dof.use_dof=not survey
    optics.dof.focus_distance=d*.001-(.78 if d>9000 else 1.03)
    optics.dof.aperture_fstop=stop
    optics.dof.aperture_blades=9
    scene.render.resolution_y=round(scene.render.resolution_x*height/width)
    bpy.context.view_layer.update()
    probes=np.array([(x,y,z) for x in (-2670,-1645,75,1745,2300)
                     for y in (0,400,980) for z in (-741,0,741)],float)
    expected=project(pose,probes)
    store=np.array([tuple(world_to_camera_view(scene,cam,conv(p)*.001)) for p in probes])
    effective=width*scene.render.resolution_y/scene.render.resolution_x
    actual=(store[:,:2]-.5)*[width,-effective]+[width*.5,height*.5]
    delta=float(np.max(np.linalg.norm(actual-expected,axis=1)))
    if delta>.19:raise ValueError(f'Misaligned camera {team} {delta:.4f} px')
    cam['Camera residual at 768px']=delta*768/width
    cam['Measured image width']=width
    cam['Lens survey']=pose
    cam['Reference']=case['url']
    print('Measured camera',team,round(optics.lens,2),'mm',round(delta,6),'px',flush=True)


def packed(path,linear=False):
    image=bpy.data.images.load(str(path),check_existing=True)
    if linear:image.colorspace_settings.name='Non-Color'
    image.pack()
    image.filepath='//'+path.name
    return image


def environment(scene,root,sky,rotation,power):
    world=bpy.data.worlds.new('Zwartkops • '+sky.replace('_',' '))
    scene.world=world
    if world.node_tree is None:world.use_nodes=True
    t=world.node_tree
    bg=t.nodes.get('Background')
    source=packed(root/('zwartkops_'+sky+'_2k.hdr'))
    hdri=node(t,'TexEnvironment',image=source)
    coords=node(t,'TexCoord').outputs['Generated']
    mapping=node(t,'Mapping')
    wire(t,mapping,'Vector',coords)
    wire(t,mapping,'Rotation',(0,0,math.radians(rotation)))
    wire(t,hdri,'Vector',mapping.outputs['Vector'])
    adapt=node(t,'HueSaturation',label='Sky • daylight balance')
    wire(t,adapt,'Color',hdri.outputs[0])
    wire(t,adapt,'Saturation',.37 if sky=='pit' else .637)
    wire(t,bg,'Color',adapt.outputs['Color'])
    wire(t,bg,'Strength',power)
    world['Source']='https://polyhaven.com/a/zwartkops_'+sky
    world['Lighting']='Dimitrios Savva & Jarod Guest, Poly Haven • CC0'
    world.cycles.sampling_method='MANUAL'
    world.cycles.sample_map_resolution=2048


def asphalt(root,team,pit=False,rain=False,gain=None):
    name='asphalt_pit_lane' if pit else 'asphalt_track'
    mat,t,bsdf=material('Asphalt • '+('wet' if rain else 'dry'))
    mat['Surface']='Dimitrios Savva, Poly Haven • CC0'
    mat['Scan size']='2000 × 2000 mm'
    points=node(t,'NewGeometry').outputs['Position']
    uv=node(t,'TexCoord').outputs['UV']
    warp=node(t,'TexNoise',label='Aggregate variation')
    wire(t,warp,'Vector',points)
    wire(t,warp,'Scale',.791)
    wire(t,warp,'Detail',1.67)
    uv=vec(t,'ADD',uv,vec(t,'SCALE',warp.outputs['Color'],.063))
    def tex(kind):
        p=root/(name+'_'+kind+'_2k.jpg')
        n=node(t,'TexImage',image=packed(p,kind!='diff'))
        wire(t,n,'Vector',uv)
        return n.outputs[0]
    rgb,normal,arm=tex('diff'),tex('nor_gl'),tex('arm')
    occlusion,rough,metal=split(t,arm)[:]
    # Long, polished lines follow the tyre paths. The scan keeps the
    # aggregates to scale across the painted boundary and the kerb.
    mark=noise(t,vec(t,'MULTIPLY',points,(.13,4.9,.5)),.81,4,.528)
    grit=noise(t,points,39.,2.,.691)
    filter_dirt=op(t,'MULTIPLY',ramp(t,mark,.281,.716,.324,.887),remap(t,grit,.487,1.631))
    variation=op(t,'MULTIPLY',remap(t,occlusion,.61,1.),filter_dirt)
    # Aggregate colour and roughness vary at the same scale. Deep black
    # binder lies between clusters of the fractured light stone chips.
    grain=node(t,'TexVoronoi',feature='F1',label='Embedded grit • 12 mm')
    wire(t,grain,'Vector',points)
    wire(t,grain,'Scale',78.)
    gritcell=ramp(t,grain.outputs['Distance'],.13,.614,1.,0.)
    grains=op(t,'ADD',remap(t,gritcell,.312,1.417),remap(t,grit,-.442,.838))
    gritfac=op(t,'MULTIPLY',variation,ramp(t,grains,.274,1.5,.193,2.34))
    shade={'mercedes':1.84,'haas':.217,'audi':3.55,'cadillac':3.99,
           'ferrari':5.05,'redbull':1.33,'aston_martin':1.17,'alpine':.912,
           'rb':1.52,'williams':.952}.get(team,1.13)
    if gain is not None:shade=gain
    wire(t,bsdf,'Base Color',tinted(t,rgb,op(t,'MULTIPLY',gritfac,shade)))
    wire(t,bsdf,'Metallic',metal)
    wire(t,bsdf,'Specular IOR Level',.173 if rain else .236)
    wire(t,bsdf,'Roughness',op(t,'ADD',remap(t,rough,.186 if rain else .264,.741 if rain else .787),
                               remap(t,gritcell,.137,-.177)))
    bump=node(t,'NormalMap',space='TANGENT',label='2 m laser scan')
    wire(t,bump,'Color',normal)
    wire(t,bump,'Strength',.392 if rain else 1.265)
    wire(t,bsdf,'Normal',relief(t,bump.outputs[0],grains,.00266,.864,'Coarse aggregate'))
    if rain:
        pools=noise(t,points,1.06,3.26)
        wire(t,bsdf,'Coat IOR',1.333)
        wire(t,bsdf,'Coat Roughness',remap(t,pools,.073,.304))
        wire(t,bsdf,'Coat Weight',ramp(t,pools,.254,.692,.16,.972))
        wire(t,bsdf,'Coat Normal',relief(t,node(t,'NewGeometry').outputs['Normal'],
                                       grit,.00021,.41,'Surface tension'))
    return mat


def pigment(label,rgb,rough=.705,metal=0.):
    cached=bpy.data.materials.get(label)
    if cached:return cached
    m,t,b=material(label)
    pos=node(t,'NewGeometry').outputs['Position']
    grain=noise(t,pos,151.,2.69,.66)
    stain=noise(t,pos,1.61,4.,.711)
    chips=ramp(t,grain,.261,.428,.117,1.)
    wire(t,b,'Base Color',tinted(t,rgb,op(t,'MULTIPLY',chips,remap(t,stain,.505,1.12))))
    wire(t,b,'Roughness',op(t,'ADD',rough,remap(t,stain,-.141,.124)))
    if label.startswith(('Zinc','Carmine','Oxide','Runoff','Pit box','Charcoal','Paint')):
        wire(t,b,'Specular IOR Level',.124)
        tear=noise(t,vec(t,'MULTIPLY',pos,(.5,2.87,1.)),13.,5.1,.771)
        scuff=op(t,'ADD',op(t,'MULTIPLY',grain,.422),op(t,'MULTIPLY',tear,.578))
        wear=ramp(t,scuff,.204,.476,.033,1.071)
        wire(t,b,'Base Color',tinted(t,linked(b,'Base Color'),wear))
    wire(t,b,'Metallic',metal)
    wire(t,b,'Normal',relief(t,node(t,'NewGeometry').outputs['Normal'],grain,
                            .00031,.32,'Road paint • grit'))
    return m


class Set:
    def __init__(self,scene,name):
        self.group=bpy.data.collections.new(name)
        scene.collection.children.link(self.group)

    def mesh(self,name,mat,points,faces,bevel=0):
        surface=bpy.data.meshes.new(name)
        surface.from_pydata(points,[],faces)
        surface.update()
        surface.materials.append(mat)
        ob=bpy.data.objects.new(name,surface)
        self.group.objects.link(ob)
        if bevel>0:
            trim=ob.modifiers.new('Rounded section','BEVEL')
            trim.width=bevel
            trim.segments=3
        return ob

    def slab(self,name,mat,x,y,z,dx,dy,dz,bevel=.0):
        # Centre and full dimensions in metres.
        corners=[(x+u*dx*.5,y+v*dy*.5,z+w*dz*.5) for w in (-1,1)
                 for u,v in ((-1,-1),(1,-1),(1,1),(-1,1))]
        faces=[(3,2,1,0),(4,5,6,7)]+[(j,(j+1)%4,4+(j+1)%4,4+j) for j in range(4)]
        return self.mesh(name,mat,corners,faces,bevel)

    def ribbon(self,name,mat,path,start,end,inner,outer,low,high,steps=3):
        points=[]
        for j in range(steps+1):
            x=start+(end-start)*j/steps
            y=path(x)
            points.extend([(x,y+inner,low),(x,y+outer,high)])
        faces=[(j,j+2,j+3,j+1) for j in range(0,steps*2,2)]
        if inner>outer:faces=[p[::-1] for p in faces]
        return self.mesh(name,mat,points,faces)

    def stretch(self,mat,crest):
        # The RB photograph looks up over a crest. Its optical centre is
        # 48 mm below the car plane. Lower both approaches, retaining the
        # calibrated camera, wheel heights and entire footprint unchanged.
        cuts=([(-155.,-5.2),(-5.8,-.034),(-3.56,.0024),(3.27,.0024),
               (12.,-.096),(204.,-3.01)] if crest else [(-155.,.0024),(204.,.0024)])
        points=[(x,y,z) for x,z in cuts for y in (-110.,110.)]
        road=self.mesh('Course • riding surface',mat,points,
                       [(j,j+2,j+3,j+1) for j in range(0,len(points)-2,2)])
        uv=road.data.uv_layers.new(name='Survey • two metres')
        for j,l in enumerate(road.data.loops):
            x,y,_=points[l.vertex_index]
            uv.data[j].uv=(x*.5,y*.5)
        return road


# R26 day one. Wheel registration fixes the camera before fitting the
# kerb. Stations in metres run aft. Only the inner boundary, tile joints
# and the runoff fall are estimated. They are not a circuit survey.
TILES=(2.4221,.3469,-1.7814,-3.7901,-5.7946,-7.7909,-9.6129,-11.6298)
LIPS=((.2353,.0046),(1.3728,-.0508))


def edge_at(x):
    a=min(9.,max(-18.,x))
    return .89255-.086796*a+.001364*a*a


def kerb_paint(label,rgb):
    # The rubber crosses the tiles obliquely. Mark the escape side of
    # the white stripe with a few dragged bands shared by both pigments.
    m=pigment(label,rgb,.764)
    t=m.node_tree
    b=t.nodes['Principled BSDF']
    p=node(t,'NewGeometry').outputs['Position']
    x,y,_=split(t,p)
    path=op(t,'ADD',y,op(t,'MULTIPLY',x,.051))
    warp=noise(t,vec(t,'MULTIPLY',p,(.34,1.93,1.)),1.15,3.6,.615)
    path=op(t,'ADD',path,remap(t,warp,-.077,.077))
    fibres=noise(t,vec(t,'MULTIPLY',p,(.19,7.34,1.)),7.51,3.72,.649)
    shadow=op(t,'MULTIPLY',ramp(t,x,-3.5,-.46),ramp(t,x,2.86,5.65,1.,0.))
    for centre,width,dye in ((1.241,.136,.68),(.947,.191,.744),(1.529,.097,.47)):
        band=ramp(t,op(t,'ABSOLUTE',op(t,'SUBTRACT',path,centre)),width*.31,width*1.32,1.,0.)
        rub=op(t,'MULTIPLY',op(t,'MULTIPLY',band,shadow),ramp(t,fibres,.173,.677,.157,dye))
        wire(t,b,'Base Color',blend(t,rub,linked(b,'Base Color'),(.018,.019,.022,1)))
    return m


def bahrain(stage,mat):
    # One connected road skin. The drop towards the sand is modelled
    # continuously, so that no hidden asphalt plane reflects into the car.
    chalk=kerb_paint('Zinc • scuffed concrete',(.783,.803,.834,1))
    oxide=kerb_paint('Carmine • kerb strike',(.542,.008,.014,1))
    sand=pigment('Runoff • limestone',(.535,.451,.349,1.),.869)
    strip=[TILES[0]+2*i for i in range(28,0,-1)]
    strip.extend(TILES)
    strip.extend(TILES[-1]-2*i for i in range(1,18))
    row=[(-110.,.0024),(0.,.0024),(.209,.0024),LIPS[0],
         (.323,.0122),(.515,.0104),(1.332,-.0468),LIPS[1],(1.49,-.055),(110.,-.055)]
    # This frame runs in decreasing x. Wind all polygons upwards.
    pts=[]
    faces=[]
    slots=[]
    stride=len(row)
    strip[:1]=[211.,strip[0]]
    previous=None
    for index,(x0,x1) in enumerate(zip(strip,strip[1:])):
        paint=1 if index%2==1 else 2
        for i in range(8+(index==len(strip)-2)):
            x=x0+(x1-x0)*i/8
            y=edge_at(x)
            first=len(pts)
            pts.extend((x,y+s,h) for s,h in row)
            if previous is not None:
                colour=paint if i else last
                for j,k in enumerate((0,1,1,colour,colour,colour,colour,3,3)):
                    a=previous+j
                    faces.append((a,a+1,a+stride+1,a+stride))
                    slots.append(k)
            previous=first
            last=paint
    road=stage.mesh('Course • riding surface',mat,pts,faces)
    for pigment0 in [chalk,oxide,sand]:road.data.materials.append(pigment0)
    for poly,slot in zip(road.data.polygons,slots):
        poly.material_index=slot
        if poly.normal.z<.98:raise ValueError('Folded course')
    uv=road.data.uv_layers.new(name='Survey • two metres')
    for j,loop in enumerate(road.data.loops):
        x,y,_=pts[loop.vertex_index]
        uv.data[j].uv=(x*.5,y*.5)
    return road


def circuit(stage,team):
    if team=='audi':return
    # Stripe width, bank and verge length are set in metres. All kerb faces,
    # field paint and walls can occlude the sun and appear in reflections.
    chalk=pigment('Zinc white • weathered',WHITE)
    paint=pigment('Carmine • rubber strike',RED)
    sand=pigment('Runoff • ochre',(.29,.181,.086,1),.89)
    deep=pigment('Charcoal • resurfaced',(.052,.056,.064,1))
    if team=='mclaren':
        stage.slab('Pit marking',chalk,0,1.79,.003,84.,.092,.0007)
        stage.slab('Pit apron',chalk,0,3.18,.003,84.,.73,.00079)
        stage.slab('Pit lane',pigment('Pit box • green',(.034,.468,.237,1)),0,3.18,.0039,
                   84.,.65,.00064)
        garage(stage,pigment,packed)
    if team in ('ferrari','redbull','aston_martin','alpine','cadillac'):
        base,slope,curve,width={
            'ferrari':(1.427,.047,.002,.786),
            'redbull':(.855,-.072,.001,.792),
            'aston_martin':(.821,-.097,.002,.851),
            'alpine':(1.421,-.14,.011,.765),
            'cadillac':(-1.13,-.072,-.079,1.02)
        }[team]
        sign=math.copysign(1.,width*base)
        def path(x):
            if team=='cadillac':return base+slope*x-.227*max(x-.118,0.)**2
            return base+slope*x+min(7.,curve*(x+1.31)**2) if curve>=0 else base+slope*x+max(-7.,curve*(x+1.31)**2)
        edge=.135
        if team=='alpine':
            stage.ribbon('Border',chalk,path,-10,59,0.,sign*edge,.003,.003,126)
            for i,rgb in enumerate(((.92,.475,.027,1),(.034,.25,.122,1),(.91,.519,.017,1))):
                stage.ribbon('Painted rumble',pigment('Runoff stripe '+str(i),rgb),path,-10,59,
                             sign*(edge+i*.245),sign*(edge+(i+1)*.245),.004,.007,126)
            stage.ribbon('Red shoulder',pigment('Oxide • patch',(.23,.008,.033,1)),path,
                         -10,59,sign*(edge+.735),sign*2.61,.005,.006,126)
        else:
            stage.ribbon('Track limit',chalk,path,-12,64,0.,sign*edge,.003,.003,184)
            gap={'ferrari':1.264,'cadillac':1.392}.get(team,.765)
            for i in range(math.ceil(-12./gap),int(64./gap)):
                x=i*gap+.139
                r=paint if i%2 else chalk
                stage.ribbon('Kerb face',r,path,x,x+gap,sign*edge,sign*(edge+.33*width),
                             .0035,.023,2)
                stage.ribbon('Rumble strip',r,path,x,x+gap,sign*(edge+.33*width),
                             sign*(edge+width),.023,.012 if i%2 else .009,2)
            stage.ribbon('Painted shoulder',chalk,path,-11.7,62.,sign*(edge+width),
                         sign*(edge*2+width),.01,.004,184)
            cutoff=deep if team in ('ferrari','cadillac') else sand
            if team=='ferrari':
                cutoff=pigment('Charcoal • grey runoff',(.201,.214,.218,1.),.844)
            stage.ribbon('Escape',cutoff,path,-11.7,62.,sign*(edge*2+width),sign*8.,.003,.003,184)
    if team=='mercedes':pit_exit(stage,pigment)
    if team=='williams':
        def limit(x):return 8.698-.654*x
        stage.ribbon('Boundary',chalk,limit,-3.,17.,0.,.195,.007,.007,24)
        stage.ribbon('Rough shoulder',sand,limit,-3.,17.,.198,24.,.005,.005,24)
    if team=='rb':
        stage.slab('Edge line',chalk,-1.11,-1.63,.003,4.457,.14,.00071)
    if team in ('redbull','aston_martin','rb'):
        # Banks of independently rounded safety modules, roughly 30 m
        # behind the car. A shallow DOF separates them at 700+ mm.
        forest=pigment('Paint • deep green',GREEN)
        wine=pigment('Paint • maroon',(.202,.005,.033,1.))
        flag=pigment('Paint • dark red',(.233,.009,.012,1.))
        white=pigment('Paint • white barrier',(.471,.503,.515,1.))
        choices=(white,forest,white,flag) if team!='rb' else (wine,)
        distance=44. if team=='rb' else (26.9 if team=='cadillac' else 31.6)
        height=.441 if team=='rb' else .961
        foot=-.045 if team=='rb' else .276
        pitch=.797 if team=='rb' else .619
        for i in range(-31,32):
            stage.slab('Impact block',choices[i%len(choices)],distance,pitch*i,foot+height*.5,
                       .758,pitch-.006,height,.034)
        if foot>0.:stage.slab('Embankment',sand,distance-1.12,0.,foot*.5,1.55,42.,foot)
        if team=='rb':
            skyline(stage,distance+17.)
        else:
            stage.slab('Tree belt',pigment('Shaded trees',(.016,.028,.014,1.)),
                       distance+16,0.,3.8,.578,51.,7.6)


def skyline(stage,x):
    rng=Random(1071)
    glass=pigment('Green glass',(.058,.071,.097,1.),.366,.25)
    stone=pigment('Sandstone',(.739,.554,.382,1.))
    sand=pigment('Warm limestone',(.509,.354,.214,1.))
    cold=pigment('Light concrete',(.668,.649,.572,1.))
    trees=pigment('Verge • leaves',(.147,.138,.033,1.))
    stage.slab('Sky • east',emitter('Sky haze',(.404,.497,.673,1.),1.08),
               x+27.,5.,3.4,.59,67.,6.93)
    for i in range(19):
        base=-4.+i*.957
        height=1.984+min(max(base/5.,0.),1.)*.824+rng.uniform(.0,1.144)
        gap=rng.uniform(-.14,.135)
        depth=x+rng.uniform(.46,3.991)
        stonework=(stone,sand,cold,stone)[i%4]
        stage.slab('Tower • limestone',stonework,depth,base,height*.5,.821,.896+gap,height,.021)
        for j in range(3):
            if i%3==1 and j!=1:continue
            stage.slab('Tower • glass',glass,depth-.432,base+(j-1)*.292,height*.475,
                       .079,.101 if i%5 else .256,height*.932,.016)
        for j in range(1,10):
            stage.slab('Spandrel',stonework,depth-.474,base,j*height/10.,
                       .034,.902+gap,.018,.003)
        if 1.<base<9.:
            for j in range(6):
                y=base+.777*rng.random()
                rise=.41+.722*rng.random()
                stage.slab('Hedge',trees,x-7.2,y,.5*rise,.639,.53,rise,.24)
    # A partial white roundel on an advertising barrier falls out of focus.
    mark=pigment('Wall • lettering',(.891,.881,.811,1.))
    for j in range(14):
        ob=stage.slab('Barrier roundel',mark,43.61,.63+.241*math.cos(j*math.tau/14.),
                      .091+.226*math.sin(j*math.tau/14.),.016,.112,.069,.006)
        pivot=Vector((43.61,.63+.241*math.cos(j*math.tau/14.),.091+.226*math.sin(j*math.tau/14.)))
        for v in ob.data.vertices:v.co-=pivot
        ob.location=pivot
        ob.rotation_euler.x=j*math.tau/14.+math.pi*.5


def trackside(scene,root,team,*,basis=False):
    sky,rot,gain,stop=PRESETS[team]
    registration(scene,team,stop)
    environment(scene,root,sky,rot,gain)
    # In open sun the calibrated directional lamp replaces the disc in
    # the HDR. The pit captures retain the broad canopy and soffit.
    if sky!='pit':
        sky_only(scene,(.844,.948,1.14),2.47)
        scene.world['Direct sun']='Separate 1.46 degree solar contribution'
    stage=Set(scene,'Road • '+team)
    road=asphalt(root,team,team in ('mercedes','mclaren'),team=='haas')
    if team=='audi':bahrain(stage,road)
    else:stage.stretch(road,team=='rb')
    bounce(scene,team)
    circuit(stage,team)
    if team=='haas':wet_spray(stage)
    if team=='ferrari':
        from test_frames import ferrari
        rig=Set(scene,'SF-26 • Bahrain pressure rakes')
        body=next(c for c in scene.collection.children if c.name.endswith(' • Vehicle'))
        ferrari(rig,body)
    compound(team)
    if not basis:
        from track_weather import balance
        balance(scene,team)
