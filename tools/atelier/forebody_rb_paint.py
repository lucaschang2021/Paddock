"""Develop the RB22 indigo print around the crest, with reversible coverage.

X is measured aft, Y is lateral and H is above ground, all in metres.
Only the upper shoulder is coloured. The lay-up, normal, primary transfers
and their borders remain separate. The physical transfer size and placement
are estimates from the registered overhead image, not sponsor guidelines.
"""
from hashlib import sha256
from pathlib import Path
import bpy
from forebody_enamel import Coat, TARGET, wire
from forebody_brow_art import DIE, WIDTH, CELL, CODES

TAG = 'Paddock • RB22 indigo'
MASTER = '01b14282eae846c669a2e9bb59a172f3c4c2ee5885f0bab477246c22f99581d8'


def identity():
    return sha256(Path(__file__).read_bytes()).hexdigest()


class Indigo(Coat):
    def __init__(self):
        g = self.g = bpy.data.node_groups.new('RB22 / Developed indigo', 'ShaderNodeTree')
        g['Application'] = identity()
        for kind in ('INPUT', 'OUTPUT'):
            for i,k in enumerate(TARGET):
                g.interface.new_socket(name=k, in_out=kind,
                                       socket_type='NodeSocketColor' if not i else 'NodeSocketFloat')
        fraction = g.interface.new_socket(name='Transfer', in_out='INPUT', socket_type='NodeSocketFloat')
        fraction.min_value, fraction.max_value, fraction.default_value = 0., 1., 1.
        start, end = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput')
        base, *film = list(start.outputs)[:6]
        x,y,h = self.xyz(self.node('TexCoord', 'Body metres').outputs['Object'])
        calc, mul, add, sub = self.calc, self.mul, self.add, self.sub
        plus, ramp, band = self.plus, self.ramp, self.window
        z = calc('ABSOLUTE', y)
        # The crest runs inboard towards the diffuser. Once over the
        # crest, include vertical drop in the developed distance.
        rail = plus(x,plus(.177,x,.091),z)
        crest = plus(x,plus(-.178,x,-.179),.631)
        crest = plus(-.076,ramp(-.157,-.485,x),crest)
        turn = mul(ramp(.55,.635,rail),calc('MAXIMUM',sub(crest,h),0.))
        run = add(plus(x,plus(.101,x,.122),z),turn)
        # Variable sizes in two interleaved diagonal screens. The small
        # print breaks up the negative space between larger lozenges.
        u = plus(.993,x,plus(-.118,run,.119))
        v = plus(.118,x,plus(.993,run,.021))
        def tooth(s):
            return calc('ABSOLUTE',sub(calc('FRACT',s),.5))
        def screen(a,b,pitch,lo,hi,fuzz):
            A, B = mul(a,1./pitch), mul(b,1./pitch)
            phase = plus(calc('FLOOR',A),.381966, mul(calc('FLOOR',B),.618687))
            index = calc('FRACT',add(phase,mul(.1736,calc('FLOOR',add(phase,1.618)))))
            edge = add(tooth(A),tooth(B))
            radius = plus(hi-lo,index,lo)
            return ramp(fuzz,-fuzz,sub(edge,radius))
        large = screen(u,v,.085,.115,.415,.033)
        small = screen(add(u,.02125),add(v,.02125),.0425,.066,.265,.053)
        ink = calc('MAXIMUM',large,mul(small,.764))
        # The vertical cockpit rail shares the material. A projection
        # on it would stretch each lozenge down to a false panel seam.
        n = self.node('VectorTransform', 'Shoulder normal',vector_type='NORMAL',
                      convert_from='WORLD',convert_to='OBJECT')
        wire(g,self.node('NewGeometry').outputs['Normal'],n.inputs[0])
        top = self.xyz(n.outputs[0])[2]
        field = mul(band(x,-.602,.853,.043),ramp(.323,.373,z),ramp(.362,.411,h),
                    ramp(.453,.535,plus(x,plus(.219,x,.188),h)),ramp(.115,.537,top))
        red,_,blue = self.xyz(base)
        dye = mul(ramp(.075,.023,red),ramp(.011,.033,sub(blue,red)))
        wet = mul(field,dye,start.outputs['Transfer'])
        indigo = self.mix(ink,'192e74','0b1643',label='Two screens under clear')
        shade = self.mix(wet,base,indigo,label='Upper shoulder')
        # Reuse the exact DAMAC die of the rail. The left/right shapes
        # have opposite longitudinal reading directions.
        assert sha256(DIE.read_bytes()).hexdigest()==MASTER
        source = bpy.data.images.load(str(DIE),check_existing=True)
        cols,rows = source.size
        assert (cols,rows)==(WIDTH,CELL*len(CODES)) and source.channels==4
        t = plus(mul(calc('SIGN',y),add(x,.419)),-1./.246,.5)
        f = plus(sub(z,.395),1./.044,.5)
        uv = self.node('CombineXYZ','Top transfer')
        wire(g,t,uv.inputs[0])
        row = CELL*CODES.index('RB22')+240
        wire(g,plus(f,-90./rows,1.-row/rows),uv.inputs[1])
        bitmap = self.node('TexImage','DAMAC / developed',image=source,extension='CLIP')
        wire(g,uv.outputs[0],bitmap.inputs[0])
        imprint = mul(band(f,0.,1.,.008),ramp(.555,.585,h),
                      bitmap.outputs['Alpha'],start.outputs['Transfer'])
        wire(g,self.mix(imprint,shade,'f1f0ec',label='Upper lettering'),end.inputs[0])
        # The engine cover, sides and exposed weave keep their own films.
        # Preserve existing clearcoat roughness and metallic response.
        for i,old in enumerate(film):
            out = plus(imprint,sub(.031,old),old) if i==4 else old
            wire(g,out,end.inputs[i+1])
        self.layout(end)


def shoulders(sc):
    return [o.active_material for o in sc.objects if 'Original finish' in o
            and o.active_material.get('Finish') == 'Shoulder']


def apply(sc, code, groups=None):
    assert code == 'RB22' and TAG not in sc
    if groups is None:
        groups = {}
    if TAG not in groups:
        groups[TAG] = Indigo().g
    for m in shoulders(sc):
        if TAG in m:
            assert m[TAG] == identity()
            continue
        assert not m.library
        t = m.node_tree
        p, = [n for n in t.nodes if n.type == 'BSDF_PRINCIPLED']
        layer = t.nodes.new('ShaderNodeGroup')
        layer.node_tree = groups[TAG]
        layer.label = TAG
        layer.width = 255.
        layer.location = p.location
        layer.use_custom_color = True
        layer.color = (.067,.131,.31)
        for n in t.nodes:
            if n.type in ('BSDF_PRINCIPLED','OUTPUT_MATERIAL'):
                n.location.x += 332.
        for k in TARGET:
            v = p.inputs[k]
            assert v.is_linked
            wire(t,v.links[0].from_socket,layer.inputs[k])
            wire(t,layer.outputs[k],v)
        m[TAG] = identity()
    sc[TAG] = identity()
    return inspect(sc,code)


def inspect(sc, code):
    assert code == 'RB22' and sc[TAG] == identity()
    assert sha256(DIE.read_bytes()).hexdigest() == MASTER
    parts = shoulders(sc)
    assert len(parts) == 2
    for m in parts:
        assert not m.library and m[TAG] == identity()
        p, = [n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED']
        q, = [n for n in m.node_tree.nodes if n.label == TAG]
        assert q.node_tree['Application'] == identity() and q.inputs['Transfer'].default_value == 1.
        assert all(q.inputs[k].is_linked and p.inputs[k].links[0].from_node == q for k in TARGET)
        die, = [n.image for n in q.node_tree.nodes if n.type == 'TEX_IMAGE']
        assert not die.is_missing and Path(bpy.path.abspath(die.filepath)).resolve() == DIE.resolve()
    return {'Shoulder': len(parts), 'print': MASTER}
