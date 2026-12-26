"""Test-day mark registration, selective finishes and a panned shutter.

The rigs only affect the named survey photographs. Distance estimates use
the fitted camera and a planar approach. They are neither race telemetry
nor measured track construction dimensions.
"""
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
# Intercept at the centre of the car, slope, width, white seam,
# red tile origin at middle span, repeat of either colour, joint shear.
STRIPS={
    'W17':      (1.083,.040,1.247,.243,-.303,2.518,-.117),
    'VCARB-03': (.931,-.043,1.13,.217,-1.603,2.411,-.095),
    'VF-26':    (1.647,-.076,1.155,.215,.445,2.338,-.057),
    'MAC-26':   (.767,-.017,1.158,.222,1.022,2.396,-.067),
}
# Red-to-white crossings read on unobstructed parts of a plane 3.55 mm
# above the ground. Index zero marks the beginning of the first red tile.
SAMPLES={
    'W17':[(0,-.31),(1,2.22),(3,7.21),(4,9.80)],
    'VCARB-03':[(0,-1.60),(2,3.18),(3,5.72),(4,8.04)],
    'VF-26':[(0,.45),(1,2.83),(2,5.08),(3,7.48)],
    'MAC-26':[(-2,-3.79),(-1,-1.37),(0,1.04),(3,8.19)]
}
# Centre of exposure is still the calibrated mid-frame. The travel rather
# than the shutter time and velocity separately is observable in one image.
TRAVEL={'A526':(51.,520),'FW48':(59.,2230),'VCARB-03':(52.,948),
        'VF-26':(49.,1280),'MAC-26':(49.,1160)}
# Scene-linear camera flare, calibrated with an AgX step wedge. White and
# camera exposure are held fixed. No screen-space mask is applied.
# This is a lens estimate from the darkest available samples.
VEIL={'FW48':(.0128,.0176,.0213),'A526':(.0074,.0083,.0107)}
BUMPS=('W17','MCL40','A526','FW48','VCARB-03','VF-26','MAC-26')


def spec(code,view):
    if view!='survey' or code not in BUMPS:return
    def digest(file):
        return sha256((HERE/file).read_bytes()).hexdigest()
    info=dict(sources={p:digest(p) for p in ('track_test_surface.py','track_daylight.py',
                         'track_shutter.py','support_views.json')})
    if code in VEIL:info['flareLinear']=list(VEIL[code])
    if code in STRIPS:
        row=STRIPS[code]
        info['tiles']=list(row)
        info['anchors']=[list(a) for a in SAMPLES[code]]
        info['junctionMAEm']=round(sum(abs(row[4]+row[5]*i-x) for i,x in SAMPLES[code])/len(SAMPLES[code]),5)
    if code in TRAVEL:
        speed,fps=TRAVEL[code]
        info.update(speedMPS=speed,reciprocal=fps,travelMM=round(speed/fps*1000,5))
    if code=='A526':
        info.update(line=[.767,1.664,.029],repeat=.937,origins=[.616,.147],block=.461)
    return info


def kerb(stage,code):
    y,m,w,edge,zero,step,slope=STRIPS[code]
    seam,=[o for o in stage.objects if o.name.startswith('Kerb • seam')]
    pieces=[o for o in stage.objects if o.name.startswith('Kerb tile')]
    pieces.sort(key=lambda ob:ob.data.vertices[0].co.x)
    assert len(pieces)==24
    def register(obj,x0,x1,inner,outer):
        for p,(s,t) in zip(obj.data.vertices,((x0,inner),(x0,outer),(x1,inner),(x1,outer)),strict=True):
            x=s+slope*(t-.5*(w+edge))
            p.co=(x,y+t+m*x,.00355)
        obj.data.update()
    register(seam,-34.,34.,0.,edge)
    for j,o in enumerate(pieces,-13):
        red=o.material_slots[0].material.name.startswith('Carmine')
        assert red==(j%2==0)
        register(o,zero+j*step+.0014,zero+(j+1)*step-.0014,edge,w)


def timing(stage,recipe):
    x0,x1,dx=recipe['line']
    def rectangle(obj,start,end,a,b):
        for p,(x,y) in zip(obj.data.vertices,((start,a),(end,a),(end,b),(start,b)),strict=True):
            p.co.x=x+dx*y
            p.co.y=y
        obj.data.update()
    paint,=[o for o in stage.objects if o.name.startswith('Timing stripe')]
    rectangle(paint,x0,x1,-3.,16.)
    cells=sorted([o for o in stage.objects if o.name.startswith('Timing block')],
                 key=lambda o:(o.data.vertices[0].co.y,o.data.vertices[0].co.x))
    assert len(cells)==72
    for i,o in enumerate(cells):
        col=i%2
        x=(.936,1.295)[col]
        y=recipe['origins'][col]+(i//2-6)*recipe['repeat']
        if y< -3. or y>16.:
            o.hide_render=True
            continue
        rectangle(o,x,x+.20,y,min(16.,y+recipe['block']))


def install(scene,car,view):
    code=car.code.replace(' ','-')
    recipe=spec(code,view)
    if not recipe:return
    stage=scene.collection.children['Survey • '+car.id]
    if code in STRIPS:kerb(stage,code)
    if code=='A526':timing(stage,recipe)
    film(stage,scene,code)
    if code in VEIL:
        view=scene.view_settings
        view.use_curve_mapping=True
        curve=view.curve_mapping
        curve.black_level=tuple(-x for x in VEIL[code])
        curve.white_level=(1.,1.,1.)
        curve.update()
        assert all(abs(x+y)<1.e-6 for x,y in zip(VEIL[code],curve.black_level))
    if code in TRAVEL:
        from track_shutter import pan,check
        wheels(scene,car,code)
        pan(scene,car,stage,*TRAVEL[code])
        recipe['pose']=check(scene,car)
    return recipe


def film(stage,scene,code):
    from photography import node,arithmetic as op,split,wire
    from microfinish import linked,ramp,vec
    from track_finish import blend
    body=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    seen=set()
    def get(label):
        v=b.inputs[label]
        return linked(b,label) if v.is_linked else v.default_value
    def mul(u,v):return op(t,'MULTIPLY',u,v)
    def add(u,v):return op(t,'ADD',u,v)
    def sub(u,v):return op(t,'SUBTRACT',u,v)
    def lerp(u,v,w):return add(mul(u,sub(1.,w)),mul(v,w))
    def tint(c,gain):return vec(t,'MULTIPLY',c,gain)
    def level(key,scale):wire(t,b,key,mul(get(key),scale))
    def target(key,amount,value):wire(t,b,key,lerp(get(key),value,amount))
    def window(p,a,b,s):return mul(ramp(t,p,a-s,a),ramp(t,p,b,b+s,1.,0.))
    def bind(mat):
        nonlocal t,b
        t=mat.node_tree
        b=t.nodes.get('Principled BSDF')
        assert b
    t=b=None

    # Reflections of the sky opening and overhead track furniture.
    # World-space area sources, never painted highlights.
    from photography import fixture
    if code=='W17':
        sky=fixture('Pit light • cloud window',(.41,-1.171,3.83),(-2.18,-.063,.43),
                (3.21,.97),163,(.49,.694,1.),along=(1.,2.04,.15))
        rail=fixture('Pit light • fascia',(1.684,.884,3.07),(-1.723,-.048,.526),
                (3.07,1.01),52,(.73,.831,1.),along=(1.,-.34,.05))
        tip=fixture('Pit light • sky extension',(.075,-2.413,3.312),(-2.393,-.087,.376),
                    (2.,1.18),87,(.581,.806,1.),along=(1.,1.13,1.21))
        sky.visible_diffuse=rail.visible_diffuse=tip.visible_diffuse=False
    if code=='MAC-26':
        fixture('Pit light • paddock roof',(4.12,-1.818,2.213),(.59,-.216,.687),
                (2.94,.856),62,(.81,.921,1.),along=(0.,1.,.16))

    # Replace the very uniform grey binder with the observed relative
    # return of the pit lane, without resampling or baking a background.
    gain={'A526':.907,'FW48':1.079,'VCARB-03':1.147,'VF-26':1.389,'MAC-26':1.148}
    if code in gain:
        pitch=next(o for o in stage.objects if o.name.startswith('Course • riding surface'))
        bind(pitch.material_slots[0].material)
        base=get('Base Color')
        if code=='MAC-26':
            x,y,_=split(t,node(t,'TexCoord',label='Macadam').outputs['Object'])
            track=ramp(t,add(y,mul(.017,x)),1.859,2.042)
            base=blend(t,track,tint(base,(1.08,.951,.713)),tint(base,(.608,.674,.712)))
        wire(t,b,'Base Color',vec(t,'SCALE',base,gain[code]))

    for i,group in enumerate(body.children):
        if i>7:break
        for ob in group.objects:
            if ob.type!='MESH' or not ob.material_slots:continue
            slot=ob.material_slots[0]
            m=slot.material
            if not m:continue
            name=m.name.removeprefix('Tracer • ')
            if name.startswith('Signal red') and code=='FW48' and m.name not in seen:
                seen.add(m.name)
                bind(m)
                x,y,z=split(t,node(t,'TexCoord',label='Rear impact structure').outputs['Object'])
                ris=mul(window(x,2.435,2.448,.003),window(z,.282,.391,.004))
                ris=mul(ris,window(y,-.05,.05,.01))
                target('Emission Strength',ris,16.7)
                continue
            if name.startswith('Twill carbon') and m.name not in seen:
                seen.add(m.name)
                bind(m)
                if code=='MAC-26' and i==7 and m.name.startswith('Tracer • '):
                    edge_traces(m,False)
                level('Roughness',.79 if code!='A526' else .861)
                level('Specular IOR Level',1.21)
                wire(t,b,'Base Color',vec(t,'SCALE',get('Base Color'),1.38))
                continue
            if not name.startswith('Livery.') and ' • Session finish ' not in name:continue
            onWing=i in (1,2)
            if code=='A526' and not onWing:continue
            if not m.name.startswith('Tracer • ') and ' • Session finish ' not in m.name:
                # Retain the stock material on other objects, including
                # wheel covers and dry, stationary inspection views.
                m=m.copy()
                slot.link='OBJECT'
                slot.material=m
                m.name=code+' • Test finish '+str(i)
            bind(m)
            colour=get('Base Color')
            r,g,blue=split(t,colour)
            pale=ramp(t,op(t,'MINIMUM',r,op(t,'MINIMUM',g,blue)),.381,.691)
            low=ramp(t,op(t,'MAXIMUM',r,op(t,'MAXIMUM',g,blue)),.046,.353,1.,0.)
            if onWing:
                # Matte black carriers and ink remain darker than the
                # main clear-coated fuselage throughout the turn.
                reflect={'VCARB-03':.118,'MAC-26':.437,'FW48':.352,'VF-26':.161,
                         'MCL40':.174,'W17':.257,'A526':.311}[code]
                level('Specular IOR Level',reflect)
                level('Coat Weight',reflect)
                dark={'VCARB-03':.568,'VF-26':.515,'MCL40':.413,'FW48':.86,
                      'W17':.741,'MAC-26':.549,'A526':.736}[code]
                colour=vec(t,'SCALE',colour,lerp(1.,dark,low))
            if code in ('MAC-26','VF-26','VCARB-03'):
                # Differentiate white ink from silver flake. Avoid
                # desaturating the red transfer or the yellow nose tip.
                strength=(.035 if onWing else .847) if code!='VCARB-03' else (0. if onWing else .225)
                ice=(.893,.96,1.,1.) if code=='MAC-26' else (.921,.943,.95,1.)
                white=mul(pale,strength)
                colour=blend(t,white,colour,ice)
                target('Metallic',white,.131)
                target('Roughness',white,.237)
                if not onWing:
                    colour=vec(t,'SCALE',colour,lerp(1.,.474,low))
                    level('Coat Weight',sub(1.,mul(.474,low)))
                    level('Specular IOR Level',sub(1.,mul(.383,low)))
                if code=='MAC-26':
                    x,y,z=split(t,node(t,'TexCoord',label='Flow fixture • m').outputs['Object'])
                    gap=op(t,'ABSOLUTE',y)
                    if i==2:
                        # Preserve the complete lettering on the upper
                        # foil. Separate its silver field from the dark
                        # lower leading edge using two physical seams.
                        rail=mul(ramp(t,gap,.527,.549,1.,0.),ramp(t,z,.699,.752))
                        height=add(x,mul(.038,mul(gap,gap)))
                        upper=ramp(t,height,2.241,2.375)
                        ice=blend(t,upper,(.706,.759,.861,1.),(.165,.213,.282,1.))
                        white_side=ramp(t,r,.04,.443)
                        field=blend(t,white_side,colour,ice)
                        off=mul(rail,ramp(t,sub(r,g),.077,.248))
                        field=blend(t,off,field,(.01,.012,.021,1.))
                        ledge=ramp(t,height,2.078,2.104,1.,0.)
                        rule=window(height,2.156,2.166,.002)
                        field=blend(t,op(t,'MAXIMUM',ledge,rule),field,(.0028,.005,.009,1.))
                        colour=blend(t,rail,colour,field)
                        target('Metallic',rail,.404)
                        target('Roughness',rail,.243)
                    if i==4:
                        # Left of the viewer is the white half of this
                        # asymmetric car. Only the photographed (+Z in
                        # vehicle coordinates) wrap is constrained here.
                        distance=sub(.60,z)
                        boundary=add(-.54772,mul(distance,add(1.09372,mul(1.38352,distance))))
                        roll=ramp(t,sub(x,boundary),-.0012,.0012,1.,0.)
                        over=mul(roll,mul(window(z,.172,.613,.014),window(gap,.264,.766,.021)))
                        colour=blend(t,over,colour,(.0016,.0032,.0047,1.))
                        target('Metallic',over,.132)
                        target('Roughness',over,.216)
                        target('Coat Weight',over,.074)
                        target('Specular IOR Level',over,.092)
                    if i in (3,4,7):
                        # Preserve the existing streak-density map. Only
                        # the green dye responds to the excitation term.
                        dye=mul(ramp(t,sub(g,blue),.016,.179),ramp(t,sub(g,r),.017,.258))
                        edge=mul(dye,mul(ramp(t,gap,.481,.609),ramp(t,z,.21,.313,1.,0.)))
                        colour=blend(t,edge,colour,tint(colour,(.73,1.412,1.054)))
                        wire(t,b,'Emission Color',(.011,.882,.023,1.))
                        wire(t,b,'Emission Strength',mul(edge,.063))
            if code=='W17' and not onWing:
                silver=mul(ramp(t,r,.096,.283),ramp(t,sub(blue,r),.093,.207,1.,0.))
                colour=blend(t,silver,colour,tint(colour,(1.034,1.097,1.212)))
                target('Metallic',silver,.829)
                target('Roughness',silver,.176)
                if i==0:
                    # Keep the thin turquoise transfer under the white
                    # carrier line separate from the aluminium beneath.
                    x,y,z=split(t,node(t,'TexCoord',label='Silver nose • m').outputs['Object'])
                    guide=mul(window(x,-2.15,-1.349,.01),window(y,-.082,.082,.005))
                    guide=mul(guide,ramp(t,z,.432,.49))
                    cyan=mul(guide,mul(ramp(t,sub(g,r),.009,.031),ramp(t,sub(blue,r),.004,.019)))
                    colour=blend(t,cyan,colour,(.0014,.456,.564,1.))
                    target('Metallic',cyan,.068)
                    target('Roughness',cyan,.242)
                    target('Specular IOR Level',cyan,.164)
                    target('Coat Weight',cyan,.085)
            if code=='FW48':
                ultramarine=mul(ramp(t,sub(blue,r),.034,.135),ramp(t,r,.052,.128,1.,0.))
                colour=blend(t,ultramarine,colour,tint(colour,(.791,1.093,1.32)))
                target('Metallic',ultramarine,.246)
                target('Roughness',ultramarine,.231)
                level('Coat Weight',.387)
                level('Specular IOR Level',.321)
            if code=='MCL40':
                orange=mul(ramp(t,sub(r,g),.115,.371),ramp(t,sub(g,blue),.035,.154))
                colour=blend(t,orange,colour,tint(colour,(1.472,1.144,.042)))
                target('Metallic',orange,.075)
                target('Specular IOR Level',orange,.173)
                target('Coat Weight',orange,.073)
                if i==5:
                    x,y,z=split(t,node(t,'TexCoord',label='Roll hoop • intake cowl').outputs['Object'])
                    lateral=op(t,'ABSOLUTE',y)
                    # The fluorescent shoulders meet the silver crown
                    # behind the carbon mouth, clear of the intake vanes.
                    spread=sub(add(lateral,.002),mul(.626,sub(z,.784)))
                    bib=mul(ramp(t,spread,.131,.139),window(z,.704,.918,.01))
                    bib=mul(bib,window(x,.278,.663,.004))
                    colour=blend(t,bib,colour,blend(t,pale,(.81,.114,.0004,1.),colour))
                    target('Roughness',bib,.268)
                    target('Metallic',bib,.102)
                    throat=mul(window(z,.823,.925,.008),window(x,.126,.399,.009))
                    throat=mul(throat,window(y,-.153,.153,.004))
                    throat=mul(throat,sub(1.,bib))
                    colour=blend(t,throat,colour,(.0019,.0024,.0036,1.))
                    target('Metallic',throat,.073)
                    target('Specular IOR Level',throat,.328)
                    target('Coat Weight',throat,.09)
                    collar=mul(window(z,.937,1.015,.007),window(x,.129,.465,.015))
                    collar=mul(collar,window(y,-.184,.184,.003))
                    colour=blend(t,collar,colour,(.278,.299,.344,1.))
                    target('Metallic',collar,.682)
                    target('Roughness',collar,.173)
            wire(t,b,'Base Color',colour)
            if code=='MAC-26' and i==7 and m.name.startswith('Tracer • '):edge_traces(m,True)



def wheels(scene,car,code):
    """Outboard paints in the spindle's radial frame, in metres.

    Keep the exposed holes between the individual spokes. In the photograph
    they can merge during the exposure. No drum cap or projected image.
    Object-linked paint leaves shared brake and suspension materials intact.
    """
    import math
    from photography import node,wire,split,arithmetic as op
    from track_finish import blend
    from microfinish import linked,vec,ramp
    body=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    def mul(a,d):return op(t,'MULTIPLY',a,d)
    def add(a,d):return op(t,'ADD',a,d)
    def sub(a,d):return op(t,'SUBTRACT',a,d)
    def mix(a,d,w):return add(a,mul(w,sub(d,a)))
    def direct(key,value,weight):
        source=linked(b,key) if b.inputs[key].is_linked else b.inputs[key].default_value
        wire(t,b,key,mix(source,value,weight))
    def band(a,d,s=.003):return mul(ramp(t,r,a-s,a),ramp(t,r,d,d+s,1.,0.))
    def grey(v):return (v,v*1.064,v*1.117,1.)
    def paint(coverage,colour,metal,rough):
        nonlocal base
        base=blend(t,coverage,base,colour)
        direct('Metallic',metal,coverage)
        direct('Roughness',rough,coverage)
    colour={
        'VCARB-03':((.293,.285,.019,1.),(.058,.071,.102,1.),(.25,.288,.326,1.)),
        'VF-26':((.114,.197,.019,1.),grey(.016),grey(.024)),
        'MAC-26':((.126,.003,.006,1.),grey(.0021),grey(.006)),
        'A526':((.012,.089,.003,1.),grey(.003),grey(.015)),
        'FW48':((.136,.183,.024,1.),grey(.046),grey(.039)),
    }
    cap,blade,lip=colour[code]
    for i,g in enumerate(list(body.children)[8:12]):
        front=i<2
        side=1. if i%2==0 else -1.
        a=math.radians(2.85 if front else 1.35)
        touched=set()
        for ob in g.objects:
            if ob.type!='MESH':continue
            slot=ob.material_slots[0]
            label=slot.material.name
            family='Livery' if ' • Session finish ' in label else label.split('.')[0]
            if family not in ('Slick','Livery','Anodised alloy','Machined alloy'):continue
            touched.add(family)
            m=slot.material.copy()
            slot.link='OBJECT'
            slot.material=m
            t=m.node_tree
            b=t.nodes.get('Principled BSDF')
            base=linked(b,'Base Color') if b.inputs['Base Color'].is_linked else tuple(b.inputs['Base Color'].default_value)
            x,y,z=split(t,node(t,'TexCoord',label='Spindle datum • m').outputs['Object'])
            dx=sub(x,car.front*.001 if front else 1.745)
            dy=sub(mul(y,side),.784 if front else .744)
            dz=sub(z,.353 if front else .355)
            h=sub(mul(dz,math.cos(a)),mul(dy,math.sin(a)))
            r=op(t,'SQRT',add(mul(dx,dx),mul(h,h)))
            depth=add(mul(dz,math.sin(a)),mul(dy,math.cos(a)))
            face=ramp(t,depth,.108 if front else .148,.12 if front else .16)
            if family=='Slick':
                if code in ('VCARB-03','VF-26'):
                    # Words and the checker are differently dense transfers.
                    # Keep the lettering relief even in the worn cells.
                    red,green,blue=split(t,base)
                    hue=sub(op(t,'MINIMUM',red,green),blue)
                    ink=ramp(t,hue,.0041,.039)
                    check=ramp(t,op(t,'ABSOLUTE',dx),.126,.174)
                    gain=mix(.536,.041 if code=='VF-26' else .019,check)
                    inkpaint=vec(t,'SCALE',base,gain)
                    base=blend(t,ink,base,inkpaint)
                if code=='FW48':
                    red,green,blue=split(t,base)
                    bright=ramp(t,sub(red,op(t,'MAXIMUM',green,blue)),.007,.048)
                    base=blend(t,bright,base,vec(t,'SCALE',base,.071))
                level={'MAC-26':.434,'VF-26':.725,'VCARB-03':.612,'A526':2.99,'FW48':3.14}[code]
                base=vec(t,'SCALE',base,mix(1.,level,face))
            else:
                nut=mul(face,band(.014,.043,.0015))
                crown=mul(face,band(.0,.025 if code in ('VCARB-03','MAC-26') else .011,.0015))
                # Paint down to the bottom of the sealed forged well. The
                # return sits at most 39 mm behind the outer lip. The
                # fixed caliper and the disc have separate material slots.
                recess=ramp(t,depth,.092 if front else .133,.099 if front else .14)
                broad=mul(recess,band(.052,.143))
                barrel=mul(face,band(.151,.232))
                bead=mul(face,band(.222,.245,.0013))
                if code=='VCARB-03':
                    blade=blend(t,face,(.233,.303,.443,1.),colour[code][1])
                paint(broad,blade,.247 if code=='VCARB-03' else .561,.284)
                paint(nut,grey(.009 if code!='A526' else .002),.616,.397)
                paint(crown,cap,.521,.252)
                if code=='FW48' and family=='Livery':
                    # The lettering is on the recessed disc only.
                    red,green,blue=split(t,base)
                    ink=mul(barrel,ramp(t,op(t,'MAXIMUM',red,op(t,'MAXIMUM',blue,green)),.059,.252))
                    colour_shift=blend(t,ramp(t,sub(green,red),.023,.143),(.585,.673,.861,1.),(.029,.197,.103,1.))
                    base=blend(t,ink,base,colour_shift)
                if code=='FW48':
                    paint(mul(face,band(.041,.045,.0007)),(.783,.002,.0007,1.),.09,.238)
                if code in ('VCARB-03','MAC-26','VF-26'):
                    paint(barrel,grey(.0038 if code!='VF-26' else .0087),.367,.331)
                if code=='VCARB-03':
                    paint(mul(face,band(.212,.223,.0012)),(.34,.361,.398,1.),.22,.225)
                    paint(mul(face,band(.153,.158,.0007)),grey(.051),.451,.227)
                paint(bead,lip,.17 if code=='VCARB-03' else .64,.207)
                paint(mul(face,band(.239,.241,.00046)),grey(.392),.78,.156)
                if code!='FW48':paint(mul(face,band(.042,.046,.0006)),grey(.019),.619,.198)
                paint(mul(face,band(.012,.0137,.00038)),grey(.107),.739,.176)
            wire(t,b,'Base Color',base)
        if len(touched)!=4:raise ValueError(('Wheel finish fields',code,g.name,touched))


def edge_traces(mat,fin):
    """The fluorescent stripe runs rearward on the floor, not on the tyre."""
    from photography import node,arithmetic as op,split,wire,noise
    from microfinish import linked,ramp
    from track_finish import blend
    t=mat.node_tree
    b=t.nodes['Principled BSDF']
    def add(a,c):return op(t,'ADD',a,c)
    def mul(a,c):return op(t,'MULTIPLY',a,c)
    def sub(a,c):return op(t,'SUBTRACT',a,c)
    x,y,z=split(t,node(t,'TexCoord',label='Test paint • local').outputs['Object'])
    y=op(t,'ABSOLUTE',y)
    lift=mul(.124,ramp(t,x,-.391,.641))
    stream=add(y,lift)
    q=node(t,'CombineXYZ')
    wire(t,q,'X',mul(x,.657))
    wire(t,q,'Y',mul(stream,23.1))
    wire(t,q,'Z',mul(z,37.7))
    grain=noise(t,q.outputs[0],6.57,3.51,.559)
    uptake=ramp(t,grain,.406,.739)
    if fin:
        # The test did not coat the entire vertical sponsor face.
        x0=sub(x,mul(.417,sub(uptake,.472)))
        tip=ramp(t,x0,-.755,-.412)
        lin=mul(ramp(t,z,.204,.34,1.,0.),ramp(t,y,.646,.748))
        spread=mul(mul(lin,tip),ramp(t,x,-.53,-.295,1.,0.))
    else:
        up=split(t,node(t,'NewGeometry').outputs['Normal'])[2]
        veil=mul(ramp(t,z,.089,.107),ramp(t,z,.124,.152,1.,0.))
        veil=mul(veil,ramp(t,up,.12,.886))
        ramp_start=add(.566,mul(.119,ramp(t,x,-.866,-.336)))
        left=ramp(t,sub(add(stream,mul(.063,grain)),ramp_start),-.217,.034)
        right=ramp(t,stream,.811,.884,1.,0.)
        streak=sub(x,mul(.673,sub(uptake,.45)))
        scale=mul(ramp(t,x,-1.091,-.972),ramp(t,streak,-.399,.472,1.,0.))
        spread=mul(mul(left,right),mul(scale,veil))
    dye=mul(spread,add(.18,mul(.662,uptake)))
    wire(t,b,'Base Color',blend(t,dye,linked(b,'Base Color'),(.012,.819,.017,1.)))
    tint=b.inputs['Emission Strength']
    old=linked(b,'Emission Strength') if tint.is_linked else tint.default_value
    wire(t,b,'Emission Color',(.018,.971,.028,1.))
    wire(t,b,'Emission Strength',add(old,mul(dye,.104)))
    for key,target in [('Metallic',.058),('Roughness',.206)]:
        value=b.inputs[key]
        val=linked(b,key) if value.is_linked else value.default_value
        wire(t,b,key,add(val,mul(dye,sub(target,val))))
