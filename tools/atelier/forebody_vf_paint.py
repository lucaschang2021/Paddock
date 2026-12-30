"""VF-26, Bahrain. Body-colour mirror pedestal and unbroken shoulder.

Keep the race numbers, upper access hatch, narrow black piping, lettering,
carbon crossbar and complete optical cassette from the base assembly.
"""
from hashlib import sha256
from pathlib import Path

import bpy
from forebody_enamel import Coat, TARGET, wire

TAG = 'Paddock • VF-26 shoulder'
PAPER = 'e8e7e4'


def identity():
    return sha256(Path(__file__).read_bytes()).hexdigest()


class Return(Coat):
    """Apply pigment and binder in the part frame, ahead of lighting."""
    def __init__(self, key):
        g = self.g = bpy.data.node_groups.new('VF-26 / White return / '+key, 'ShaderNodeTree')
        g['Application'] = identity()
        for kind in ('INPUT', 'OUTPUT'):
            for j,k in enumerate(TARGET):
                g.interface.new_socket(name=k, in_out=kind,
                                       socket_type='NodeSocketColor' if not j else 'NodeSocketFloat')
        amount = g.interface.new_socket(name='Transfer', in_out='INPUT', socket_type='NodeSocketFloat')
        amount.min_value, amount.max_value, amount.default_value = 0., 1., 1.
        start = g.nodes.new('NodeGroupInput')
        end = g.nodes.new('NodeGroupOutput')
        colour,*film = list(start.outputs)[:6]
        x, y, h = self.xyz(self.node('TexCoord', 'Body metres').outputs['Object'])
        z = self.calc('ABSOLUTE', y)
        mul, ramp, band = self.mul, self.ramp, self.window
        if key == 'Weave':
            # White from the intake roof to just below the arm. The
            # horizontal lower foil begins above 664 mm and stays bare.
            region = mul(band(x,-.608,-.457,.002),band(z,.494,.554,.002),
                         band(h,.573,.661,.0015))
            lacquer = (.361,.289,.118,.183,.057)
        elif key == 'Nose':
            # Preserve the main red stripe, its black keyline, the Orion
            # transfer below it and the tapered centre of the hatch.
            level = self.plus(.026, self.sub(-1.,x), h)
            cove = self.plus(-.081,self.add(x,.938), z)
            corner = mul(band(x,-.754,-.412,.017),ramp(.218,.245,z),ramp(.615,.624,h))
            region = mul(band(x,-1.294,-.308,.013),self.calc('MAXIMUM',corner,ramp(.631,.634,level)),
                         ramp(.149,.157,cove))
            lacquer = (.329,.285,.149,.147,.081)
        else:
            assert key == 'Shoulder'
            # The engine-cover stripe must not be projected through the
            # body onto the inlet shoulder. Keep the outer HAAS transfer.
            drop = self.plus(x, self.plus(.09,x,.135), h)
            # This material also contains the black mirror casing (lowest
            # measured point 685.2 mm) and the secondary engine-cover film.
            # The intake lip peaks at 645.1 mm. Stop in the clear gap.
            area = mul(band(x,-.791,-.248,.008),ramp(.456,.487,drop),ramp(.211,.255,z),
                       ramp(.665,.653,h))
            r,green,_ = self.xyz(colour)
            red = ramp(.024,.102,self.sub(r,green))
            shelf = mul(band(x,-.792,-.365,.012),ramp(.594,.607,h))
            region = mul(area,self.calc('MAXIMUM',red,shelf))
            lacquer = (.331,.286,.138,.169,.077)
        mask = mul(region,start.outputs['Transfer'])
        pigment = self.mix(mask,colour,PAPER,label='Opaque white thermoset')
        wire(g,pigment,end.inputs[0])
        for j,(old,width) in enumerate(zip(film,lacquer,strict=True)):
            wire(g,self.plus(mask,self.sub(width,old),old),end.inputs[j+1])
        self.layout(end)


def target(ob):
    if 'Original finish' not in ob:
        return
    section = ob.active_material.get('Finish')
    if section == 'Weave' and not ob.name.startswith('Sidepod '):
        return
    if section in ('Nose','Shoulder','Weave'):
        return section


def apply(sc,code,groups=None):
    assert code == 'VF-26' and TAG not in sc
    if groups is None:
        groups = {}
    mark = identity()
    for ob in sc.objects:
        key = target(ob)
        if not key:
            continue
        slot = ob.active_material
        if TAG in slot:
            assert slot[TAG] == mark
            continue
        assert not slot.library
        t = slot.node_tree
        p, = [n for n in t.nodes if n.type=='BSDF_PRINCIPLED']
        if key not in groups:
            groups[key] = Return(key).g
        node = t.nodes.new('ShaderNodeGroup')
        node.node_tree = groups[key]
        node.label = TAG
        node.width = 262.
        node.location = p.location
        node.use_custom_color = True
        node.color = (.316,.157,.138)
        p.location.x += 351.
        for n in t.nodes:
            if n.type == 'OUTPUT_MATERIAL':
                n.location.x += 351.
        for k in TARGET:
            socket = p.inputs[k]
            assert socket.is_linked
            wire(t,socket.links[0].from_socket,node.inputs[k])
            wire(t,node.outputs[k],socket)
        slot[TAG] = mark
    sc[TAG] = mark
    return inspect(sc,code)


def inspect(sc,code):
    mark = identity()
    assert code == 'VF-26' and sc[TAG] == mark
    total = {}
    for ob in sc.objects:
        key = target(ob)
        if not key:
            continue
        slot = ob.active_material
        assert not slot.library and slot[TAG] == mark
        total[key] = total.get(key,0)+1
        p, = [n for n in slot.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
        q, = [n for n in slot.node_tree.nodes if n.label==TAG]
        assert q.node_tree['Application']==mark and q.inputs['Transfer'].default_value==1.
        assert all(q.inputs[k].is_linked and p.inputs[k].links[0].from_node==q for k in TARGET)
    assert total == {'Nose':1,'Shoulder':2,'Weave':2}, (sc.name,total)
    return total
