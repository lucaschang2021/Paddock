"""Optical bench and physical fixtures for the circuit prints."""
from mathutils import Vector
from photography import fixture
from w17_pose import head_on,overhead
import bpy


def tune(scene,view,frame=True):
    front=view=='front'
    top=view=='cockpit'
    side=view=='side'
    cam=scene.camera
    silver=scene.get('Atelier model')=='W17'
    if front:
        if frame:
            position,target,distance,span=head_on()
            cam.location=position
            axis=Vector(target)-cam.location
            cam.rotation_euler=axis.to_track_quat('-Z','Y').to_euler()
            cam.data.lens=cam.data.sensor_width*distance/span
            cam.data.dof.aperture_fstop=41.
            cam.data.dof.focus_distance=distance-.418
            cam.data.shift_y=0.
        # Large bounced silk just above the mechanical centre. This is a
        # reflection in the nose, with no projected lights or raster sprites.
        fixture('Silver key',(3.07,.067,3.51),(-2.05,0,.42),(2.79,1.78),16.7,
                (1.,.942,.869),along=(0,1,0))
        # Low strips catch the leading edge and the turned-over shoulder
        # of each slick. Restrict their spread so the beams miss the floor.
        for s in (-1.,1.):
            rim=fixture('Tyre card',(-3.69,s*2.32,.886),(-1.87,s*.911,.367),(.119,.506),6.07,
                    (1.,.942,.909),along=(0,1,0))
            rim.data.spread=.324
            blade=fixture('Outside reflector',(-2.452,s*2.34,.414),(-1.87,s*.919,.339),
                          (.082,.347),7.46,(1.,.93,.829),along=(1.,0.,0.))
            blade.data.spread=.324
            wirelight=fixture('Wing wire',(.777,s*.487,1.38),(-2.415,s*.318,.163),(.406,.019),.092 if silver else .032,
                    (1.,.967,.914),along=(0.,1.,0.))
            wirelight.data.spread=.326
            shoulder=fixture('Slick return',(-.48,s*1.37,.961),(-1.756,s*.807,.447),
                    (.045,.832),6.93,(1.,.879,.711),along=(0,1,0))
            shoulder.data.spread=.544
        rules={'Key •':.214,'Fill •':.656,'Top sweep':1.754,'Cool strip':.562,
               'Warm strip':.409,'Shoulder grazing strip':.093,'Back edge':.623,
               'Slick shoulder':.073,'Forward strip':1.761,'Nose catchlight':.339,
               'Haze backlight':1.199,'Red warning light':1.18,'Warning light spill':1.083}
        if silver:
            # Warm backlit spray is brighter at the margins than the neutral
            # silk in the nose. Flag the fill so rubber still reads as matte.
            rules.update({'Haze backlight':2.42,'Red warning light':2.77,
                          'Warning light spill':2.18,'Slick shoulder':.164,
                          'Nose catchlight':.291,'Forward strip':2.11, 'Silver key':.858})
            for s in (-1.,1.):
                card=fixture('Tread return',(-4.16,s*1.24,1.14),(-2.085,s*.813,.36),
                             (.664,.88),3.64,(1.,.974,.951),along=(0,1,0))
                card.data.spread=.271
        for ob in scene.objects:
            if silver and ob.type=='LIGHT' and ob.name.startswith('Top sweep'):
                # Move the specular line off the left flap lettering.
                ob.location.y+=.81
                ob.data.energy*=.81
            if silver and ob.type=='LIGHT' and ob.name.startswith('Haze backlight'):
                ob.data.color=(1.,.769,.482)
                ob.data.spread=1.11
            if ob.name.startswith(('Red warning light','Lamp capsule','Warning light spill')):
                ob.location.z+=.224
                ob.location.y*=1.64 if silver else 1.47
                if silver and ob.name.startswith('Red warning light'):
                    ob.data.spread=.775
                    ob.data.size=.209
                if silver and ob.name.startswith('Warning light spill'):
                    ob.data.shadow_soft_size=.102
        wet=bpy.data.materials.get('Concrete • wet')
        if wet:
            from microfinish import linked
            from photography import wire,tinted
            t=wet.node_tree
            b=t.nodes.get('Principled BSDF')
            wire(t,b,'Base Color',tinted(t,linked(b,'Base Color'),(.256,.249,.237,1.) if silver else (.302,.302,.302,1.)))
            wire(t,b,'Coat Weight',.142 if silver else .17)
            wire(t,b,'Specular IOR Level',.13)
            # Water collects between raised patches of damp aggregate.
            # Scattering off the areas without a continuous water film
            # breaks up the reflection of the two haze lamps below the car.
            from microfinish import ramp,vec
            from photography import node,noise
            tex=node(t,'NewGeometry').outputs['Position']
            coordinates=vec(t,'MULTIPLY',tex,(5.54,1.71,1.))
            puddles=noise(t,coordinates,1.9,4,.63)
            damp=node(t,'BsdfDiffuse',label='Porous concrete • dry peaks')
            wire(t,damp,'Color',tinted(t,linked(b,'Base Color'),(.62,.57,.56,1.)))
            wire(t,damp,'Normal',linked(b,'Normal'))
            layer=node(t,'MixShader',label='Thin water film')
            wire(t,layer,0,ramp(t,puddles,.21,.655,.099 if silver else .135,.438 if silver else .486))
            wire(t,layer,1,damp.outputs[0])
            wire(t,layer,2,b.outputs[0])
            wire(t,next(o for o in t.nodes if o.type=='OUTPUT_MATERIAL'),'Surface',layer.outputs[0])
    elif top:
        if frame:
            position,angles,span=overhead()
            cam.data.ortho_scale=span
            cam.location=position
            cam.rotation_euler=angles
        rules={'Key •':.036,'Fill •':.107,'Top sweep':.334,'Cool strip':.103,
               'Warm strip':1.061,'Halo reflection':.063,'Harness reveal':1.429,
               'Nose catchlight':.496,'Silver return':1.597}
        if silver:
            # The straps are recessed below both the halo and the tub lip.
            # A small louvered card reaches the latch without bleaching the
            # floor or the raised, lacquered centre ridge.
            web=fixture('Webbing fill',(-.228,-.051,1.69),(-.269,0.,.373),(.508,.245),
                         .96,(1.,.923,.839),along=(1.,0.,0.))
            web.data.spread=.516
            # An off-axis bounce returns a broad highlight along the silver
            # shoulder. Its narrow field misses the cockpit and the mirror.
            silk=fixture('Shoulder return',(-.101,.418,1.68),(-.113,.477,.524),
                         (.578,.57),.535,(1.,.925,.89),along=(1.,0.,0.))
            silk.data.spread=.442
            rules.update({'Harness reveal':.554,'Silver return':.778,'Top sweep':.246})
        for ob in scene.objects:
            if ob.type=='LIGHT' and ob.name.startswith('Harness reveal'):
                # Broader silk over the shoulder. Preserve the shadow along
                # the belt anchors instead of clipping the silver panel.
                ob.data.size=.796
                ob.data.size_y=.206
                if silver:
                    # Shift the direct reflection off the cyan mirror cap.
                    ob.location.x-=.031
                    ob.location.y-=.391
                    ob.data.size_y=.36
        textile=fixture('Floor ribbon',(.891,.915,2.49),(.895,.719,.074),
                        (1.294,.029),.426 if silver else 3.54,(1.,.947,.878),along=(1.,0.,0.))
        textile.data.spread=.478
        edge=fixture('Spine ribbon',(1.79,-1.19,2.37),(.89,-.079,.76),
                     (1.076,.084 if silver else .054),3.05 if silver else 4.36,(1.,.973,.95),along=(1.,0.,0.))
        edge.data.spread=.477
        fixture('Backbone key',(1.34,.02,3.68),(.68,0.,.88),(.998,.086),32.3,
                (1.,.922,.819),along=(1.,0.,0.))
        fixture('Shoulder silk',(.17,1.56,3.74),(-.326,.513,.622),(2.91,1.45),24.4 if silver else 15.4,
                (1.,.918,.851),along=(1.,0.,0.))
        fixture('Carbon edge',(.91,-1.73,1.54),(.689,-.507,.13),(.52,.061),4.36,
                (1.,.87,.75),along=(0.,1.,0.))
    else:
        if side and frame:
            # Keep the ortho camera close to the horizontal. A single bare
            # plane would reveal its back and front edge at this incidence.
            cam.data.type='ORTHO'
            cam.data.ortho_scale=5.91
            cam.data.clip_end=350.
            cam.location=(-.217,74.,2.277)
            cam.rotation_euler=(Vector((-.217,0.,.491))-cam.location).to_track_quat('-Z','Y').to_euler()
            plane=scene.objects.get('Stage • textured concrete')
            if plane:
                for v in plane.data.vertices:
                    v.co*=4.
            # Return a low, long card in the centre of the sidepods.
            fixture('Side fill',(.1,3.57,.98),(.61,.432,.47),(4.3,.42),66.)
        rules={'Key •':.943,'Fill •':.91,'Top sweep':.73,'Rear sweep':.85,
               'Warm strip':.89,'Cool strip':.93,'Front bank':.72}
    for light in scene.objects:
        if light.type!='LIGHT':continue
        for name,gain in rules.items():
            if light.name.startswith(name):
                light.data.energy*=gain
                break
    return scene
