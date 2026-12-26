"""Matched W17 wet-stand and overhead photographs. Coordinates are metres.

The film, aggregate and worn tread are evaluated on the 3D surfaces.
No camera coordinates or photograph are fed to Cycles.
"""
import bpy
from photography import arithmetic as op, fixture, noise, node, remap, split, tinted, wire
from microfinish import linked, ramp, vec
from track_finish import blend, relief


def concrete(m):
    t=m.node_tree
    b=t.nodes.get('Principled BSDF')
    water=next(n for n in t.nodes if n.label=='Thin water film')
    porous=next(n for n in t.nodes if n.label=='Porous concrete • dry peaks')
    q=node(t,'NewGeometry').outputs['Position']
    # A damp concrete lane with transverse ridges in the pour and
    # small islands of water filling the cavities, seen in raking light.
    drag=vec(t,'MULTIPLY',q,(4.7,1.26,1.))
    channels=noise(t,drag,4.8,4.2,.73)
    grain=noise(t,vec(t,'MULTIPLY',q,(4.11,1.921,1.)),24.,3.7,.71)
    film=op(t,'ADD',op(t,'MULTIPLY',channels,.61),op(t,'MULTIPLY',grain,.39))
    wet=ramp(t,film,.385,.64)
    pits=ramp(t,grain,.31,.69)
    weight=op(t,'ADD',remap(t,wet,.026,.455),op(t,'MULTIPLY',pits,.073))
    wire(t,water,0,weight)
    wire(t,b,'Coat Weight',remap(t,wet,.036,.19))
    wire(t,b,'Coat Roughness',op(t,'ADD',remap(t,wet,.179,.061),remap(t,pits,.076,.0)))
    # Grazing reflections respond to both the cast grain and the film.
    base=linked(b,'Normal')
    broken=relief(t,base,film,.00292,.83,'Ridges in wet cast aggregate')
    wire(t,b,'Normal',broken)
    wire(t,porous,'Normal',broken)
    wire(t,b,'Coat Normal',relief(t,base,grain,.00084,.669,'Water meniscus'))
    wire(t,porous,'Color',tinted(t,linked(porous,'Color'),remap(t,pits,.39,1.16)))


def damp_slick(m):
    t=m.node_tree
    b=t.nodes.get('Principled BSDF')
    p=node(t,'TexCoord').outputs['Object']
    n=node(t,'NewGeometry').outputs['Normal']
    tread=ramp(t,op(t,'ABSOLUTE',split(t,n)[1]),.09,.69,1.,0.)
    water=noise(t,vec(t,'MULTIPLY',p,(.84,1.55,.84)),45.,2.9,.67)
    pores=noise(t,p,313.,2.25,.69)
    beads=op(t,'ADD',op(t,'MULTIPLY',water,.33),op(t,'MULTIPLY',pores,.67))
    speckle=ramp(t,beads,.391,.675)
    tint=tinted(t,linked(b,'Base Color'),remap(t,speckle,.11,1.26))
    wire(t,b,'Base Color',blend(t,tread,linked(b,'Base Color'),tint))
    response=op(t,'MULTIPLY',tread,remap(t,speckle,-.041,.048))
    wire(t,b,'Specular IOR Level',op(t,'ADD',linked(b,'Specular IOR Level'),response))
    wire(t,b,'Normal',relief(t,linked(b,'Normal'),beads,.00066,
                            op(t,'MULTIPLY',tread,.81),'Fine rubber torn from the rolling surface'))


def meter_returns(scene,power,colours=None):
    """Scale whole fixtures. Both sides may share a name but not a power."""
    for ob in scene.objects:
        if ob.type!='LIGHT':
            continue
        name=ob.name.split('.')[0].split(' •')[0]
        side=' Y+' if ob.location.y>0 else ' Y-'
        ob.data.energy*=power.get(name+side,power.get(name,1.))
        if colours and name in colours:
            ob.data.color=colours[name]


def headlight(scene):
    if scene.get('Wet reception'):
        return
    for m in bpy.data.materials:
        if not m.users or not m.node_tree:
            continue
        if m.name.startswith('Slick.'):
            damp_slick(m)
        if m.name=='Concrete • wet':
            concrete(m)
    # The offside shoulder is lit from behind. Keep the tread itself dark.
    # Ratios relative to the shared circuit lighting, before the camera look.
    ratios={
        'Tread return Y+':7.5166, 'Tread return Y-':.11997,
        'Outside reflector Y-':1.36, 'Tyre card Y-':.468,
        'Slick shoulder':.414, 'Slick return':.15,
        'Top sweep':.1813, 'Cool strip':.49,
        'Silver key':0.3326184, 'Key':0.9530136, 'Fill':.5328,
        'Forward strip':0.5716420, 'Haze backlight':1.27305,
        'Warning light spill':1.309, 'Back edge':0.1355810,
        'Shoulder grazing strip':.22, 'Wing wire':5.4073548,
    }
    colours={'Silver key':(1.,.907,.773), 'Forward strip':(1.,.831,.673),
             'Haze backlight':(1.,.744,.415), 'Back edge':(1.,.751,.588)}
    meter_returns(scene,ratios,colours)
    # Place the reflected silk across the crown from the pitot foot to
    # the badge. Its beam only grazes the wing below.
    panel=fixture('Bonnet return',(-.108,.021,2.245),(-2.56,0.,.318),
                  (.676,1.063),0.1645402,(1.,.958,.926),along=(0.,1.,0.))
    panel.data.spread=.367
    # A low return picks out the lower rolled edge of the mainplane
    # and its reflection in the aggregate. The card is camera-side.
    glint=fixture('Flap return',(-3.694,-.113,.043),(-2.852,-.102,.128),
                  (1.036,.046),24.57576,(1.,.925,.864),along=(0.,1.,0.))
    glint.data.spread=.228
    wash=fixture('Track bounce',(-3.349,-1.94,.244),(-2.854,-.163,.003),
                 (.342,.395),16.70189,(1.,.639,.42),along=(1.,0.,0.))
    wash.data.spread=.459
    for s in (1,-1):
        light=fixture('Rocker lip',(-1.386,-0.71*s,1.457),(-1.482,-0.143*s,0.566),
                      (0.63,0.31),10.212,(1.,.969,.923),along=(1.,0.,0.))
        light.data.spread=0.42
    rim=fixture('Shoulder blade',(-.624,-1.941,.401),(-1.691,-.94,.357),
                (.136,.99),21.43,(1.,.922,.847),along=(0.,1.,0.))
    rim.data.spread=.211
    scene['Wet reception']=2


def deck(scene):
    if scene.get('Spine reception'):
        return
    # Lower the broad wash to keep the near silver panel distinct. Light
    # the belts from just over the tub, leaving the metal fasteners visible.
    meter_returns(scene,{
        'Silver return':.012, 'Backbone key':.275, 'Carbon edge':.72,
        'Key':.61, 'Spine ribbon':.203, 'Floor ribbon':1.6692,
        'Top sweep':.356, 'Warm strip':1.767, 'Webbing fill':2.8987,
        'Shoulder return':1.0858, 'Shoulder silk':.72296, 'Harness reveal':.144,
    })

    # A long diagonal silk reflected in the concave shoulder. Keep it
    # above the far side. The near side retains its contact with the tub.
    shoulder=fixture('Pearl shoulder',(.741,-.318,1.566),(.318,.454,.59),
                     (1.317,.716),2.96922,(1.,.783,.651),along=(1.,-.58,0.))
    shoulder.data.spread=.831
    pod=fixture('Front fold',(-.281,.121,1.866),(-.267,.519,.614),
                (.435,.571),.147,(1.,.843,.626),along=(1.,0.,0.))
    pod.data.spread=.48
    # Two grazing ribbons follow the folded engine cover rather than
    # one rectangular light crossing several changes of curvature.
    upper=fixture('Cowling ribbon',(1.663,.67,1.645),(.89,.082,.807),
                  (1.21,.127),3.65,(1.,.86,.701),along=(1.,-.33,0.))
    upper.data.spread=.822
    spine=fixture('Airbox edge',(1.814,.096,1.683),(.98,.031,.791),
                  (1.092,.069),1.13,(1.,.929,.831),along=(1.,0.,0.))
    spine.data.spread=.621
    # Leave a soft glint on the camera housing and the outer mirror lip.
    cap=fixture('Camera silk',(.368,.142,2.29),(.288,.026,1.054),
                (.435,.331),.051,(1.,.933,.831),along=(0.,1.,0.))
    cap.data.spread=.341
    mirror=fixture('Mirror rim',(-.931,.744,1.97),(-.586,.558,.749),
                   (.497,.154),.044662,(1.,.957,.867),along=(.204,1.,0.))
    mirror.data.spread=.336
    for side in (-1.,1.):
        lip=fixture('Mirror cap',(-.857,.777*side,1.38),(-.588,.545*side,.733),
                    (.338,.188),.08484,(.826,.917,1.),along=(.17,1.,0.))
        lip.data.spread=.38
    knee=fixture('Rear fold',(.846,-.65,1.389),(.633,.435,.525),(.58,.601),
                 4.3243,(1.,.881,.744),along=(1.,-.38,0.))
    knee.data.spread=.701
    bounce=fixture('Tub return',(-.151,.084,2.219),(-.107,0.,.671),(.241,.966),
                   .48334,(1.,.867,.709),along=(1.,0.,0.))
    bounce.data.spread=.452
    # Low soft returns for the outward-facing silver flanks. At this
    # angle the vertical faces otherwise see only the edge of the floor.
    for side in (-1.,1.):
        flank=fixture('Flank silk',(.437,side*1.816,.597),(.204,side*.61,.442),
                      (2.329,.471),21.6383 if side>0 else 7.5208,
                      (1.,.904,.762),along=(1.,0.,0.))
        flank.data.spread=.511
    star=fixture('Star return',(1.078,.622,1.917),(.888,.256,.688),
                 (.765,.137),1.689,(1.,.895,.767),along=(1.,-.73,0.))
    star.data.spread=.398
    crest=fixture('Hip return',(1.103,1.324,1.182),(.562,.499,.544),
                  (.802,.192),3.3338,(1.,.884,.775),along=(1.,-.07,0.))
    crest.data.spread=.46
    # An angled slit reveals the screws in the upper airbox cover.
    trunnion=fixture('Mast edge',(.018,.115,1.657),(.246,0.,1.065),
                     (.033,.218),.059,(1.,.922,.771),along=(1.,0.,0.))
    trunnion.data.spread=.4
    # Rake the return away from the near-side floor to avoid a white
    # rectangle. The mirror flag is diffuse only, as with a polariser.
    edge=fixture('Floor rake',(1.11,-.676,1.469),(1.086,-.596,.096),
                 (1.14,.061),.086,(1.,.946,.906),along=(1.,.043,0.))
    edge.data.spread=.27
    light=fixture('Brow return',(-.57,.448,1.664),(-.532,.01,.746),
                  (.358,.159),3.16,(1.,.969,.952),along=(0.,1.,0.))
    light.data.spread=.499
    for s in (-1.,1.):
        cap=fixture('Cap flag',(-.686,.638*s,1.265),(-.616,.586*s,.677),
                    (.151,.206),.43,(.886,.967,1.),along=(1.,.161*s,0.))
        cap.data.spread=.201
        cap.visible_glossy=False
    # The macro lens resolves individual tows. Their curvature prints
    # through to the cured clear surface at a fraction of the depth.
    t=bpy.data.materials['Twill carbon'].node_tree
    b=t.nodes['Principled BSDF']
    base=next(n for n in t.nodes if n.type=='BUMP' and n.label=='Cured twill • tow crown')
    contour=linked(base,'Height')
    normal=relief(t,linked(b,'Coat Normal'),contour,.000082,.84,'Clear resin • print through')
    wire(t,b,'Coat Normal',normal)
    wire(t,b,'Coat Roughness',.043)
    scene['Spine reception']=2


def inspect(scene):
    """Read back the actual scene after save and library relink."""
    from mathutils import Vector
    from w17_pose import head_on, overhead
    view=scene['Atelier view']
    if scene['Atelier model']!='W17' or view not in ('front','cockpit'):
        raise ValueError('Matched cameras are only set up for W17')
    cam=scene.camera
    if view=='front':
        a,target,d,span=head_on()
        ray=cam.rotation_euler.to_matrix() @ Vector((0.,0.,-1.))
        if (cam.data.type!='PERSP' or (ray-(Vector(target)-Vector(a)).normalized()).length>1e-5 or
                abs(cam.data.lens-cam.data.sensor_width*d/span)>1e-4):
            raise ValueError('Front camera changed')
        names=('Bonnet return','Flap return','Track bounce',
               'Rocker lip','Rocker lip.001','Shoulder blade')
        if scene.get('Wet reception')!=2:
            raise ValueError('Missing wet finish')
        materials={slot.material for ob in scene.objects if ob.type=='MESH'
                   for slot in ob.material_slots if slot.material and not slot.material.library}
        for prefix,labels in (('Slick.',{'Fine rubber torn from the rolling surface'}),
                              ('Concrete • wet',{'Ridges in wet cast aggregate','Water meniscus'})):
            mats=[m for m in materials if m.name.startswith(prefix)]
            if not mats or any(not labels.issubset(n.label for n in m.node_tree.nodes
                               if n.type=='BUMP' and n.outputs[0].is_linked) for m in mats):
                raise ValueError('Missing surface relief on '+prefix)
    else:
        a,angles,span=overhead()
        if (cam.data.type!='ORTHO' or abs(cam.data.ortho_scale-span)>1e-5 or
                (Vector(cam.rotation_euler)-Vector(angles)).length>1e-5):
            raise ValueError('Plan camera changed')
        names=('Pearl shoulder','Front fold','Cowling ribbon','Airbox edge','Camera silk',
               'Mirror rim','Mirror cap','Mirror cap.001','Rear fold','Tub return',
               'Flank silk','Flank silk.001','Star return','Hip return','Mast edge',
               'Floor rake','Brow return','Cap flag','Cap flag.001')
        if scene.get('Spine reception')!=2:
            raise ValueError('Missing overhead rig')
        for name in ('Cap flag','Cap flag.001'):
            if scene.objects[name].visible_glossy:
                raise ValueError('Mirror flag lost its polarisation cue')
        if not any(n.type=='BUMP' and n.label=='Clear resin • print through'
                   and n.outputs[0].is_linked for m in bpy.data.materials
                   if m.users and m.name.startswith('Twill carbon') and m.node_tree
                   for n in m.node_tree.nodes):
            raise ValueError('Missing clear coat relief')
    if (cam.location-Vector(a)).length>1e-5:
        raise ValueError('Camera moved')
    result={}
    for name in names:
        obj=scene.objects.get(name)
        if obj is None or obj.type!='LIGHT' or obj.data.type!='AREA' or obj.hide_render:
            raise ValueError('Missing softbox '+name)
        data=obj.data
        values=(*obj.location,*obj.rotation_euler,*data.color,
                data.energy,data.size,data.size_y,data.spread)
        result[name]=[round(float(x),6) for x in values]
    return result
