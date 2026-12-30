"""MAC-26 non-mirrored carbon cheek, seen in both the race and test views.

The raised silver return belongs to the opposite flank. Keep the original
pigment graph connected, including lettering on the spine and opposite side.
Only the edge below the spine and the cut FIA transfer receive the dark layup.
"""
from pathlib import Path
from hashlib import sha256
from forebody_index import digest
from forebody_nose_film import panel

HERE=Path(__file__).resolve().parent
CODE='MAC-26'
CODES=(CODE,)
PHOTOS={CODE:'bahrain-04-cadillac.webp'}
TAG='Reverse cheek'
LABEL='Carbon / single flank'


def inputs():
    return {n:digest(HERE/n)for n in (
        'forebody_mac_return.py','forebody_mac_pass.py','forebody_nose_film.py',
        'forebody_enamel.py','CircuitPrint.png','impressions.json')}


def signature(code):
    assert code==CODE
    return sha256(''.join(inputs().values()).encode()).hexdigest()


def validate(root,deck):
    r=deck['cheek']
    assert r['inputs']==inputs() and r['film']==signature(deck['code'])
    assert r['parent']!=deck['sha256'] and r['parent']!=deck['noseFilm']['parent']
    assert r['locked']==deck['noseFilm']['locked']
    assert all(r['groups'][k]==r['groups']['1']for k in '1234')
    assert r['groups']['1']['tag']==r['film']


def layup():
    import bpy
    from forebody_enamel import Coat,wire
    a=Coat.__new__(Coat)
    g=a.g=bpy.data.node_groups.new('MAC-26 / Single-sided carbon layup','ShaderNodeTree')
    for port in ('INPUT','OUTPUT'):
        g.interface.new_socket(name='Surface',in_out=port,socket_type='NodeSocketShader')
    source=g.nodes.new('NodeGroupInput')
    output=g.nodes.new('NodeGroupOutput')
    x,y,h=a.xyz(a.node('TexCoord','Chassis').outputs['Object'])
    mul,plus,add,sub,step=a.mul,a.plus,a.add,a.sub,a.ramp
    # The upper spline is defined only up to the bulkhead. Beyond that
    # station use a continuation with the measured slope of the shoulder.
    t=mul(add(a.calc('MINIMUM',x,-1.925),2.3669),1./.52)
    crest=-.00810458
    for r in (.00847291,.01203439,-.00867838,-.01321567,-.03126411,.17149731,.44257905):
        crest=plus(t,crest,r)
    dx=a.calc('MAXIMUM',add(x,1.925),0.)
    d=sub(plus(dx,plus(dx,-.097,.192),crest),h)
    border=add(plus(step(-2.852,-2.550,x),.006,.0175),mul(.033,step(-1.911,-1.492,x)))
    boundary=step(-.0007,.0007,sub(d,border))
    inside=mul(step(-.030,-.065,y),step(-1.330,-1.430,x),step(-2.897,-2.865,x))
    reach=mul(inside,boundary)
    # This surface is nearly vertical. In plan view the width changes by
    # only a few millimetres over the entire side. Map the second tow
    # coordinate along its height so the pattern cannot fold into bands.
    # The shoulder rounds over, hence a small transverse component too.
    alongside=plus(x,1./.88,0.)
    across=plus(y,.285,h)
    fibre=a.fabric(alongside,across,0.)
    field=a.mix(fibre,'080b0f','181d22',label='Satin twill')
    mark,_=a.label('fia',x,y,h,2.038,.397,.088,.060,.176)
    ink=mul(mark,step(-.089,-.105,y))
    colour=a.mix(ink,field,'d5d9df',label='White die cut')
    bs=a.node('BsdfPrincipled','Laminated cheek')
    wire(g,colour,bs.inputs['Base Color'])
    wire(g,plus(fibre,-.033,.342),bs.inputs['Roughness'])
    for name,value in [('Metallic',.031),('Specular IOR Level',.169),
                       ('Coat Weight',.109),('Coat Roughness',.215)]:
        bs.inputs[name].default_value=value
    select=a.node('MixShader','Retain opposite livery')
    wire(g,reach,select.inputs[0])
    wire(g,source.outputs[0],select.inputs[1])
    wire(g,bs.outputs[0],select.inputs[2])
    wire(g,select.outputs[0],output.inputs[0])
    a.layout(output)
    g[TAG]=signature(CODE)
    return g


def inspect(scene,code):
    from forebody_nose_film import inspect as lacquer
    initial=lacquer(scene,code)
    mat=panel(scene).active_material
    tree=mat.node_tree
    output,=[n for n in tree.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output]
    layer=output.inputs['Surface'].links[0].from_node
    assert layer.type=='GROUP' and layer.label==LABEL and not layer.mute
    assert layer.inputs[0].links[0].from_node.type=='BSDF_PRINCIPLED'
    assert scene[TAG]==signature(code)==layer.node_tree[TAG]==mat[TAG]
    assert not layer.node_tree.library
    return dict(tag=mat[TAG],nodes=len(layer.node_tree.nodes),prior=initial['tag'])


def install(scene,code,cache):
    assert code==CODE and TAG not in scene
    mat=panel(scene).active_material
    assert not mat.library
    if TAG not in mat:
        if 'mask' not in cache:
            cache['mask']=layup()
        tree=mat.node_tree
        output,=[n for n in tree.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output]
        pin=output.inputs['Surface']
        previous=pin.links[0].from_socket
        layer=tree.nodes.new('ShaderNodeGroup')
        layer.node_tree=cache['mask']
        layer.label=LABEL
        layer.width=253
        layer.location=output.location.copy()
        output.location.x+=311.
        tree.links.new(previous,layer.inputs[0])
        tree.links.new(layer.outputs[0],pin)
        mat[TAG]=signature(code)
    scene[TAG]=signature(code)
    return inspect(scene,code)


def linked(scene,root,deck):
    validate(root,deck)
    assert install(scene,CODE,{})==deck['cheek']['groups']['1']
