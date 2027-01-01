"""Re-seat the RB22 side lettering on the downwash shoulder.

The linked UVs describe the old lay-up. Keep every chart and the underlying
clear film. Strip only the displaced light ink on the outboard face and use
the approved master again in chassis metres. No view-dependent billboard.
"""
from pathlib import Path
from math import sin, cos, radians
from forebody_index import digest, read

HERE = Path(__file__).resolve().parent
TAG = 'RB22 / Side registration'
LAYER = 'Paddock • Shoulder / RB22'
MASTER = HERE/'CircuitPrint.png'
INK = '20b9ba3cdcded10f1311f1c52ae3c56548766ae45838cac828b5ea1fdff5c468'
# [x aft, height, length, depth, climb towards nose (degrees)]
DIE = [.175, .388, 1.008, .132, 12.7]


def authors():
    return {p:digest(HERE/p) for p in ('forebody_rb_register.py', 'forebody_rb_film.py',
                                        'forebody_enamel.py', 'forebody_rb_paint.py')}


def validate(deck):
    q=deck['register']
    assert deck['code']=='RB22' and 'inlet' in deck
    assert q['authors']==authors() and digest(MASTER)==INK
    assert set(q['groups'])==set('1234')
    assert all(k==dict(sides=2, master=INK, die=DIE) for k in q['groups'].values())


def graph():
    import bpy
    from forebody_enamel import Coat, wire, TARGET
    # Use Coat's socket helpers without constructing a second finish material.
    c=Coat.__new__(Coat)
    g=c.g=bpy.data.node_groups.new(TAG,'ShaderNodeTree')
    g['Application']=digest(Path(__file__))
    for direct in ('INPUT','OUTPUT'):
        for j,name in enumerate(TARGET):
            kind='NodeSocketFloat' if j else 'NodeSocketColor'
            g.interface.new_socket(name=name,in_out=direct,socket_type=kind)
    source=g.nodes.new('NodeGroupInput')
    target=g.nodes.new('NodeGroupOutput')
    base=source.outputs[0]
    metres=c.node('TexCoord','Chassis metres').outputs['Object']
    x,y,h=c.xyz(metres)
    z=c.calc('ABSOLUTE',y)
    w=c.window
    step=c.ramp
    mul=c.mul
    # The old ink affected the colour, binder and roughness atlases.
    # Restoring just the pigment leaves a shadow under raking light.
    # Replace the whole transfer lane, fading into the pristine blue.
    old=c.plus(.231,x,h)
    band=mul(step(.305,.327,z),w(x,-.383,.732,.035),w(old,.263,.524,.026))
    noise=c.node('TexNoise','Ink tooth')
    wire(g,metres,noise.inputs['Vector'])
    noise.inputs['Scale'].default_value=1540.
    noise.inputs['Detail'].default_value=1.6
    tooth=c.sub(noise.outputs['Fac'],.5)
    shade=c.mix(step(.242,.584,h),'0a102d','132563',label='Indigo stock')
    stock=c.scale(shade,c.plus(.156,tooth,1.))
    clean=c.mix(band,base,stock,label='Continuous substrate')
    # x-axis reversal and opposite in-plane rake keep both sides legible.
    x0,z0,width,height,angle=DIE
    t=radians(angle)
    dx,dh=c.sub(x,x0),c.sub(h,z0)
    u=c.plus(mul(c.calc('SIGN',y),c.plus(-cos(t),dx,mul(sin(t),dh))),1./width,.5)
    v=c.plus(c.plus(sin(t),dx,mul(cos(t),dh)),1./height,.5)
    stamp=read(HERE/'impressions.json')['oracle']
    l,top,r,b=stamp['box']
    bitmap=bpy.data.images.load(str(MASTER),check_existing=True)
    nx,ny=bitmap.size
    assert digest(MASTER)==INK and (l,top,r,b)==(2569,1715,3288,1809)
    assert (nx,ny)==(3584,2571) and bitmap.channels==4
    uv=c.node('CombineXYZ','Master crop')
    wire(g,c.plus(u,(r-l)/nx,l/nx),uv.inputs[0])
    wire(g,c.plus(v,(b-top)/ny,1.-b/ny),uv.inputs[1])
    plate=c.node('TexImage','ORACLE / positive',image=bitmap,extension='CLIP',interpolation='Linear')
    plate['Origin']=stamp['url']
    plate['Reference']=stamp['sha256']
    wire(g,uv.outputs[0],plate.inputs[0])
    alpha=mul(plate.outputs['Alpha'],w(u,0.,1.,.0006),w(v,0.,1.,.001),step(.312,.322,z))
    wire(g,c.mix(alpha,clean,'f4f3f0',label='Screen ink'),target.inputs[0])
    # Under the finish multipliers. Blue lacquer, then screen ink. No
    # change to the underlying fibre normals or panel break geometry.
    navy=(.302,.235,.282,.172,.047)
    white=(.354,.235,.159,.211,.024)
    for i,(u,t) in enumerate(zip(navy,white),1):
        prior=source.outputs[i]
        material=c.plus(alpha,t-u,u)
        if i==1:material=c.plus(.055,tooth,material)
        wire(g,c.plus(band,c.sub(material,prior),prior),target.inputs[i])
    c.layout(target)
    return g


def release_session(tree):
    """Remove the GP projection before registering our die in all six channels.

    The session print reaches the top of the inlet. It extends beyond the
    bounds of the stock (side-view) decal, so simply clearing a taller band
    would also wipe the diamond screens. Resolve it at the source instead.
    """
    from forebody_enamel import Coat,wire
    old=[n for n in tree.nodes if n.label=='Oracle • downwash']
    if not old:
        return
    obsolete,=old
    assert obsolete.type=='TEX_IMAGE'
    # The same coverage drives colour, metallic, coat and roughness.
    link,=obsolete.outputs['Alpha'].links
    assert link.to_node.type=='MATH' and link.to_node.operation=='MULTIPLY'
    gate=link.to_socket
    tree.links.remove(link)
    gate.default_value=0.
    tree.nodes.remove(obsolete)

    # The second 'l' on the inboard rail also projected a white sliver on
    # the outer shoulder. Stop that transfer in the valley between skins.
    text,=[n for n in tree.nodes if n.label=='Red Bull • shoulder']
    alpha=text.outputs['Alpha']
    target,=[link.to_socket for link in alpha.links]
    c=Coat.__new__(Coat)
    c.g=tree
    position=c.node('TexCoord','Inboard print • m').outputs['Object']
    _,width,_=c.xyz(position)
    mask=c.ramp(.382,.361,c.calc('ABSOLUTE',width))
    wire(tree,c.mul(mask,alpha),target)


def apply(sc,cache=None):
    from forebody_enamel import wire, TARGET
    from forebody_rb_paint import shoulders
    if cache is None:cache={}
    if TAG not in cache:cache[TAG]=graph()
    assert TAG not in sc
    for mat in shoulders(sc):
        if TAG in mat:continue
        tree=mat.node_tree
        release_session(tree)
        varnish,=[n for n in tree.nodes if n.label==LAYER]
        paint=tree.nodes.new('ShaderNodeGroup')
        paint.node_tree=cache[TAG]
        paint.width=235
        paint.label=TAG
        paint.location=varnish.location
        paint.use_custom_color=True
        paint.color=(.065,.11,.25)
        for n in tree.nodes:
            if n!=paint and n.location.x>=paint.location.x:n.location.x+=310.
        for name in TARGET:
            socket=varnish.inputs[name]
            previous,=socket.links
            wire(tree,previous.from_socket,paint.inputs[name])
            wire(tree,paint.outputs[name],socket)
        mat[TAG]=digest(Path(__file__))
    sc[TAG]=digest(Path(__file__))
    return inspect(sc)


def inspect(sc):
    import bpy
    from forebody_rb_paint import shoulders, inspect as finish
    assert finish(sc,'RB22')['Shoulder']==2
    assert sc[TAG]==digest(Path(__file__))
    for mat in shoulders(sc):
        q,=[n for n in mat.node_tree.nodes if n.label==TAG]
        layer,=[n for n in mat.node_tree.nodes if n.label==LAYER]
        assert mat[TAG]==q.node_tree['Application']==sc[TAG]
        assert not any(n.label=='Oracle • downwash' for n in mat.node_tree.nodes)
        assert sum(n.label=='ORACLE / positive' for n in q.node_tree.nodes)==1
        assert len(q.inputs)==len(q.outputs)==6
        for channel in q.inputs:
            assert channel.is_linked and layer.inputs[channel.name].links[0].from_node==q
        stamp,=[n.image for n in q.node_tree.nodes if n.type=='TEX_IMAGE']
        assert not stamp.is_missing and Path(bpy.path.abspath(stamp.filepath)).resolve()==MASTER
    return dict(sides=2,master=INK,die=DIE)
