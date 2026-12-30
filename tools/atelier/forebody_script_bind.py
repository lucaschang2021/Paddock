"""Install the connected, asymmetric shoulder script on the painted MAC-26.

All pre-existing masters keep their fingerprints. The clear lacquer and
inks use separate masks. Both are evaluated in car coordinates, so there
is no join across the 'a', 'd' or repeated 'l' strokes.
"""
from pathlib import Path
from hashlib import sha256
import bpy
from forebody_enamel import Coat,wire
import forebody_script_line as line

TAG='Reverse script'
BADGE='Cadillac / continuous two-tone line'
PLATE='Cadillac / pigment'
PART='Transfer / cadscript'
SOURCE=Path(__file__).resolve().parent
CODE='MAC-26'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def authors():
    return {k:digest(SOURCE/k)for k in ('forebody_script_line.py','forebody_script_bind.py',line.DIE.name)}


def local(scene):
    groups=set()
    for ob in scene.objects:
        if 'Original finish'not in ob or ob.active_material.get('Finish')!='Nose':continue
        for n in ob.active_material.node_tree.nodes:
            if n.type=='GROUP' and n.label=='Paddock • Nose / '+CODE:groups.add(n.node_tree)
    group,=groups
    assert not group.library
    return group


def origin(node,k):
    link,=node.inputs[k].links
    return link.from_socket


def select(g,key):
    n,=(node for node in g.nodes if node.label==key)
    return n


def inspect(scene):
    g=local(scene)
    trace=select(g,BADGE)
    reverse=select(g,PART)
    plate=select(g,PLATE)
    assert trace.image.colorspace_settings.name=='Non-Color'
    assert trace.image.packed_file and trace.image.size[:]==(1536,360)
    assert sha256(trace.image.packed_file.data).hexdigest()==digest(line.DIE)
    assert origin(plate,0).node==trace and origin(reverse,2).node==plate
    assert origin(reverse,0).node.label=='Script / wear boundary'
    wet=select(g,'Script / film area')
    assert wet.operation=='ABSOLUTE' and len(wet.outputs[0].links)==1
    assert wet.outputs[0].links[0].to_node.operation=='MULTIPLY'
    assert scene[TAG]==g[TAG]==digest(Path(__file__))
    return dict(film=trace.image[PLATE],width=line.SPAN,panel=line.CENTER,
                height=line.HEIGHT,breakMM=line.SPLIT,slope=line.RAKE)


def install(scene):
    g=local(scene)
    if TAG not in g:
        names={n for n in g.nodes}
        c=object.__new__(Coat)
        c.g=g
        dye=select(g,PART)
        previous=origin(dye,2).node
        assert previous.type=='MIX_RGB'
        rail,lower,upper=[origin(previous,i)for i in range(3)]
        substrate=origin(dye,0).node
        assert substrate.operation=='MULTIPLY'
        wall=origin(substrate,0)
        x,y,h=c.xyz(select(g,'Local frame • metres').outputs['Object'])
        run=c.add(x,line.CENTER*.001)
        u=c.plus(c.mul(c.calc('SIGN',y),run),-1000/line.SPAN,.5)
        level=c.plus(run,-line.RAKE,c.sub(h,line.SPLIT*.001))
        v=c.plus(level,1000/line.HEIGHT,(line.BOTTOM-line.BREAK)/(line.BOTTOM-line.TOP))
        uv=c.node('CombineXYZ','Script / coordinates')
        wire(g,u,uv.inputs[0])
        wire(g,v,uv.inputs[1])
        im=bpy.data.images.load(str(line.DIE),check_existing=True)
        assert not im.library
        im.colorspace_settings.name='Non-Color'
        if not im.packed_file:im.pack()
        im[PLATE]=digest(line.DIE)
        print_=c.node('TexImage',BADGE,image=im,extension='EXTEND',interpolation='Linear')
        wire(g,uv.outputs[0],print_.inputs[0])
        inside=c.mul(c.window(u,.012,.988,.008),c.window(v,.033,.967,.014))
        fade=c.mul(wall,inside)
        fade.node.label='Script / wear boundary'
        ink=print_.outputs['Color']
        pigment=c.mix(ink,upper,lower,label=PLATE)
        # Only the transfer has a different scattering lobe. Do not turn
        # the entire bounding rectangle into a matte foil.
        extra=c.calc('ABSOLUTE',c.sub(ink,rail))
        extra.node.label='Script / film area'
        wire(g,extra,substrate.inputs[1])
        wire(g,fade,substrate.inputs[0])
        wire(g,fade,dye.inputs[0])
        wire(g,pigment,dye.inputs[2])
        group=g.nodes.new('NodeFrame')
        group.label='Cadillac   /   One split, two flanks'
        group.use_custom_color=True
        group.color=(.10,.18,.21)
        nodes=[n for n in g.nodes if n not in names and n!=group]
        y0=min(n.location.y for n in names)-620.
        left=dye.location.x-2230.
        for i,n in enumerate(nodes):
            n.parent=group
            n.location=(left+262*(i%9),y0-510*(i//9))
        g[TAG]=digest(Path(__file__))
    scene[TAG]=g[TAG]
    return inspect(scene)
