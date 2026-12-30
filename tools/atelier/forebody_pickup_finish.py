"""Per-face graphite, sleeve and machined end treatments of the R26 side bracket.

Tag only the four replacement solids. Keep the existing carbon material on
all neighbouring hardware. The face classification includes both blind ends
and the diagonal edge breaks, using the same two real wells as the CAD.
"""
from hashlib import sha256
import numpy as np

ATTR='R26 / Bracket surface'
TAG='Intake hardware revision'
STYLES=(
    # Base values are linear sRGB. Roughness and metal fraction are separate.
    ('Socket',(.019,.022,.026),.42,.07),
    ('Laminated arm',(.025,.029,.036),.365,.11),
    ('Cover',(.014,.018,.022),.214,.24),
    ('Face',(.121,.132,.144),.416,.27),
    ('Chamfer',(.085,.090,.10),.264,.43),
    ('Inner pocket',(.003,.004,.005),.691,.025),
    ('Front cap',(.006,.009,.014),.181,.22),
)


def patches(mesh,rule):
    from forebody_front_field import indices
    assert rule['name']=='5-0' and len(rule['ids'])==1056
    first=int(rule['ids'][0])
    assert np.array_equal(rule['ids'],first+np.arange(1056))
    faces=indices(mesh).reshape(-1,3)-first
    touched=(faces>=0)&(faces<1056)
    assert np.array_equal(touched.any(1),touched.all(1))
    sub=touched.all(1)
    parts=faces[sub]
    xyz=rule['new'][parts]
    group=np.searchsorted([384,528,912],parts,side='right')
    assert np.all(np.ptp(group,axis=1)==0)
    sector=group[:,0]
    assert np.bincount(sector).tolist()==[636,188,636,188]
    styles=np.array((1,3,2,7),dtype='i')[sector]
    beam=sector==2
    # Only the outer cap lies completely at the end station.
    end=beam&(np.abs(xyz[:,:,1]+.219)<.000004).all(axis=1)
    styles[end]=4
    # Two 5 x 16 rings. Each hole starts at its finishing land.
    socket=beam&(parts.min(1)>=528+224)
    ridge=socket&(np.max(((parts-528-224)%80)//16,axis=1)==2)
    styles[ridge]=5
    styles[socket&~(end|ridge)]=6
    count=np.bincount(styles)
    assert len(count)==8 and np.all(count[1:]>0) and count[5]==64 and count[6]==156,count
    tag=np.zeros(len(faces),dtype='f')
    tag[sub]=styles*.125
    return tag,count


def material(base):
    obj=base.copy()
    obj.name='R26 / Intake arm and recessed face'
    tree=obj.node_tree
    output,=[n for n in tree.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output]
    port=output.inputs['Surface']
    previous=port.links[0].from_socket
    ux,uy=output.location
    attr=tree.nodes.new('ShaderNodeAttribute')
    attr.attribute_name=ATTR
    attr.location=(ux-600,uy-590)

    def ramp(title,data,x,y):
        node=tree.nodes.new('ShaderNodeValToRGB')
        node.location=(x,y)
        node.label=title
        node.color_ramp.interpolation='CONSTANT'
        values=node.color_ramp.elements
        values.remove(values[1])
        for i,item in enumerate(data):
            colour=tuple(item) if isinstance(item,tuple)else (item,)*3
            values.new((i+.5)*.125).color=(*colour,1.)
        tree.links.new(attr.outputs['Fac'],node.inputs[0])
        return node.outputs['Color']

    new=tree.nodes.new('ShaderNodeBsdfPrincipled')
    new.label='Matched finish'
    new.location=(ux+72,uy-215)
    for i,label in enumerate(('Base Color','Roughness','Metallic'),1):
        tree.links.new(ramp(label,[r[i]for r in STYLES],ux-262,uy+45-277*i),new.inputs[label])
    new.inputs['Specular IOR Level'].default_value=.365
    new.inputs['Coat Weight'].default_value=.066
    new.inputs['Coat Roughness'].default_value=.25
    mask=tree.nodes.new('ShaderNodeMath')
    mask.operation='GREATER_THAN'
    mask.inputs[1].default_value=.0625
    mask.location=(ux+70,uy+222)
    tree.links.new(attr.outputs['Fac'],mask.inputs[0])
    choose=tree.nodes.new('ShaderNodeMixShader')
    choose.label=ATTR
    choose.location=(ux+458,uy)
    tree.links.new(mask.outputs[0],choose.inputs[0])
    tree.links.new(previous,choose.inputs[1])
    tree.links.new(new.outputs[0],choose.inputs[2])
    output.location.x+=694.
    tree.links.new(choose.outputs[0],port)
    obj[TAG]=sha256(repr(STYLES).encode()).hexdigest()
    return obj


def surface(scene,rules,cache=None):
    from forebody_fixture_bind import endpoint
    rule=rules['5-0']
    ob=endpoint(scene,rule,True)
    mesh=ob.data
    tag,count=patches(mesh,rule)
    if cache is not None:
        if ATTR not in mesh.attributes:
            a=mesh.attributes.new(ATTR,'FLOAT','FACE')
            a.data.foreach_set('value',tag)
            mesh.update()
        old=ob.active_material
        assert TAG not in old
        key=(ATTR,old)
        if key not in cache:
            cache[key]=material(old)
        slot=ob.material_slots[ob.active_material_index]
        slot.link='OBJECT'
        slot.material=cache[key]
    a=mesh.attributes[ATTR]
    assert a.domain=='FACE' and a.data_type=='FLOAT'
    verify=np.empty(len(tag),'f')
    a.data.foreach_get('value',verify)
    assert np.array_equal(tag,verify)
    mat=ob.active_material
    assert mat[TAG]==sha256(repr(STYLES).encode()).hexdigest()
    layer,=[n for n in mat.node_tree.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output]
    selector=layer.inputs['Surface'].links[0].from_node
    assert selector.label==ATTR and selector.inputs[2].links[0].from_node.type=='BSDF_PRINCIPLED'
    return dict(styles=mat[TAG],facets=count[1:].tolist(),mask=sha256(tag).hexdigest())
