"""Short carbon elements. Preserve the directional weave below a quieter resin.

Read in part coordinates. The smooth window fades out before reaching the
cover and intake. The tricolour is a separate finish after this substrate.
"""
from pathlib import Path
from hashlib import sha256
from forebody_front_field import normal_stamp,hasharr,indices,coordinates,digest
from forebody_lip_band import inspect as lip_check

HERE=Path(__file__).resolve().parent
TAG='Cured outer ply'
SCHEDULE={'SF-26':(.67,.68,.334,.128),'FW48':(.61,.62,.327,.126)}


def signature(code):
    names=('forebody_satin.py','forebody_satin_pass.py','forebody_lip_band.py')
    return sha256((code+''.join(digest(HERE/p) for p in names)).encode()).hexdigest()


def shader(old,code,web=False):
    import bpy
    scale,mute,roughness,metal=(.68,.72,.368,.104) if web else SCHEDULE[code]
    m=old.copy()
    m.name=code+' / '+TAG+(' / Feet' if web else ' / Vanes')
    m[TAG]=code
    graph=m.node_tree
    core=graph.nodes['Principled BSDF']
    count=0

    def node(kind,label):
        nonlocal count
        n=graph.nodes.new('ShaderNode'+kind)
        n.label=label
        n.location=(-2010+(count%7)*255,-2010-(count//7)*267)
        count+=1
        return n

    def put(src,dest):
        if isinstance(src,bpy.types.NodeSocket):graph.links.new(src,dest)
        else:dest.default_value=src

    def calc(mode,a,b=0.):
        n=node('Math',mode.title())
        n.operation=mode
        put(a,n.inputs[0])
        put(b,n.inputs[1])
        return n.outputs[0]

    def smooth(s,lo,hi):
        h=node('MapRange','Rolled edge')
        h.interpolation_type='SMOOTHERSTEP'
        h.clamp=True
        put(s,h.inputs[0])
        put(lo,h.inputs[1])
        put(hi,h.inputs[2])
        return h.outputs[0]

    def source(socket):
        return socket.links[0].from_socket if socket.is_linked else socket.default_value

    loc=node('TexCoord','Part datum').outputs['Object']
    xyz=node('SeparateXYZ','Station, lateral, height')
    put(loc,xyz.inputs[0])
    x,y,z=xyz.outputs
    if web:
        mask=calc('MULTIPLY',smooth(x,-2.625,-2.71),smooth(calc('ABSOLUTE',y),.161,.121))
    else:
        mask=calc('MULTIPLY',smooth(z,.844,.891),smooth(z,1.019,.998))
        mask=calc('MULTIPLY',mask,smooth(x,-.05,.037))
        mask=calc('MULTIPLY',mask,smooth(x,.585,.508))
        mask=calc('MULTIPLY',mask,smooth(calc('ABSOLUTE',y),.093,.113))
    resin=calc('SUBTRACT',1.,calc('MULTIPLY',scale,mask))
    original=[b for b in graph.nodes if b.type=='BUMP']
    assert len(original)>=2
    for n in original:
        port=n.inputs['Strength']
        put(calc('MULTIPLY',source(port),resin),port)

    def bend(name,goal,amount):
        port=core.inputs[name]
        weight=calc('MULTIPLY',mask,amount)
        if name=='Base Color':
            b=node('MixRGB','Black resin over twill')
            put(weight,b.inputs[0])
            put(source(port),b.inputs[1])
            put(goal,b.inputs[2])
            put(b.outputs[0],port)
        else:
            prev=source(port)
            put(calc('ADD',prev,calc('MULTIPLY',calc('SUBTRACT',goal,prev),weight)),port)
    bend('Base Color',(.0047,.0055,.0074,1.),mute)
    bend('Roughness',roughness,.76)
    bend('Metallic',metal,.74)
    bend('Coat Weight',.15,.43)
    return m


def surface(scene):
    obj,=(o for o in scene.objects if o.get('Rolled vane')=='5-0')
    assert obj.visible_get() and len(obj.material_slots)==1
    return obj


def fit(scene,code,cache,exchange):
    import bpy
    old=surface(scene)
    assert TAG not in old and TAG not in scene
    new=old.copy()
    src=old.active_material
    if src not in cache:
        cache[src]=shader(src,code)
    slot=new.material_slots[0]
    slot.link='OBJECT'
    slot.material=cache[src]
    new[TAG]=signature(code)
    assert new.data==old.data and new.active_material!=old.active_material
    exchange(scene.collection,{old:new},'Outer ply')
    scene[TAG]=signature(code)
    bpy.context.view_layer.update()


def inspect(scene,code):
    ob=surface(scene)
    mesh=ob.data
    m=ob.active_material
    assert ob[TAG]==scene[TAG]==signature(code) and m[TAG]==code
    assert all(n.inputs['Strength'].is_linked for n in m.node_tree.nodes if n.type=='BUMP')
    return dict(painted=len(mesh.polygons),vertices=hasharr(coordinates(mesh)),cells=hasharr(indices(mesh)),
                normals=normal_stamp(mesh),factors=list(SCHEDULE[code]))


def validate(deck):
    row=deck['satin']
    code=deck['code']
    assert code in SCHEDULE and row['recipe']==signature(code)
    assert len(row['groups'])==4 and deck['sha256']!=row['parent']
    assert all(v['factors']==list(SCHEDULE[code])for v in row['groups'].values())


def linked(scene,deck,replace):
    code=deck['code']
    fit(scene,code,{},replace)
    assert lip_check(scene,code)==deck['entryLip']['groups']['1']
    assert inspect(scene,code)==deck['satin']['groups']['1']
