"""Fit the SF-26 upper vanes and FW48 pairs without moving the cameras or changing UVs."""
from pathlib import Path
import forebody_front_field as field
import forebody_lip_band as lip
from forebody_fixture_bind import endpoint
from forebody_index import read,digest

HERE=Path(__file__).resolve().parent
MODELS={'SF-26':(194,250,252),'FW48':(182,241,242,243,244)}
SLOTS={'5-0'}
STAMP='Rolled vane'


def title(code):
    assert code in MODELS
    return 'Vanes'


def label(code):
    return code+'-'+title(code)


def authors():
    return {p:digest(HERE/p) for p in (
        'forebody_sf_vane_bind.py','forebody_sf_vane_pass.py','forebody_front_field.py',
        'forebody_lip_band.py','forebody_fixture_bind.py')}


def jobs(root,plan):
    code=plan['code']
    ids = MODELS[code]
    rec=root/'Checks'/(label(code)+'.json')
    doc=read(rec)
    assert doc['code']==code and digest(rec)==plan['checks']
    assert doc['sha256']==plan['source']==digest(root/(label(code)+'.step'))
    assert plan['patch']==digest(root/(label(plan['code'])+'Patch.npz'))
    assert [q['id'] for q in doc['items']]==[683+i for i in ids]
    for ledger in (doc,plan):
        for name,h in ledger['authors'].items():
            assert Path(name).name==name and digest(HERE/name)==h,name
    return doc['items']


def validate(root,deck):
    layer=deck['vanes']
    assert layer['authors']==authors() and layer['packet']['code']==deck['code']
    groups=layer['groups']
    assert set(groups)==set('12345') and all(groups[k]==groups['1'] for k in '234')
    assert set(groups['1'])==SLOTS
    assert set(groups['5'])=={str(q['id']) for q in jobs(root,layer['packet'])}


def fields(root,plan):
    import numpy as np
    path=root/(label(plan['code'])+'Patch.npz')
    signature=plan['patch']
    assert not path.is_symlink() and digest(path)==signature
    rules={}
    with np.load(path,allow_pickle=False) as z:
        for k in z.files:
            name,col=k.split('_')
            slot=rules.setdefault(name,dict(digest=signature,key=name,name=name,code=plan['code']))
            slot[col]=z[k].tolist() if col=='dims' else z[k]
    assert set(rules)==SLOTS
    return rules

STRIP='SF26 / Tricolore'
COLOURS=('009246','f4f5f0','ce2b37')


def enamel(source):
    """Embed the finish directly on the two upper returns without a coplanar decal."""
    from forebody_enamel import srgb
    mat=source.copy()
    mat.name=STRIP
    mat[STRIP]=[.307,.397,.969,.981]
    graph=mat.node_tree
    out,=tuple(n for n in graph.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output)
    previous,=out.inputs['Surface'].links
    shader=previous.from_socket
    def node(key,label,x,y):
        n=graph.nodes.new(key)
        n.name=n.label=label
        n.location=(x,y)
        return n
    def put(value,socket):
        if hasattr(value,'node'):
            graph.links.new(value,socket)
        else:
            socket.default_value=value
    def op(label,kind,a,b,x,y):
        n=node('ShaderNodeMath',label,x,y)
        n.operation=kind
        put(a,n.inputs[0])
        if b is not None:
            put(b,n.inputs[1])
        return n.outputs[0]
    loc=node('ShaderNodeTexCoord','Fairing coordinates',-1750,1420)
    axis=node('ShaderNodeSeparateXYZ','Manufacturing axes',-1520,1390)
    put(loc.outputs['Object'],axis.inputs[0])
    X,Y,Z=axis.outputs
    ry=op('Outboard','ABSOLUTE',Y,None,-1310,1210)
    def interval(label,q,mid,scale,y):
        delta=op(label+' offset','SUBTRACT',q,mid,-1100,y)
        norm=op(label+' normalised','MULTIPLY',delta,scale,-890,y)
        a=op(label+' distance','ABSOLUTE',norm,None,-670,y)
        return norm,op(label+' window','LESS_THAN',a,1.,-465,y)
    u,unit=interval('Chord',X,.352,1./.045,1640)
    _,height=interval('Height',Z,.975,1./.006,1240)
    _,width=interval('Outside face',ry,.1725,1./.0025,1040)
    plate=op('Two fins','MULTIPLY',height,width,-265,1240)
    coverage=op('Registration','MULTIPLY',unit,plate,-48,1400)
    ramp=node('ShaderNodeValToRGB','Green  /  white  /  red',-172,1800)
    tone=ramp.color_ramp
    tone.interpolation='CONSTANT'
    tone.elements.new(.3333333)
    for i,colour in enumerate(COLOURS):
        tone.elements[i].position=i/3.
        tone.elements[i].color=srgb(colour)
    fraction=op('Along chord','MULTIPLY',u,.5,-637,1840)
    put(op('Flag position','ADD',fraction,.5,-430,1840),ramp.inputs['Fac'])
    coat=node('ShaderNodeBsdfPrincipled','Printed varnish',133,1760)
    put(ramp.outputs['Color'],coat.inputs['Base Color'])
    for key,value in [('Roughness',.331),('Coat Weight',.11),('Coat Roughness',.165)]:
        put(value,coat.inputs[key])
    mix=node('ShaderNodeMixShader','Keep exposed weave',510,812)
    put(coverage,mix.inputs[0])
    put(shader,mix.inputs[1])
    put(coat.outputs[0],mix.inputs[2])
    put(mix.outputs[0],out.inputs['Surface'])
    out.location=(818,840)
    return mat


def badge(obj,cache):
    # Object-space rectangular windows are confined to the outboard face of
    # the two rolled tips. The inner face stays carbon in the primary photo.
    import numpy as np
    p=field.coordinates(obj.data)
    f=field.indices(obj.data).reshape(-1,3)
    x,y,z=p[f].mean(1).T
    band=(abs(x-.352)<.045)&(abs(abs(y)-.1725)<.0025)&(abs(z-.975)<.006)
    assert int(band.sum())>30
    assert all(np.count_nonzero(band&(y*s>0))>15 for s in (-1,1))
    idx=np.empty(len(f),'i')
    obj.data.polygons.foreach_get('material_index',idx)
    selected,=np.unique(idx[band])
    slot=obj.material_slots[int(selected)]
    key=(slot.material,STRIP)
    if key not in cache:
        cache[key]=enamel(slot.material)
    slot.link='OBJECT'
    slot.material=cache[key]
    obj[STRIP]=int(band.sum())


def apply(scene,rules,replace,cache):
    import bpy
    swaps={}
    for name,r in rules.items():
        old=endpoint(scene,r,False)
        assert STAMP not in old
        new=old.copy()
        key=(old.data,name)
        if key not in cache:
            mesh=field.shape(old.data,r)
            for prop in old.data.keys():
                if prop not in mesh:
                    mesh[prop]=old.data[prop]
            cache[key]=mesh
        field.attach(new,cache[key])
        new[STAMP]=name
        assert new.active_material==old.active_material and old not in swaps
        assert new.parent==old.parent and len(new.modifiers)==len(old.modifiers)
        if lip.TAG in scene and r['code']=='SF-26':
            badge(new,cache)
        swaps[old]=new
    replace(scene.collection,swaps,'Vanes')
    bpy.context.view_layer.update()
    assert not set(swaps).intersection(scene.objects)


def inspect(scene,rules):
    status={}
    for name,r in rules.items():
        ob=endpoint(scene,r,True)
        assert ob[STAMP]==name and ob.visible_get()
        status[name]=field.check(ob,r)
        if lip.TAG in scene and r['code']=='SF-26':
            assert ob[STRIP]>30 and any(STRIP in slot.material for slot in ob.material_slots if slot.material)
    return status


def install(scene,root,deck,replace):
    rules=fields(root,deck['vanes']['packet'])
    apply(scene,rules,replace,{})
    status=inspect(scene,rules)
    if lip.TAG in scene:
        assert lip.inspect(scene,deck['code'])==deck['entryLip']['groups']['1']
    for key,row in status.items():
        expected=deck['vanes']['groups']['1'][key]
        assert all(row[k]==expected[k] for k in ('vertices','triangles'))
