"""Measured nose lacquers on the already fitted panels. All dimensions in metres.

Use the existing factory paint as the substrate. Keep artwork outside each
registered patch, the carbon lining, the wing and its actuators untouched.
The two yellow and orange boundaries are in chassis space, not camera UVs.
"""
from pathlib import Path
from hashlib import sha256
from forebody_index import read,digest

HERE=Path(__file__).resolve().parent
CODES=('VCARB-03','MCL40','MAC-26','FW48','AMR26')
TAG='Paint / leading edge'
BIND='Nose roll'
PHOTOS={'VCARB-03':'bahrain-08-rb.webp','MCL40':'bahrain-02-mclaren.webp',
        'MAC-26':'bahrain-04-cadillac.webp','FW48':'bahrain-03-williams.webp',
        'AMR26':'bahrain-01-aston_martin.webp'}


def inputs():
    return {k:digest(HERE/k) for k in ('forebody_nose_film.py','forebody_enamel.py',
            'forebody_nose_film_pass.py','CircuitPrint.png','impressions.json')}


def signature(code):
    return sha256((code+''.join(inputs().values())).encode()).hexdigest()


def validate(root,deck):
    code=deck['code']
    rec=deck['noseFilm']
    assert code in CODES and rec['inputs']==inputs()
    assert rec['film']==signature(code) and deck['sha256']!=rec['parent']
    assert rec['parent'] and rec['record'] and len(rec['references'])>=3
    assert set(rec['groups'])==set('1234') and all(r['tag']==rec['film'] for r in rec['groups'].values())
    assert PHOTOS[code] in rec['references']
    assert digest(root/deck['file'])==deck['sha256']


def controller(code):
    import bpy
    from forebody_enamel import Coat,TARGET,wire
    brush=Coat.__new__(Coat)
    g=brush.g=bpy.data.node_groups.new(code+' / Nose roll','ShaderNodeTree')
    for direction in ('INPUT','OUTPUT'):
        for i,k in enumerate(TARGET):
            s=g.interface.new_socket(name=k,in_out=direction,
                socket_type='NodeSocketColor' if i==0 else 'NodeSocketFloat')
            if i:
                s.min_value=0.
                s.max_value=1.
    start=g.nodes.new('NodeGroupInput')
    end=g.nodes.new('NodeGroupOutput')
    col,*film=list(start.outputs)[:6]
    x,y,h=brush.xyz(brush.node('TexCoord','Chassis coordinates').outputs['Object'])
    z=brush.calc('ABSOLUTE',y)
    r,green,b=brush.xyz(col)
    plus,add,sub,mul=brush.plus,brush.add,brush.sub,brush.mul
    step,gate,mix=brush.ramp,brush.window,brush.mix
    def positive(q):return brush.calc('MAXIMUM',q,0.)
    def combine(a,b):return brush.calc('MAXIMUM',a,b)
    def fall(x0,peak,slope,bend):
        t=sub(x,x0)
        return sub(plus(t,plus(t,bend,slope),peak),h)
    def coat(mask,tone,values,label):
        nonlocal col
        if tone is not None:
            col=mix(mask,col,tone,label=label)
        for i,value in enumerate(values):
            if value is not None:
                film[i]=plus(mask,sub(value,film[i]),film[i])
    if code=='VCARB-03':
        # Rejoin the flank below the Ford oval. The old masks ended on
        # different sections, exposing a gold step at grazing incidence.
        u=add(x,2.847)
        span=step(.063,.103,z)
        radius=positive(sub(1.,mul(z,z,111.)))
        bow=plus(mul(radius,sub(1.,radius)),.113,.084)
        edge=add(plus(positive(sub(.209,u)),.208,.269),
                 mul(.245,positive(sub(u,.263))))
        level=mul(1.84,sub(h,edge))
        distance=plus(span,sub(level,sub(u,bow)),sub(u,bow))
        sun=step(-.0009,.0009,distance)
        # Keep the flank graphic and its fine yellow outline beyond this repair.
        region=mul(gate(u,-.02,.316,.014),step(.152,.179,h),
                   sub(1.,mul(step(.258,.289,u),step(.037,.159,r),step(.18,.048,green))))
        dark=mul(region,sub(1.,sun))
        light=mul(region,sun)
        shade=brush.fabric(x,y,h)
        fibre=mix(shade,'0c1019','353941',label='Dry 2/2 fibres')
        coat(dark,fibre,(plus(shade,-.077,.415),.155,.076,.268,.093),'Continuous carbon return')
        tone=mix(step(.085,.021,z),'ffb70a','ffd007',label='Amber and lemon')
        coat(light,tone,(.310,.139,.092,.177,.006),'Scalloped yellow')
        alpha,art=brush.label('fordblue',y,1.,u,0.,.138,.113,.073)
        _,g0,_=brush.xyz(art)
        paint=mix(step(.15,.65,g0),'0a3380','fffaf5',label='Race transfer')
        badge=mul(step(.045,.891,alpha),light,step(.222,.243,h))
        coat(badge,paint,(.367,.129,.065,.233,.019),'Ford Racing')
        small,_=brush.label('rb',y,1.,u,0.,.041,.039,.057)
        coat(mul(small,dark,step(.215,.232,h)),'f0efea',(.379,.121,.052,.221,.013),'VCARB crest')
    elif code=='MCL40':
        # The Sakhir side photograph has a longer wedge above the event
        # lettering. Protect the centre device and the stencil below the edge.
        d=fall(-2.40,.43,.329,-.165)
        lane=step(.037,.082,z)
        cutoff=plus(mul(lane,lane),.026,-2.542)
        dlimit=plus(add(x,2.48),.021,.0416)
        length=step(-.0013,.0013,sub(x,cutoff))
        corner=step(.0015,-.0015,sub(d,dlimit))
        along=gate(x,-2.558,-2.167,.018)
        shoulder=mul(combine(step(.041,.082,z),step(-2.401,-2.455,x)),along)
        orange=mul(shoulder,length,corner,step(.043,.191,sub(.35,b)))
        # Only remove papaya below the shoulder, never repaint the lettering.
        excess=mul(shoulder,length,sub(1.,corner),step(.052,.229,sub(r,b)),step(.097,.060,d))
        coat(excess,'0e1015',(.38,.168,.074,.228,.034),'Carbon under the orange')
        dull=mul(gate(x,-2.896,-2.437,.025),sub(1.,length),step(.165,.042,r),step(.162,.047,green))
        coat(dull,None,(.391,.128,.053,.29,.052),'Matte carbon at the end')
        coat(orange,'ff7912',(.307,.16,.088,.194,.027),'Papaya / narrow leading corner')
    elif code=='MAC-26':
        # Measured bright-black-satin sequence. Spacing follows the upper
        # spline, carrying the pinstripe across the change in cheek radius.
        t=mul(add(x,2.3669),1./.52)
        peak=-.00810458
        for value in (.00847291,.01203439,-.00867838,-.01321567,-.03126411,.17149731,.44257905):
            peak=plus(t,peak,value)
        d=sub(peak,h)
        top=plus(step(-2.749,-2.522,x),.007,.0185)
        region=mul(gate(x,-2.816,-2.094,.037),step(.059,.078,z))
        band=sub(d,top)
        silver=mul(region,gate(band,.013,.037,.0014))
        pin=mul(region,gate(band,.0,.013,.0011))
        coat(silver,'a2aab9',(.302,.29,.17,.21,.468),'Cool satin reveal')
        coat(pin,'090c14',(.321,.158,.109,.234,.08),'Carbon separator')
    elif code=='FW48':
        # Blue return with a narrow red key and a distinct white hairline.
        d=fall(-2.40,.407,.336,-.158)
        lead=step(-2.786,-2.512,x)
        rail=plus(lead,.015,.030)
        run=mul(gate(x,-2.859,-2.201,.018),step(.062,.085,z))
        delta=sub(d,rail)
        blue=mul(run,gate(delta,-.021,-.003,.002))
        coat(blue,'0952af',(.257,.285,.162,.147,.395),'Blue across the outer shoulder')
        coat(mul(run,gate(delta,-.003,.0002,.00065)),'bd203b',(.315,.2,.14,.21,.015),'Red key line')
        coat(mul(run,gate(delta,.0002,.0053,.00073)),'f3f3f2',(.31,.201,.19,.207,.035),'Fine white return')
        coat(mul(run,gate(delta,.0053,.028,.0011)),'090c14',(.352,.207,.089,.23,.065),'Exposed undercut')
    elif code=='AMR26':
        d=fall(-2.4,.45,.298,-.121)
        # Pearl highlights follow the normal. The sponsor print and the
        # lime parting stripe stay outside both the colour and coating masks.
        frame=brush.node('NewGeometry','Mica flake normal')
        norm=brush.xyz(frame.outputs['Normal'])[2]
        view=brush.node('VectorMath','Grazing angle',operation='DOT_PRODUCT')
        for i,src in enumerate(('Normal','Incoming')):
            wire(g,frame.outputs[src],view.inputs[i])
        grazing=step(.81,.206,brush.calc('ABSOLUTE',view.outputs['Value']))
        zone=mul(gate(x,-2.838,-2.087,.041),step(.049,.026,d),
                 step(.002,.017,sub(green,r)),step(.145,.515,norm))
        edge=mul(grazing,step(.186,.692,norm))
        tone=mix(edge,'006a67','21f5de',label='Angle dependent flake')
        coat(zone,tone,(.184,.324,.155,.134,.778),'Pearlescent green')
    else:
        raise ValueError(code)
    for socket,v in zip(end.inputs,[col]+film):
        wire(g,v,socket)
    brush.layout(end)
    g[TAG]=signature(code)
    return g


def panel(scene):
    result=[]
    for ob in scene.objects:
        if ob.type!='MESH' or ob.hide_render or 'Original finish' not in ob:
            continue
        mat=ob.active_material
        if mat and mat.get('Finish')=='Nose':
            result.append(ob)
    assert len(result)==1,(scene.name,[o.name for o in result])
    return result[0]


def inspect(scene,code):
    from forebody_enamel import TARGET
    ob=panel(scene)
    mat=ob.active_material
    assert TAG in mat and mat[TAG]==signature(code)==scene.get(TAG)
    tree=mat.node_tree
    bs,=[q for q in tree.nodes if q.type=='BSDF_PRINCIPLED']
    layer,=[q for q in tree.nodes if q.type=='GROUP' and q.label==BIND]
    assert not layer.mute and not layer.node_tree.library and layer.node_tree[TAG]==mat[TAG]
    assert all(bs.inputs[k].links[0].from_socket==layer.outputs[k] for k in TARGET)
    assert all(layer.inputs[k].is_linked for k in TARGET)
    return dict(tag=mat[TAG],nodes=len(layer.node_tree.nodes),channels=len(TARGET),
                transfers=sorted(q.label for q in layer.node_tree.nodes if q.type=='TEX_IMAGE'))


def install(scene,code,cache):
    from forebody_enamel import TARGET
    assert code in CODES and TAG not in scene
    ob=panel(scene)
    mat=ob.active_material
    assert not mat.library and not mat.node_tree.library
    if TAG not in mat:
        if 'controller' not in cache:
            cache['controller']=controller(code)
        tree=mat.node_tree
        bs,=[q for q in tree.nodes if q.type=='BSDF_PRINCIPLED']
        layer=tree.nodes.new('ShaderNodeGroup')
        layer.node_tree=cache['controller']
        layer.label=BIND
        layer.width=261
        layer.use_custom_color=True
        layer.color=(.162,.284,.361)
        layer.location=bs.location.copy()
        bs.location.x+=398.
        for n in tree.nodes:
            if n.type=='OUTPUT_MATERIAL':
                n.location.x+=411.
        for key in TARGET:
            socket=bs.inputs[key]
            assert socket.is_linked
            tree.links.new(socket.links[0].from_socket,layer.inputs[key])
            tree.links.new(layer.outputs[key],socket)
        mat[TAG]=signature(code)
    scene[TAG]=signature(code)
    return inspect(scene,code)


def linked(scene,root,deck):
    validate(root,deck)
    report=install(scene,deck['code'],{})
    assert report==deck['noseFilm']['groups']['1']
    print('Fitted nose pigment',deck['code'],report['nodes'],flush=True)
