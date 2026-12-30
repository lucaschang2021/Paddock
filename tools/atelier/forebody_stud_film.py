"""Separate dark anodised centres, turned seats and the A526 blue cap."""
import bpy


def titanium():
    result=[]
    for name,color,metal,rough,aniso in (
        ('Well',(.008,.009,.012),.35,.42,.12),
        ('Lock',(.067,.077,.092),.74,.295,.25),
        ('Shoulder',(.291,.301,.32),.83,.255,.23),
        ('Relief',(.019,.02,.025),.78,.36,.19)):
        m=bpy.data.materials.new('A526 / '+name)
        m.diffuse_color=(*color,1.)
        m.use_nodes=True
        b=m.node_tree.nodes['Principled BSDF']
        for key,value in (('Base Color',(*color,1.)),('Metallic',metal),('Roughness',rough),
                          ('Anisotropic',aniso),('Coat Weight',.13),('Coat Roughness',.31)):
            b.inputs[key].default_value=value
        result.append(m)
    return result


def enamel(old,wall):
    """Follow the mould datum, independently of the previous printed rings."""
    m=old.copy()
    m.name='A526 / nose cap and machined sockets'
    m[wall]='A526'
    graph=m.node_tree
    core=graph.nodes['Principled BSDF']
    count=0

    def node(kind,label):
        nonlocal count
        n=graph.nodes.new('ShaderNode'+kind)
        n.label=label
        n.location=(-2390+(count%9)*240,-2750-(count//9)*295)
        count+=1
        return n

    def put(src,dest):
        if isinstance(src,bpy.types.NodeSocket): graph.links.new(src,dest)
        else: dest.default_value=src

    def source(socket):
        return socket.links[0].from_socket if socket.is_linked else socket.default_value

    def calc(mode,a,b):
        n=node('Math',mode.title())
        n.operation=mode
        put(a,n.inputs[0])
        put(b,n.inputs[1])
        return n.outputs[0]

    def mul(a,b):
        return calc('MULTIPLY',a,b)

    def add(a,b):
        return calc('ADD',a,b)

    def sub(a,b):
        return calc('SUBTRACT',a,b)

    def smooth(s,lo,hi):
        n=node('MapRange','Clear edge')
        n.clamp=True
        n.interpolation_type='SMOOTHERSTEP'
        put(s,n.inputs[0])
        put(lo,n.inputs[1])
        put(hi,n.inputs[2])
        return n.outputs[0]

    def blend(f,a,b):
        n=node('MixRGB','Local film')
        for i,x in enumerate((f,a,b)):
            put(x,n.inputs[i])
        return n.outputs[0]

    def mix(f,a,b):
        return add(a,mul(f,sub(b,a)))

    p=node('SeparateXYZ','Tool coordinates')
    put(node('TexCoord','Skin').outputs['Object'],p.inputs[0])
    x,_,h=p.outputs
    t=add(x,2.9105)
    end=smooth(t,.446,.389)
    boundary=add(add(.221,mul(t,.255)),mul(.018,smooth(t,.095,.042)))
    above=smooth(sub(h,boundary),-.0014,.0014)
    socket=node('Attribute','Inside cut')
    socket.attribute_name=wall
    inside=socket.outputs['Fac']
    black=mul(end,sub(1.,above))
    rgb=source(core.inputs['Base Color'])
    energy=node('SeparateColor','Retain original white and pink artwork')
    put(rgb,energy.inputs[0])
    # Continue one blue recipe over both the former colour and its
    # extension. The white Alpine device and the old pink band stay cut out.
    red=energy.outputs[0]
    bare=smooth(red,.184,.032)
    edge=mul(mul(end,above),bare)
    layup=blend(.979,rgb,(.0034,.0044,.0061,1.))
    # Limit old white ink by a per-channel minimum before the material mix.
    dark=node('MixRGB','Satin twill ceiling')
    dark.blend_type='DARKEN'
    put(1.,dark.inputs[0])
    put(layup,dark.inputs[1])
    put((.0039,.0049,.0068,1.),dark.inputs[2])
    revised=blend(edge,rgb,(.0025,.035,.204,1.))
    revised=blend(black,revised,dark.outputs[0])
    put(blend(inside,revised,(.0018,.0021,.0029,1.)),core.inputs['Base Color'])
    for name,a,b,c in (('Metallic',.15,.325,.1),('Roughness',.402,.263,.44),
                       ('Coat Weight',.086,.293,.023),('Coat Roughness',.37,.231,.48),
                       ('Anisotropic',.118,.076,.0),('Specular IOR Level',.271,.375,.22)):
        port=core.inputs[name]
        put(mix(inside,mix(black,mix(edge,source(port),b),a),c),port)
    for n,scale in (('Bump.003',1.),('Bump.002',.69)):
        oldb=graph.nodes.get(n)
        if oldb:
            port=oldb.inputs['Strength']
            put(mul(source(port),sub(1.,mul(scale,end))),port)
    return m
