"""Lighting and resin treatments for the installed Forebody asset.

Do not assign every car the reflectance of bare metal. Leave the alternate
finishes, circuit matches and all race-specific graphic inks untouched.
"""
from pathlib import Path
import sys,os
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bpy
from photography import arithmetic as op,fixture,node,wire,split
from microfinish import ramp
from track_finish import blend
from track_bench import meter_returns

def painted(scene,part):
    panels=[]
    for o in scene.objects:
        if o.type!='MESH' or not o.name.startswith(part) or o.hide_render:continue
        for slot in o.material_slots:
            m=slot.material
            if not m or not m.name.startswith('Livery.'):continue
            if m.users>1:
                m=m.copy()
                slot.link='OBJECT'
                slot.material=m
            p=next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
            panels.append((o,m.node_tree,p))
    assert panels,(part,[(o.name,[m.material.name for m in o.material_slots if m.material])for o in scene.objects if o.name.startswith(part)])
    return panels

def add_bead(scene):
    from forebody_badge import silver_badge
    items=painted(scene,'Chassis')
    assert len(items)==1
    ob,t,p=items[0]
    silver_badge(t,p,ink=True)
    scene['Hand pressed badge']='black on pearl'

def front(scene,trial):
    add_bead(scene)
    # Backlight energy governs steam contrast. Local strip lighting on the
    # inboard side of each tyre keeps the slick crown dry and almost black.
    meter_returns(scene,{
        'Haze backlight':.635,'Warning light spill':1.142,'Shoulder grazing strip':1.63,
        'Rocker lip':1.32,'Forward strip':.861,'Bonnet return':1.198,
        'Shoulder blade':1.48,'Flap return':1.76,'Track bounce':1.19,
        'Silver key':1.09,'Wing wire':.81,'Tread return Y+':.826})
    warm=trial!='salon'
    if warm:
        meter_returns(scene,{'Haze backlight':.751,'Warning light spill':.826,
            'Wing wire':1.11,'Silver key':.973,'Rocker lip':.81,'Flap return':1.28})
        for m in bpy.data.materials:
            if m.name!='Concrete • wet':continue
            t=m.node_tree
            for n in t.nodes:
                if n.type=='BUMP'and n.label in ('Ridges in wet cast aggregate','Water meniscus'):
                    n.inputs['Distance'].default_value*=.696
            water=next(n for n in t.nodes if n.label=='Thin water film')
            wire(t,water,0,op(t,'MULTIPLY',water.inputs[0].links[0].from_socket,1.33))
        floor=fixture('Threshold',(.394,.056,.608),(-2.589,.011,.01),
                      (1.662,.31),23.5,(1.,.94,.87),along=(0.,1.,0.))
        floor.data.spread=.286
    for s in (-1,1):
        lamp=fixture('Rim reveal',(-1.462,.33*s,.581 if warm else .83),(-1.866,.671*s,.358 if warm else .464),
                    (.501,.066),6.09 if warm else 7.41,(1.,.779,.637),along=(.17,0.,1.))
        lamp.data.spread=.361
        lamp=fixture('Rail facet',(-1.331,.483*s,1.143),(-1.504,.183*s,.559),
                    (.27,.125),1.57 if warm else 3.94,(1.,.873,.76),along=(1.,0.,0.))
        lamp.data.spread=.485
    gauge=fixture('Nose lip',(-2.204,-.017,1.37),(-2.778,0.,.251),
                  (.263,.174),.239 if warm else 1.31,(1.,.919,.878),along=(0.,1.,0.))
    gauge.data.spread=.34
    if trial in ('glaze','silk','aqua','jade','polar'):
        meter_returns(scene,{'Nose lip':.43,'Flap return':.477,'Rim reveal':.54,
            'Wing wire':.962,'Track bounce':.78,'Shoulder grazing strip':.9,
            'Rail facet':1.52,'Bonnet return':1.023,'Threshold':1.22,
            'Tread return Y+':.791,'Tread return Y-':.69})
        for s in (-1,1):
            lamp=fixture('Sidewall skim',(-1.115,s*.384,.382),(-1.751,s*.684,.475),
                         (.184,.079),6.2,(1.,.51,.337),along=(.13,0.,1.))
            lamp.data.spread=.241
            lamp.visible_diffuse=False
    if trial=='silk':
        meter_returns(scene,{'Nose lip':1.416,'Rocker lip':.76,'Wing wire':.693,
           'Rim reveal':.924,'Tread return Y-':1.16,'Tread return Y+':1.12,
           'Shoulder blade':1.25,'Shoulder grazing strip':1.12,
           'Sidewall skim':1.71,'Bonnet return':1.053,'Forward strip':.79,
           'Track bounce':1.24,'Haze backlight':.952,'Silver key':.963})
        for side in (-1.,1.):
            # Thin glints on the roof of the front arms, not a broad wash
            # on the flaps. The scatter of the alloy takes the highlight.
            span=fixture('Leg kicker',(-1.113,.45*side,.977),(-1.842,.467*side,.381),
                         (.568,.026),1.07,(1.,.912,.817),along=(1.,0.,.12))
            span.data.spread=.358
            span.visible_diffuse=False

def mirror_enamel(scene,amount,density):
    """Expose the actual teal ink on the mirror fairings below the glaze.

    Both printed caps are part of the sidepod livery meshes. The
    unlit image carries the coverage; never select a colour off the render.
    """
    from microfinish import linked
    shades=set()
    for ob in scene.objects:
        if ob.type!='MESH' or not ob.name.startswith('Sidepod '):continue
        for slot in ob.material_slots:
            m=slot.material
            if not m or not m.node_tree or m in shades:continue
            t=m.node_tree
            src=next((n for n in t.nodes if n.type=='TEX_IMAGE'and n.image and n.image.name=='circuit.png'),None)
            if not src:continue
            shades.add(m)
            p=t.nodes['Principled BSDF']
            dst=t.nodes['Material Output']
            z=split(t,node(t,'TexCoord',label='Mirror mould • m').outputs['Object'])[2]
            r,g,b=split(t,src.outputs['Color'])
            ink=ramp(t,op(t,'SUBTRACT',op(t,'MINIMUM',g,b),r),.092,.224)
            mask=op(t,'MULTIPLY',ink,ramp(t,z,.676,.710))
            base=node(t,'BsdfDiffuse',label='Mirror • teal thermoset')
            base.inputs['Color'].default_value=(.00005,.345*density,.318*density,1.)
            base.inputs['Roughness'].default_value=.226
            wire(t,base,'Normal',linked(p,'Normal'))
            top=node(t,'MixShader',label='Teal enamel under clear film')
            wire(t,top,0,op(t,'MULTIPLY',mask,amount))
            wire(t,top,1,dst.inputs['Surface'].links[0].from_socket)
            wire(t,top,2,base.outputs[0])
            wire(t,dst,'Surface',top.outputs[0])
    assert shades,[ob.name for ob in scene.objects if 'pod'in ob.name.lower()]
    scene['Number of mirror finishes']=len(shades)

def overhead(scene,trial):
    meter_returns(scene,{
        'Silver return':1.67,'Camera silk':1.67,'Spine ribbon':1.31,
        'Cap flag':2.12,'Mirror cap':1.41,'Mirror rim':1.58,'Webbing fill':.91,
        'Pearl shoulder':1.24,'Front fold':1.41,'Brow return':1.16,
        'Hip return':1.144,'Carbon edge':.861,'Floor rake':1.28,
        'Harness reveal':.98,'Warm strip':.92,'Backbone key':1.19})
    light=fixture('Inboard pearl',(.156,.498,1.682),(.134,.47,.61),
                  (1.28,.43),2.027,(1.,.953,.921),along=(1.,-.19,0.))
    light.data.spread=.645
    if trial!='salon':
        meter_returns(scene,{'Mirror cap':.82,'Cap flag':1.73,'Mirror rim':.79,
           'Front fold':1.13,'Pearl shoulder':1.16,'Camera silk':1.29,'Inboard pearl':.73})
    for s in (-1,1):
        cap=fixture('Cap rim',(-.383,.509*s,1.314),(-.605,.605*s,.747),
                    (.12,.211),.448,(.876,.964,1.),along=(0.,.88,.1))
        cap.data.spread=.378
    if trial in ('glaze','silk','aqua','jade','polar'):
        meter_returns(scene,{'Cap flag':1.93,'Mirror cap':.71,'Mirror rim':.45,
            'Front fold':.75,'Pearl shoulder':1.07,'Camera silk':.79,'Inboard pearl':1.42,
            'Rear fold':1.43,'Tub return':.873,'Airbox edge':.765,'Warm strip':.81,
            'Backbone key':.87,'Cowling ribbon':.81,'Cap rim':.69,'Shoulder silk':1.14})
        silk=fixture('Bar softbox',(.621,.672,1.831),(.486,.534,.543),
                 (1.101,.736),2.935,(1.,.984,.975),along=(1.,-.154,0.))
        silk.data.spread=.487
        silk.visible_glossy=False
    if trial in ('silk','aqua','jade','polar'):
        meter_returns(scene,{'Cap flag':1.052,'Mirror cap':.306,'Cap rim':.51,'Mirror rim':.361,
          'Camera silk':1.16,'Cap flag Y+':1.33,'Cap flag Y-':1.09,
          'Front fold':.649,'Pearl shoulder':.82,'Inboard pearl':1.04,
          'Bar softbox':2.39,'Backbone key':.98,'Airbox edge':1.24,
          'Warm strip':.629,'Spine ribbon':.745,'Rear fold':1.28,
          'Floor rake':.938,'Webbing fill':.762,'Cowling ribbon':1.076})
        for s in (-1.,1.):
            rim=fixture('Sweep on brow',(-.52,.236*s,1.473),(-.27,s*.276,.814),
                    (.388,.018),.417,(1.,.878,.827),along=(1.,-.13*s,.03))
            rim.data.spread=.337
            rim.visible_diffuse=False

    if trial in ('aqua','jade','polar'):
        mirror_enamel(scene,.985,{'jade':.36,'polar':.158}.get(trial,1.))
        if trial=='polar':
            meter_returns(scene,{'Cap flag':1.08,'Cap rim':.761,'Mirror rim':.923},
                  {'Cap flag':(.127,.98,.899),'Mirror cap':(.429,1.,.964)})
        if trial=='jade':
            meter_returns(scene,{'Cap flag':.77,'Mirror cap':.81,'Mirror rim':.97})

def laminate(scene,subtle):
    """Reduce the metallic base response only in the dark blue resin.

    The weave is tied to the object, with tow normals under a smooth
    clear top layer. Do not put weave through sponsor inks or carbon trim.
    """
    from microfinish import linked
    from track_finish import layup,relief
    strength=.55 if subtle else 1.
    changed=0
    for mat in bpy.data.materials:
        if not mat.users or not mat.node_tree or not mat.name.startswith(('Livery.','RB22 •')):continue
        t=mat.node_tree
        p=t.nodes.get('Principled BSDF')
        atlas=next((n for n in t.nodes if n.type=='TEX_IMAGE'and n.image and n.image.name=='circuit.png'),None)
        if not p or not atlas:continue
        mul=lambda a,b:op(t,'MULTIPLY',a,b)
        plus=lambda a,b:op(t,'ADD',a,b)
        sub=lambda a,b:op(t,'SUBTRACT',a,b)
        r,g,b=split(t,atlas.outputs[0])
        mask=mul(ramp(t,sub(b,g),.009,.035),ramp(t,sub(b,r),.021,.047))
        mask=mul(mask,mul(ramp(t,b,.127,.288,1.,0.),ramp(t,r,.025,.073,1.,0.)))
        mask=mul(mask,strength)
        warp,curve,height=layup(t,node(t,'TexCoord',label='Composite • object m').outputs['Object'])
        tilt=sub(plus(mul(warp,.74),mul(curve,.26)),.53)
        for ch,loss in [('Metallic',.621),('Coat Weight',.137)]:
            stock=p.inputs[ch]
            old=linked(p,ch)if stock.is_linked else stock.default_value
            wire(t,p,ch,mul(old,sub(1.,mul(mask,loss))))
        wire(t,p,'Roughness',plus(linked(p,'Roughness'),mul(mask,sub(.029,mul(.061,tilt)))))
        wire(t,p,'Anisotropic',plus(linked(p,'Anisotropic'),mul(mask,.265)))
        wire(t,p,'Normal',relief(t,linked(p,'Normal'),height,.000049,mul(mask,.39),'Resin rich • 2/2 blue carbon'))
        changed+=1
    assert changed
    scene['Indigo composite films']=changed

def calibrate(scene,code,view,trial='salon'):
    if scene.get('Forebody light'):return
    assert scene['Source model SHA-256'] and not scene.get('Uncalibrated')
    if code=='W17':
        if view=='front':front(scene,trial)
        elif view=='cockpit':overhead(scene,trial)
        elif view in ('feature','hero','side'):add_bead(scene)
    if code=='RB22' and view in ('hero','feature','cockpit','front','side') and trial in ('resin','twill'):
        laminate(scene,trial=='resin')
    scene['Forebody light']=trial
    bpy.context.view_layer.update()

def sample(options):
    import track_studio as atelier
    trial=os.environ['ATELIER_SWATCH']
    for code in options.cars:
        for view in options.views:
            sc=atelier.setup(options,code,view)
            if trial!='raw':calibrate(sc,code,view,trial)
            rec=atelier.inventory(sc)
            assert rec['glb']==atelier.digest(options.car)
            if code=='W17' and view in ('front','cockpit'):
                from track_bench import inspect
                inspect(sc)
            fp=options.out/(code+'-finish-'+view+'.png')
            assert fp.parent.name=='profile' and fp.parent.parent.name=='latest' and not fp.is_symlink()
            sc.render.threads_mode='FIXED'
            sc.render.threads=options.threads
            sc.render.filepath=str(fp)
            print('Finish',trial,fp.name,sc.render.resolution_x,sc.cycles.samples,flush=True)
            bpy.ops.render.render(write_still=True)

if __name__=='__main__':
    from track_studio import arguments
    sample(arguments())
