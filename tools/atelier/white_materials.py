"""Neutral clay, woven satin, rubber, metal and optical inserts for Blender 5.2."""
import math
import bpy


def linear(rgb):
    v=[int(rgb[i:i+2],16)/255. for i in (0,2,4)]
    return [a/12.92 if a<=.04045 else ((a+.055)/1.055)**2.4 for a in v]+[1.]


def build(name,rgb,rough,metal=0.,coat=0.,grain=0.,depth=0.,style='plain'):
    m=bpy.data.materials.new(name)
    m.diffuse_color=linear(rgb)
    m.roughness=rough
    m.metallic=metal
    m.use_nodes=True
    m['Reference sRGB']='#'+rgb
    tree=m.node_tree
    tree.nodes.clear()
    def node(kind,x,y,title):
        n=tree.nodes.new('ShaderNode'+kind)
        n.location=(x,y)
        n.label=title
        n.width=170
        return n
    wire=tree.links.new
    surface=node('BsdfPrincipled',0,200,'Physical finish')
    inputs=surface.inputs
    inputs['Base Color'].default_value=m.diffuse_color
    inputs['Metallic'].default_value=metal
    inputs['Roughness'].default_value=rough
    inputs['Coat Weight'].default_value=coat
    inputs['Coat Roughness'].default_value=.26 if style!='lens' else .099
    inputs['IOR'].default_value=1.46
    if style in ('rubber','weave'):
        inputs['Specular IOR Level'].default_value=.235 if style=='rubber' else .36
    if style=='brushed':
        inputs['Anisotropic'].default_value=.59
        inputs['Anisotropic Rotation'].default_value=.27
    out=node('OutputMaterial',312,178,'Surface')
    wire(surface.outputs[0],out.inputs['Surface'])
    if grain:
        coord=node('TexCoord',-1400,103,'Length in metres')
        point=coord.outputs['Object']
        if style=='brushed':
            field=node('VectorMath',-1147,108,'Machining direction')
            field.operation='MULTIPLY'
            field.inputs[1].default_value=(.9,7.39,5.44)
            wire(point,field.inputs[0])
            point=field.outputs[0]
        noise=node('TexNoise',-876,135,'Microfinish')
        noise.inputs['Scale'].default_value=grain
        noise.inputs['Detail'].default_value=2.1
        noise.inputs['Roughness'].default_value=.53
        wire(point,noise.inputs['Vector'])
        height=noise.outputs['Fac']
        if style=='weave':
            # A very shallow orthogonal tow. The clear resin remains
            # continuous; this should not look like a printed chequer.
            waves=[]
            for j,k in enumerate((1.,-1.)):
                angle=node('VectorMath',-1161,-340-j*238,'Tow axis')
                angle.operation='DOT_PRODUCT'
                angle.inputs[1].default_value=(2370.,k*1682.,k*1954.)
                wire(point,angle.inputs[0])
                sine=node('Math',-923,-340-j*238,'Filaments')
                sine.operation='SINE'
                wire(angle.outputs[1],sine.inputs[0])
                waves.append(sine)
            weave=node('Math',-705,-365,'Crossing')
            weave.operation='MULTIPLY'
            for j,wave in enumerate(waves):wire(wave.outputs[0],weave.inputs[j])
            together=node('Math',-506,-296,'Resin')
            together.operation='MULTIPLY_ADD'
            together.inputs[1].default_value=.256
            wire(weave.outputs[0],together.inputs[0])
            wire(height,together.inputs[2])
            height=together.outputs[0]
        bump=node('Bump',-250,-156,'Grain • %.0f μm'%(depth*1.e6))
        bump.inputs['Strength'].default_value=.21 if style=='rubber' else .155
        bump.inputs['Distance'].default_value=depth
        wire(height,bump.inputs['Height'])
        wire(bump.outputs['Normal'],inputs['Normal'])
    return m


def palette():
    return [
        build('MAT_Clay_PrimaryBody','EAEAE6',.42,0.,.055,1450.,.000024),
        build('MAT_Carbon_AeroStructural','1E2024',.35,.061,.091,1142.,.000031,'weave'),
        build('MAT_Rubber_Tyre','141517',.72,0.,0.,1250.,.000133,'rubber'),
        build('MAT_Alloy_Mechanical','999892',.265,.928,.067,1080.,.000021,'brushed'),
        build('MAT_Optical_Insert','253038',.135,.47,.55,0.,0.,'lens')]


def stripe():
    m=bpy.data.materials.new('INSPECT • Reflected strip lights')
    m.use_nodes=True
    t=m.node_tree
    t.nodes.clear()
    def new(name,x):
        q=t.nodes.new('ShaderNode'+name)
        q.location=x,0
        return q
    tc=new('TexCoord',-750)
    dot=new('VectorMath',-530)
    dot.operation='DOT_PRODUCT'
    dot.inputs[1].default_value=(12.8,4.8,22.6)
    t.links.new(tc.outputs['Reflection'],dot.inputs[0])
    a=new('Math',-300)
    a.operation='SINE'
    t.links.new(dot.outputs[1],a.inputs[0])
    gain=new('Math',-90)
    gain.operation='MULTIPLY_ADD'
    gain.inputs[1].default_value=.5
    gain.inputs[2].default_value=.5
    t.links.new(a.outputs[0],gain.inputs[0])
    ramp=new('ValToRGB',105)
    for item,p,c in zip(ramp.color_ramp.elements,(-.07,.07),(.008,1.65)):
        item.position=.5+.5*p
        item.color=(c,c,c,1.)
    t.links.new(gain.outputs[0],ramp.inputs[0])
    em=new('Emission',412)
    t.links.new(ramp.outputs[0],em.inputs[0])
    t.links.new(em.outputs[0],new('OutputMaterial',645).inputs[0])
    return m
