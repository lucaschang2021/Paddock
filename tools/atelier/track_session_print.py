"""Removable GP and test-session finishes.

The car keeps the studio driver's number and camera. Registration is in
part space in metres. Both handed transfers use the same developed station
lines. No reference image, lens, screen coordinate or view vector is used.
"""
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
ART='c5754f7d966adea2b69f01b3585478d24aba04caf4a22388e7ca8c30ed2ae351'
HAAS='a2ccdcdbe0e1fcbb6b0280dbb8afdf01d777a605b508e23a39da8b5067fb12ca'
# A global display transform per physical exposure. All materials,
# the horizon and tarmac pass through the same transform.
DISPLAY={
    'haas':('AgX','AgX - High Contrast',.0),
    'mclaren':('Khronos PBR Neutral','None',.35),
    'redbull':('AgX','AgX - Medium High Contrast',.0),
    'rb':('Khronos PBR Neutral','None',.22),
}
SLOTS={
    'redbull':(2,3,4,5),
    'mclaren':(0,2,3,4,5),
    'haas':(1,2),
    'rb':(0,1,2,5,8,9,10,11),
}


def edition(team,view):
    if team=='audi' and view in ('angle','survey'):
        return dict(groups=[3,4],display=None,source=sha256(Path(__file__).read_bytes()).hexdigest(),
                    plate=None,keylineMM=2.7)
    if view!='survey' or team not in SLOTS:
        return None
    return dict(groups=list(SLOTS[team]),display=list(DISPLAY[team]),source=sha256(Path(__file__).read_bytes()).hexdigest(),
                plate={'redbull':ART,'haas':HAAS}.get(team))


def finish(t,car,group,stock):
    team=car.id
    from photography import arithmetic, node, wire, split
    from microfinish import linked, ramp
    from track_finish import blend

    bsdf=t.nodes['Principled BSDF']
    def op(kind,a,b=0):return arithmetic(t,kind,a,b)
    def mul(*terms):
        v=terms[0]
        for q in terms[1:]:v=op('MULTIPLY',v,q)
        return v
    def add(*terms):
        v=terms[0]
        for q in terms[1:]:v=op('ADD',v,q)
        return v
    def multadd(a,k,c):return add(mul(a,k),c)
    def clip(v,lo,hi,d=.002):
        return mul(ramp(t,v,lo-d,lo+d),ramp(t,v,hi-d,hi+d,1.,0.))
    def tune(key,factor,target):
        s=bsdf.inputs[key]
        original=linked(bsdf,key) if s.is_linked else float(s.default_value)
        wire(t,bsdf,key,add(original,mul(factor,op('SUBTRACT',target,original))))
    xyz=node(t,'TexCoord',label='Body datum • m').outputs['Object']
    x,s,z=split(t,xyz)
    y=op('ABSOLUTE',s)
    base=linked(bsdf,'Base Color')
    r,g,b=split(t,base)
    carbon=(.004,.005,.0075,1.)
    def print_haas(under,title,u,v,block,box):
        x0,y0,w,h=box
        uv=node(t,'CombineXYZ')
        wire(t,uv,'X',multadd(u,w/1536,x0/1536))
        wire(t,uv,'Y',multadd(v,h/1152,1.-(y0+h)/1152))
        ink=node(t,'TexImage',image=stock,extension='CLIP',label=title)
        wire(t,ink,'Vector',uv.outputs[0])
        weight=mul(block,ink.outputs['Alpha'],clip(u,-.001,1.001),clip(v,-.001,1.001))
        return blend(t,weight,under,ink.outputs['Color'])
    if team=='mclaren':
        # Use the same papaya ink on the upper face, long side returns
        # and rear wordmark. Leave carbon and black lettering untouched.
        colour=op('SUBTRACT',r,b)
        print_area=mul(ramp(t,colour,.193,.431),ramp(t,r,.32,.608))
        base=blend(t,print_area,base,(.997,.207,.0021,1.))
        tune('Roughness',print_area,.277)
        tune('Coat Weight',print_area,.742)
        tune('Metallic',print_area,.055)
    if team=='audi':
        # The narrow pale keyline around the black transfer is visible
        # from the front and rear. Recover it from the existing vector
        # print's boundary on each developed chart. No second bitmap.
        import math
        from microfinish import vec
        albedo=t.nodes['Image Texture']
        atlas=albedo.image
        if not atlas.name.startswith('circuit.') or tuple(atlas.size)!=(8192,8192) or albedo.inputs[0].is_linked:
            raise ValueError('R26 flank layout changed')
        left=group==3
        u0,v0,u1,v1=((4584,1774,5373,2099) if left else (3416,735,3731,1496))
        uv=node(t,'TexCoord',label='Revolut • developed stock').outputs['UV']
        u,v,_=split(t,uv)
        shape=mul(clip(mul(u,8192.),u0,u1,.66),clip(mul(v,8192.),8192-v1,8192-v0,.66))
        value=split(t,albedo.outputs[0])[1]
        near=value
        # 1,260 × 1,027 texels per metre. The other chart turns by 90°.
        du,dv=(.15385,.12536) if left else (.12536,.15385)
        for i in range(8):
            a=math.tau*i/8
            n=node(t,'TexImage',image=atlas,label='Keyline • '+str(i+1))
            wire(t,n,0,vec(t,'ADD',uv,(.0027*du*math.cos(a),.0027*dv*math.sin(a),0.)))
            near=op('MINIMUM',near,split(t,n.outputs[0])[1])
        halo=mul(shape,ramp(t,value,.048,.319),ramp(t,near,.029,.203,1.,0.))
        # Keep the silver externally reflective under a narrow coat. The
        # dark print and white outline have separate dielectric responses.
        silver=mul(ramp(t,g,.125,.28),ramp(t,op('ABSOLUTE',op('SUBTRACT',r,g)),.025,.101,1.,0.))
        grey=vec(t,'SCALE',base,.314)
        base=blend(t,silver,base,grey)
        tune('Roughness',silver,.431)
        tune('Coat Roughness',silver,.227)
        tune('Coat Weight',silver,.432)
        base=blend(t,halo,base,(.96,.97,.99,1.))
        tune('Roughness',halo,.312)
        tune('Metallic',halo,.015)
        tune('Coat Weight',halo,.62)
    elif group==1:
        # The carbon leading plane and the two upper painted strips must
        # read as separate blades, especially around the outer fillet.
        y2=mul(y,y)
        u=add(x,mul(y2,-.375))
        width=clip(y,.119,.636,.009)
        main=mul(width,ramp(t,u,-2.601,-2.584,1.,0.))
        if team=='rb':
            key=mul(width,ramp(t,u,-2.504,-2.473,1.,0.))
            stripe=mul(clip(u,-2.604,-2.48,.012),clip(y,.218,.514,.046))
            ink=op('SUBTRACT',r,g)
            # Window for the small red-on-white word on the middle blade.
            mask=mul(key,op('SUBTRACT',1.,stripe),ramp(t,ink,.018,.27,1.,0.))
            main=op('MAXIMUM',main,mask)
        if team=='haas':
            # The two GR letters straddle the slot. Paint on the real blades
            # only, leaving the 3-D light gap open. No raised decal polygons.
            region=mul(width,clip(u,-2.643,-2.309,.006))
            base=blend(t,region,base,carbon)
            flash=mul(width,clip(u,-2.588,-2.385,.003))
            base=blend(t,flash,base,(.872,.882,.893,1.))
            line=multadd(u,1/.219,2.600/.219)
            base=print_haas(base,'GR • upper linkage',add(.5,mul(-1.,op('SIGN',s),multadd(y,1/.451,-.377/.451))),
                            line,flash,(16,365,1497,352))
            # White wordmark on the red *inboard* face. The strut and the
            # outboard partner mark are beyond this normal/height window.
            ny=split(t,node(t,'NewGeometry').outputs['Normal'])[1]
            cheek=mul(clip(y,.607,.675),ramp(t,z,.201,.244),ramp(t,mul(s,ny),-.366,-.211,1.,0.))
            base=blend(t,cheek,base,(.542,.0009,.015,1.))
            shoulder=add(z,mul(x,-.166),-.687)
            a=multadd(x,1/.305,2.505/.305)
            direction=op('SIGN',s)
            u0=add(.5,mul(direction,add(a,-.5)))
            base=print_haas(base,'Mphasis • inboard',u0,add(.5,mul(shoulder,1/.086)),
                            cheek,(16,16,1008,320))
            main=mul(main,ramp(t,u,-2.65,-2.621,1.,0.))
        main=op('MAXIMUM',main,ramp(t,y,.736,.766))
        base=blend(t,main,base,carbon)
        tune('Metallic',main,.049)
        tune('Roughness',main,.306)
        tune('Coat Weight',main,.315)
    elif group>=8:
        # The narrow silver turn on the instrumented wheel is much smaller
        # than the complete white annulus of the showroom wheel. Use the
        # inclined hub centre, independent of steering and spin.
        import math
        from track_test_tyres import annulus
        rear=group>9
        caster=math.radians(1.35 if rear else 2.85)
        dx=add(x,-1.745 if rear else -.001*car.front)
        dy=add(y,-.744 if rear else -.784)
        dz=add(z,-.355 if rear else -.353)
        h=add(mul(dz,math.cos(caster)),mul(dy,-math.sin(caster)))
        radius=mul(op('SQRT',add(mul(dx,dx),mul(h,h))),1000.)
        face=ramp(t,dy,.16 if rear else .114,.167 if rear else .121)
        disc=mul(face,annulus(t,radius,182.,34.5,1.55))
        turned=mul(face,annulus(t,radius,201.3,5.8,1.07))
        base=blend(t,disc,base,(.024,.031,.048,1.))
        base=blend(t,turned,base,(.593,.716,.797,1.))
        tune('Metallic',disc,.583)
        tune('Roughness',disc,.272)
        tune('Coat Weight',disc,.31)
    elif team=='rb' and group in (0,5):
        # Change only the stock ink, retaining the sun-disc and charging
        # bull boundaries, the blue flanks and the white sponsor field.
        blue=op('SUBTRACT',g,b)
        red=op('SUBTRACT',r,g)
        sun=mul(ramp(t,blue,.033,.173),ramp(t,red,.059,.17),ramp(t,r,.24,.65))
        carmine=mul(ramp(t,red,.13,.37),ramp(t,g,.017,.17,1.,0.))
        area=clip(x,-2.944,-2.021) if group==0 else clip(x,-.05,1.42)
        if group==5:area=mul(area,ramp(t,z,.475,.574))
        ink=mul(area,op('MAXIMUM',sun,carmine))
        base=blend(t,mul(sun,area),base,(1.,.395,.0005,1.))
        base=blend(t,mul(carmine,area),base,(.65,.0002,.0088,1.))
        tune('Metallic',ink,.008)
        tune('Roughness',ink,.247)
        tune('Coat Weight',ink,.325)
        tune('Specular IOR Level',ink,.296)
    elif team=='redbull' and group==2:
        # Event-specific rear face. The studio and baseline still carry
        # Gate. Continue the same white keyline over the slot between flaps.
        span=multadd(s,-1./.904,.5)
        bend=add(x,mul(y,y,-.018))
        across=multadd(bend,1./.223,-2.151/.223)
        stock_area=mul(clip(bend,2.148,2.382,.004),clip(y,-.1,.507,.009),
                       ramp(t,z,.785,.813))
        uv=node(t,'CombineXYZ')
        wire(t,uv,'X',multadd(span,1504./1536,16./1536))
        wire(t,uv,'Y',multadd(across,384./1472,1072./1472))
        ink=node(t,'TexImage',image=stock,extension='CLIP',label='Rear • Red Bull')
        wire(t,ink,'Vector',uv.outputs[0])
        paint=mul(stock_area,clip(across,-.002,1.002),ink.outputs['Alpha'])
        base=blend(t,stock_area,base,(.0037,.0061,.0238,1.))
        base=blend(t,paint,base,ink.outputs['Color'])
        tune('Roughness',stock_area,.315)
        tune('Coat Weight',stock_area,.498)
        tune('Metallic',stock_area,.031)
    elif group==2:
        # The inner face and lower return of each end fence are uncovered
        # laminate. Keep all the wrap on the outward sponsor face.
        _,ny,nz=split(t,node(t,'NewGeometry').outputs['Normal'])
        inside=mul(ramp(t,y,.526,.545),ramp(t,mul(ny,s),-.311,-.055,1.,0.))
        q=mul(y,y,3.22)
        joint={'mclaren':(2.15,.016),'haas':(2.159,.008),'rb':(2.142,.023)}[team]
        lip=op('SUBTRACT',x,multadd(q,joint[1],joint[0]))
        lower=mul(ramp(t,lip,-.012,-.001,1.,0.),ramp(t,y,.528,.554,1.,0.),
                  ramp(t,z,.642,.708))
        # Do not turn a grey specular streak into white paint. A short
        # painted toe can remain after the masking line on the mainplane.
        plain=op('MAXIMUM',inside,lower)
        if team=='haas':
            red=op('SUBTRACT',r,g)
            plain=op('MAXIMUM',inside,mul(lower,ramp(t,red,.04,.33,1.,.29)))
        base=blend(t,plain,base,carbon)
        slot=mul(ramp(t,y,.526,.553,1.,0.),ramp(t,z,.641,.738))
        shade=mul(slot,ramp(t,nz,.024,.634,1.,.04))
        base=blend(t,shade,base,carbon)
        if team=='rb':
            # White TUDOR backing stops at the lower return of the flap.
            mask=mul(slot,ramp(t,lip,.003,.045,1.,0.))
            base=blend(t,mask,base,carbon)
        if team=='haas':
            # Negative HAAS artwork on the broad red background, following
            # the curved span and chord, including the fixed central plane.
            nz=split(t,node(t,'NewGeometry').outputs['Normal'])[2]
            panel=mul(clip(y,-.01,.543,.002),ramp(t,z,.685,.734),
                      ramp(t,nz,.045,.318),ramp(t,x,1.946,1.965))
            position=add(mul(x,1.62),mul(z,1.177),-4.011,mul(q,-.031))
            base=blend(t,panel,base,(.582,.0016,.0149,1.))
            base=print_haas(base,'Haas • foil face',multadd(s,-1./1.143,.5),
                            position,panel,(16,755,1504,380))
            tune('Roughness',panel,.278)
            tune('Metallic',panel,.014)
            tune('Coat Weight',panel,.418)
        if team=='haas':
            seams=mul(slot,op('MAXIMUM',clip(lip,-.027,.018,.003),clip(lip,.083,.129,.004)))
            base=blend(t,seams,base,carbon)
            tune('Coat Weight',seams,.194)
        if team=='mclaren':
            # Narrow black lips delimit each orange strip on this rear wing.
            trim=mul(slot,op('MAXIMUM',clip(lip,-.026,.036,.003),clip(lip,.076,.139,.004)))
            base=blend(t,trim,base,carbon)
        tune('Roughness',plain,.326)
        tune('Metallic',plain,.073)
        tune('Coat Weight',plain,.277)
    elif team=='redbull':
        # Clear the old flank print only within its local envelope. The
        # charging bull, sun disc, Ford oval and ROKT are independent.
        redfield=mul(clip(x,.551,1.208,.006),clip(z,.423,.625,.006),ramp(t,y,.104,.152))
        oracle=mul(clip(x,-.374,.721,.006),clip(add(z,mul(x,.223)),.32,.516,.008),ramp(t,y,.381,.408))
        field=op('MAXIMUM',redfield,oracle)
        ground=(.0039,.0097,.064,1.)
        base=blend(t,mul(field,ramp(t,r,.009,.054)),base,ground)
        # Continue the back and hind feet across the ridge with the same
        # coordinates on the fillet and cooling skin. The fin remains bare
        # between the two animals. Keep the separate race number at the tail.
        envelope=mul(clip(x,.202,1.287),clip(z,.604,1.007),ramp(t,y,.003,.013))
        sun=mul(add(x,-.222),1./.248)
        disk=multadd(z,1./.244,-.930/.244)
        roundel=ramp(t,add(mul(sun,sun),mul(disk,disk)),.976,1.024,1.,0.)
        background=blend(t,roundel,ground,(.997,.481,.006,1.))
        key=ramp(t,r,.036,.101)
        base=blend(t,mul(key,envelope),base,background)
        u0=multadd(x,-1/.996,1.267/.996)
        rise=add(x,-.812)
        seam=add(.431,mul(.34,rise,rise),multadd(x,-.087,.087))
        turn=add(z,mul(y,-1.12),mul(seam,-1.))
        lift=mul(turn,1./.438)
        uv=node(t,'CombineXYZ')
        wire(t,uv,'X',multadd(u0,1504/1536,16/1536))
        wire(t,uv,'Y',multadd(lift,800/1472,16/1472))
        ink=node(t,'TexImage',image=stock,extension='CLIP',label='Bull • developed cover')
        wire(t,ink,'Vector',uv.outputs[0])
        mask=mul(clip(lift,-.01,1.01),ramp(t,y,.012,.023),ink.outputs['Alpha'])
        base=blend(t,mask,base,ink.outputs['Color'])
        tune('Roughness',mask,.231)
        tune('Metallic',mask,.018)
        tune('Coat Weight',mask,.758)
        if group in (3,4):
            # Shallow indigo diamonds printed UNDER the clear. They sit
            # under the white keyline and taper out towards the intake.
            shelf=mul(clip(x,-.406,1.231,.083),ramp(t,z,.372,.529),ramp(t,y,.149,.273))
            v=add(mul(z,-.352),y,mul(x,.121))
            u=add(x,mul(v,-.29))
            def tooth(a):
                return op('ABSOLUTE',add(op('FRACT',a),-.5))
            dia=add(tooth(mul(24.33,u)),tooth(mul(26.31,v)))
            dot=ramp(t,dia,.234,.357,.78,0.)
            tint=mul(shelf,ramp(t,r,.015,.133,1.,0.),dot)
            base=blend(t,tint,base,(.002,.004,.028,1.))
            screen=mul(shelf,ramp(t,r,.015,.126,1.,0.),ramp(t,dia,.488,.572,0.,.292))
            base=blend(t,screen,base,(.0098,.018,.126,1.))
            support=mul(split(t,node(t,'NewGeometry').outputs['Normal'])[1],s)
            def letter(name,left,right,h,band,direction):
                nonlocal base
                # Read left-to-right on both sides. The atlas includes
                # transparent gutters at both ends of each line.
                u=multadd(x,1./(right-left),-left/(right-left))
                if direction:u=op('SUBTRACT',1.,u)
                u=multadd(u,1504/1536,16/1536)
                lower,height=band
                v=multadd(h,height/1472,(lower+832)/1472)
                c=node(t,'CombineXYZ')
                wire(t,c,'X',u)
                wire(t,c,'Y',v)
                ink=node(t,'TexImage',image=stock,extension='CLIP',label=name)
                wire(t,ink,'Vector',c.outputs[0])
                a=mul(ink.outputs['Alpha'],clip(h,-.015,1.015,.011),
                      mul(ramp(t,y,.169,.223),ramp(t,support,-.119,-.014))
                      if lower>100 else ramp(t,y,.369,.412))
                base=blend(t,a,base,ink.outputs['Color'])
                tune('Metallic',a,.026)
                tune('Roughness',a,.255)
                tune('Coat Weight',a,.809)
            # Roll over the convex ridge, then down towards the diffuser.
            shoulder=add(z,mul(y,-1.14),mul(x,-.276),.168)
            letter('Red Bull • shoulder',.564,1.234,mul(shoulder,1/.246),(240,384),group==3)
            top=add(z,mul(y,-1.04),.052,mul(x,.203),mul(x,x,-.10))
            letter('Oracle • downwash',-.358,.649,add(mul(top,1/.194),.5),(16,192),group==3)
    wire(t,bsdf,'Base Color',base)


def install(scene,car,view):
    plan=edition(car.id,view)
    if plan is None:return
    import bpy, json
    body=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    stock=None
    if plan['plate']:
        path=HERE/('EventCover.png' if car.id=='redbull' else 'EventWing.png')
        if sha256(path.read_bytes()).hexdigest()!=plan['plate']:raise ValueError('Wrong cover film')
        stock=bpy.data.images.load(str(path),check_existing=False)
        stock.pack()
    for group in plan['groups']:
        parts=[o for o in body.children[group].objects if o.type=='MESH'
               and o.material_slots[0].material.name.startswith('Livery.')]
        if len(parts)!=1:raise ValueError(('Paint group',car.id,group,len(parts)))
        slot=parts[0].material_slots[0]
        mat=slot.material.copy()
        mat.name=('Livery.' if car.id=='audi' else '')+car.code+' • Session finish '+str(group)
        slot.link='OBJECT'
        slot.material=mat
        finish(mat.node_tree,car,group,stock)
    if plan['display']:
        settings=scene.view_settings
        space,look,ev=plan['display']
        settings.view_transform=space
        settings.look=look
        settings.exposure+=ev
        if settings.view_transform!=space or settings.look!=look:
            raise ValueError('Colour transform not installed')
    scene['Session finish']=json.dumps(plan,sort_keys=True)
