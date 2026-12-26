"""Bahrain overhead material variants, in object space before lighting and view transform.

These are the session's paint and graphic treatments. Keep the other ten
studies per car, stock liveries and shared mesh libraries independent.
"""
from hashlib import sha256
from pathlib import Path

FINISH={'RB22':'Indigo laminate','AMR26':'Kingfisher and acid foil'}


def spec(code,view):
    if view=='survey' and code in FINISH:
        return dict(treatment=FINISH[code],source=sha256(Path(__file__).read_bytes()).hexdigest())


def install(scene,code,view):
    recipe=spec(code,view)
    if recipe:
        {'RB22':tint_indigo,'AMR26':tint_cyan}[code](scene)
        scene['Applied finish']=recipe['treatment']


def tint_indigo(scene):
    from photography import arithmetic as op, split, wire
    from microfinish import ramp, linked, vec
    from track_finish import blend
    body=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    ink={}
    for i,group in enumerate(body.children):
        for ob in group.objects:
            if ob.type!='MESH' or not ob.material_slots:continue
            m=ob.material_slots[0].material
            if m and m.name.startswith(('Livery.', 'RB22 • Session finish ')):
                if i==1:
                    m=m.copy()
                    m.name='RB22 • Laminate 1'
                    ob.material_slots[0].link='OBJECT'
                    ob.material_slots[0].material=m
                ink[m.name]=m
    from photography import node
    for name,mat in ink.items():
        t=mat.node_tree
        b=t.nodes['Principled BSDF']
        if name=='RB22 • Session finish 2':
            atlas=next(n for n in t.nodes if n.label=='Rear • Red Bull')
            alpha=atlas.outputs['Alpha']
            destinations=[s.to_socket for s in alpha.links]
            spot=alpha
            uv=linked(atlas,'Vector')
            for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                sample=node(t,'TexImage',image=atlas.image,extension='CLIP',label='Wing • inset')
                wire(t,sample,'Vector',vec(t,'ADD',uv,(dx*9./1536,dy*9./1472,0.)))
                spot=op(t,'MINIMUM',spot,sample.outputs['Alpha'])
            for socket in destinations:
                t.links.new(spot,socket)
        base=linked(b,'Base Color')
        coat=linked(b,'Coat Weight')
        r,g,bl=split(t,base)
        def mul(a,c):return op(t,'MULTIPLY',a,c)
        def sub(a,c):return op(t,'SUBTRACT',a,c)
        blue=mul(ramp(t,sub(bl,g),.009,.035),ramp(t,sub(bl,r),.015,.043))
        blue=mul(blue,ramp(t,r,.050,.148,1.,0.))
        hue=mul(blue,ramp(t,coat,.62,.83))
        pigment=vec(t,'MULTIPLY',base,(1.162,.084,.624))
        emboss=ramp(t,bl,.078,.137)
        pigment=blend(t,emboss,pigment,vec(t,'MULTIPLY',base,(1.28,.669,1.18)))
        colour=blend(t,hue,base,pigment)
        spec=linked(b,'Specular IOR Level')
        if name in ('RB22 • Laminate 1','RB22 • Session finish 2'):
            scarlet=mul(ramp(t,sub(r,g),.19,.58),ramp(t,g,.042,.197,1.,0.))
            ground=mul(ramp(t,bl,.007,.025),ramp(t,bl,.041,.090,1.,0.))
            ground=mul(ground,ramp(t,r,.013,.049,1.,0.))
            colour=blend(t,ground,colour,vec(t,'MULTIPLY',colour,(.52,.463,.485)))
            colour=blend(t,scarlet,colour,vec(t,'MULTIPLY',colour,(.746,.244,.152)))
            wire(t,b,'Coat Weight',mul(coat,.241))
            wire(t,b,'Specular IOR Level',mul(spec,.216))
        else:
            wire(t,b,'Specular IOR Level',mul(spec,sub(1.,mul(hue,.902))))
        wire(t,b,'Base Color',colour)
    print('Matched livery materials',sorted(ink),flush=True)


def tint_cyan(scene):
    from photography import arithmetic as op, split, wire, node
    from microfinish import linked, ramp, vec
    from track_finish import blend
    body=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    green=next(ob.material_slots[0].material for ob in body.children[0].objects if ob.type=='MESH'
               and ob.material_slots[0].material.name.startswith('Livery.'))
    part,=[ob for ob in body.children[2].objects if ob.type=='MESH'
           and ob.material_slots[0].material.name.startswith('Livery.')]
    slot=part.material_slots[0]
    m=slot.material.copy()
    m.name='AMR26 • Blue foils'
    slot.link='OBJECT'
    slot.material=m
    t=m.node_tree
    b=t.nodes['Principled BSDF']
    base=linked(b,'Base Color')
    coat=linked(b,'Coat Weight')
    spec=linked(b,'Specular IOR Level')
    x,y,z=split(t,node(t,'TexCoord',label='Rear wing datum • m').outputs['Object'])
    r,g,blue=split(t,base)
    def add(a,c):return op(t,'ADD',a,c)
    def mul(a,c):return op(t,'MULTIPLY',a,c)
    def sub(a,c):return op(t,'SUBTRACT',a,c)
    def sq(a):return mul(a,a)
    span=op(t,'ABSOLUTE',y,0.)
    limit=mul(ramp(t,z,.766,.791),ramp(t,span,.523,.543,1.,0.))
    crown=add(x,mul(.023,sq(span)))
    printzone=mul(limit,ramp(t,crown,2.134,2.164))
    cyan=mul(ramp(t,sub(blue,r),.104,.327),ramp(t,r,.086,.372,1.,0.))
    gradient=blend(t,ramp(t,crown,2.161,2.368),(.001,.104,.315,1.),(.0009,.005,.086,1.))
    colour=blend(t,mul(printzone,cyan),base,gradient)
    wire(t,b,'Coat Weight',mul(coat,sub(1.,mul(printzone,.68))))
    wire(t,b,'Specular IOR Level',mul(spec,sub(1.,mul(printzone,.828))))
    s=op(t,'MINIMUM',op(t,'ABSOLUTE',sub(span,.488),0.),op(t,'ABSOLUTE',sub(span,.255),0.))
    s=op(t,'MINIMUM',s,op(t,'ABSOLUTE',sub(span,.061),0.))
    front=sub(sub(x,1.938),mul(.039,sq(span)))
    rear=sub(crown,2.148)
    stamp=add(sq(s),op(t,'MINIMUM',sq(front),sq(rear)))
    target=mul(limit,ramp(t,stamp,.0095**2,.0122**2,1.,0.))
    wire(t,b,'Base Color',blend(t,target,colour,(.619,.638,.667,1.)))
    t=green.node_tree
    b=t.nodes['Principled BSDF']
    base=linked(b,'Base Color')
    r,g,blue=split(t,base)
    aqua=mul(ramp(t,sub(g,r),.018,.067),ramp(t,sub(blue,r),.012,.044))
    aqua=mul(aqua,ramp(t,r,.022,.081,1.,0.))
    # The satin coating on the two banks breaks up the long clear-coat
    # reflection without changing the upper cowling or the airbox.
    x,y,z=split(t,node(t,'TexCoord',label='Louvre datum • m').outputs['Object'])
    span=op(t,'ABSOLUTE',y,0.)
    shell=mul(ramp(t,x,-.37,.155),ramp(t,x,1.24,1.665,1.,0.))
    shell=mul(shell,ramp(t,z,.316,.455))
    # The deep flanks and high shoulder share green pearl. The black
    # bordering masks stay neutral and the vertical spine is darker.
    shell=mul(shell,ramp(t,span,.064,.22))
    pigment=blend(t,shell,(.72,.914,1.111,1.),(.875,1.961,2.486,1.))
    wire(t,b,'Base Color',blend(t,aqua,base,vec(t,'MULTIPLY',base,pigment)))
    ground=mul(aqua,sub(1.,mul(.93,shell)))
    for optical,amount in (('Coat Weight',.418),('Specular IOR Level',.552)):
        wire(t,b,optical,mul(linked(b,optical),sub(1.,mul(ground,amount))))
    cut=mul(ramp(t,x,.366,.397),ramp(t,x,.912,.955,1.,0.))
    cut=mul(cut,mul(ramp(t,span,.135,.168),ramp(t,span,.356,.399,1.,0.)))
    cut=mul(cut,mul(ramp(t,z,.428,.456),ramp(t,z,.687,.719,1.,0.)))
    for inlet,weight in (('Coat Weight',.901),('Specular IOR Level',.862),('Metallic',.552)):
        wire(t,b,inlet,mul(linked(b,inlet),sub(1.,mul(cut,weight))))
    wire(t,b,'Roughness',add(linked(b,'Roughness'),mul(.114,cut)))
    # On the reformed deck, fragments of the flank transfer also
    # project onto the upward-facing roll. Stop the print before the
    # roll, restoring the green binder below the separate top graphic.
    radius=mul(ramp(t,span,.287,.342),ramp(t,span,.455,.531,1.,0.))
    radius=mul(radius,mul(ramp(t,x,-.255,-.086),ramp(t,x,.883,1.291,1.,0.)))
    radius=mul(radius,mul(ramp(t,z,.318,.408),ramp(t,z,.615,.668,1.,0.)))
    up=split(t,node(t,'NewGeometry').outputs['Normal'])[2]
    radius=mul(radius,ramp(t,up,.18,.742))
    blue_edge=ramp(t,span,.322,.493)
    binder=blend(t,blue_edge,(.0007,.029,.028,1.),(.0008,.123,.131,1.))
    wire(t,b,'Base Color',blend(t,radius,linked(b,'Base Color'),binder))
    for inlet,value in (('Metallic',.591),('Roughness',.276),('Coat Weight',.684),
                        ('Specular IOR Level',.372)):
        wire(t,b,inlet,add(mul(sub(1.,radius),linked(b,inlet)),mul(radius,value)))
    # Same shoulder boundaries and print pitch as the mobile cut of
    # the yellow triangular fade. Coordinates in metres.
    f=op(t,'MINIMUM',1.,op(t,'MAXIMUM',0.,mul(sub(.292,x),1./.304)))
    inner=add(.428,add(mul(.264,mul(sq(f),sub(1.491,mul(.491,f)))),mul(.018,ramp(t,x,.39,.641))))
    rail=op(t,'MINIMUM',1.,op(t,'MAXIMUM',0.,mul(add(x,.009),1./.634)))
    outer=sub(.691,mul(.175,op(t,'POWER',rail,1.28)))
    room=op(t,'MINIMUM',sub(outer,span),sub(span,inner))
    foil=mul(ramp(t,room,-.001,.001),mul(ramp(t,x,-.012,-.009),ramp(t,x,.61,.644,1.,0.)))
    foil=mul(foil,mul(ramp(t,z,.341,.354),ramp(t,z,.642,.661,1.,0.)))
    foil=mul(foil,ramp(t,up,.03,.225))
    def wedge(q):
        return op(t,'ABSOLUTE',sub(op(t,'FRACT',q),.5),0.)
    u=add(x,mul(.095,span))
    v=sub(span,outer)
    diamond=add(wedge(mul(u,35.6)),wedge(mul(v,23.1)))
    density=ramp(t,x,.041,.674)
    exposed=ramp(t,sub(diamond,density),-.049,.049)
    film=blend(t,exposed,(.003,.006,.008,1.),(.62,.812,.002,1.))
    wire(t,b,'Base Color',blend(t,foil,linked(b,'Base Color'),film))
    wire(t,b,'Metallic',mul(linked(b,'Metallic'),sub(1.,mul(foil,.95))))
    for label in ('Drain • channel','Drain • anti-slip bars'):
        ob=next(o for o in scene.objects if o.name==label)
        for v in ob.data.vertices:
            v.co.y-=4.175+.001*v.co.x
        ob.data.update()
    span=208*.031
    ob.location.x-=span*.5
    ob.location.y-=span*.001
    repeat=ob.modifiers.new('Continuous grille','ARRAY')
    repeat.use_relative_offset=False
    repeat.use_constant_offset=True
    repeat.constant_offset_displace=(span,span*.002,0.)
    repeat.count=2
