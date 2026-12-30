"""Removable silver film for the W17 cowling and the two shoulder rails."""
from pathlib import Path
from hashlib import sha256
import bpy

from forebody_enamel import Coat, wire, TARGET
from forebody_silver import FOIL, stamp

TAG = 'Paddock • W17 silver foils'


def identity():
    return sha256(Path(__file__).read_bytes()+stamp().encode()).hexdigest()


def sections(code):
    assert code == 'W17'
    return ('Cover', 'Shoulder')


class Spoke(Coat):
    """One three-armed print, with two silver densities on each arm."""
    def __init__(self):
        g = self.g = bpy.data.node_groups.new('Metal transfer · three blades', 'ShaderNodeTree')
        for name in ('Across', 'Drop', 'Radius'):
            g.interface.new_socket(name=name, in_out='INPUT', socket_type='NodeSocketFloat')
        g.interface.new_socket(name='Silver', in_out='OUTPUT', socket_type='NodeSocketFloat')
        first = g.nodes.new('NodeGroupInput')
        end = g.nodes.new('NodeGroupOutput')
        x, y, r = list(first.outputs)[:3]
        a = self.calc('ABSOLUTE', x)
        b = self.plus(.5, y, self.mul(.8660254, a))
        c = self.mul(-1., y)
        t = self.calc('MAXIMUM', b, c)
        side = self.plus(.5, a, self.mul(-.8660254, y))
        direction = self.plus(-2., self.calc('LESS_THAN', x, 0.), 1.)
        side = self.mul(direction, side)
        cross = self.plus(self.calc('GREATER_THAN', c, b), self.sub(x, side), side)
        edge = self.plus(4.94, self.calc('ABSOLUTE', cross), t)
        shade = self.plus(.214, self.ramp(-.84, .84, cross), .418)
        value = self.mul(shade, self.ramp(1.55, -1.55, self.sub(edge, r)))
        wire(g, value, end.inputs['Silver'])
        self.layout(end)


class Substrate(Coat):
    """Select obsolete ink on the old print, not the reshaped body.

    The engine chart on the 8192 atlas is symmetric about U=4352.
    The rear wordmark ends at row 3194. The next row of obsolete
    transfers begins at 3203. Protect the ends of SOLERA at row 3848.
    Clean the carrier in all channels before applying the new foil.
    """
    def __init__(self, key):
        g = self.g = bpy.data.node_groups.new('W17 / Clean stock / '+key, 'ShaderNodeTree')
        g.interface.new_socket(name='Colour', in_out='INPUT', socket_type='NodeSocketColor')
        g.interface.new_socket(name='Release', in_out='OUTPUT', socket_type='NodeSocketFloat')
        start, end = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput')
        band, mul, sub, ramp = self.window, self.mul, self.sub, self.ramp
        if key == 'Cover':
            u,v,_ = self.xyz(self.node('TexCoord', 'Registered print').outputs['UV'])
            d = self.calc('ABSOLUTE', sub(mul(8192.,u),4352.))
            row = mul(8192.,sub(1.,v))
            field = mul(ramp(598.,594.,d),band(row,3198.,3908.,1.5))
            protect = mul(band(d,181.,263.,1.),ramp(3840.,3844.,row))
            erase = mul(field,sub(1.,protect))
            # The original lettering has a faint navy rectangle behind it.
            # Only neutralise the carrier. Preserve the ink and its fringe.
            r,_,_ = self.xyz(start.outputs[0])
            backing = mul(band(row,2853.,3198.,1.5),band(d,71.,244.,1.),ramp(.013,.0063,r))
            # Two residual underlines from the original transfer, on the
            # inner edge of the lettering. They follow different tapers.
            def sliver(lo,hi,offset,slope):
                centre = self.plus(slope,sub(row,3000.),offset)
                return mul(band(row,lo,hi,.75),band(sub(d,centre),-5.,5.,1.))
            right = mul(ramp(.532,.535,u),sliver(2949.,3000.,107.,.1606))
            left = mul(ramp(.532,.529,u),sliver(3074.,3126.,104.65,.2568))
            mask = self.calc('MAXIMUM', self.calc('MAXIMUM',erase,backing), self.add(left,right))
        else:
            # The two rails occupy different charts. Match the original
            # print in the exposed section, clear of the sidepod graphics.
            x,y,h = self.xyz(self.node('TexCoord', 'Body metres').outputs['Object'])
            z = self.calc('ABSOLUTE', y)
            mask = mul(band(x,.676,1.571,.006),band(h,.47,.894,.007),
                       ramp(.721,.758,self.plus(.167,z,x)),band(z,.155,.320,.011))
        wire(g, mask, end.inputs['Release'])
        self.layout(end)

    def clean(self, tree):
        plates = [n for n in tree.nodes if n.type == 'TEX_IMAGE' and n.image and
                  'circuit' in n.image.name.lower() and n.outputs[0].is_linked]
        assert len(plates) >= 2, [n.image.name for n in plates]
        ink = next(n for n in plates if 'circuit.png' in n.image.name.lower())
        assert any('circuit-rm.png' in n.image.name.lower() for n in plates)
        release = tree.nodes.new('ShaderNodeGroup')
        release.node_tree = self.g
        release.label = 'Registered unprinted stock'
        release.location = ink.location.x+265., ink.location.y+238.
        coord = tree.nodes.new('ShaderNodeCombineXYZ')
        coord.location = ink.location.x-440., ink.location.y-280.
        # A uniform 50 px square in both atlases (12/12/15 and 232/60/13).
        coord.inputs[0].default_value = 4135.5/8192.
        coord.inputs[1].default_value = 1.-3275.5/8192.
        for n in plates:
            assert list(n.image.size)==[8192,8192], n.image.name
            plugs = [l.to_socket for l in n.outputs[0].links]
            clean = tree.nodes.new('ShaderNodeTexImage')
            clean.image = n.image
            clean.label = 'Graphite sample'
            clean.location = n.location.x-227., n.location.y-192.
            clean.hide = True
            wire(tree,coord.outputs[0],clean.inputs[0])
            mix = tree.nodes.new('ShaderNodeMixRGB')
            mix.location = n.location.x+263., n.location.y-34.
            mix.label = 'Bare graphite / '+n.image.name
            for i, source in enumerate((release.outputs[0], n.outputs[0], clean.outputs[0])):
                wire(tree,source,mix.inputs[i])
            for plug in plugs:
                wire(tree,mix.outputs[0],plug)
        wire(tree,ink.outputs[0],release.inputs[0])


class Transfer(Coat):
    def __init__(self, code, key):
        g = self.g = bpy.data.node_groups.new('W17 / Foil / '+key, 'ShaderNodeTree')
        g['Application'] = identity()
        for kind in ('INPUT', 'OUTPUT'):
            for j, field in enumerate(TARGET):
                g.interface.new_socket(name=field, in_out=kind,
                                       socket_type='NodeSocketColor' if not j else 'NodeSocketFloat')
        control = g.interface.new_socket(name='Transfer', in_out='INPUT', socket_type='NodeSocketFloat')
        control.min_value, control.max_value, control.default_value = 0., 1., 1.
        start, end = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput')
        colour, *film = list(start.outputs)[:6]
        add, sub, mul, ramp, band = self.add, self.sub, self.mul, self.ramp, self.window
        xyz = self.node('TexCoord', 'Body metres').outputs['Object']
        x, y, h = self.xyz(xyz)
        z = self.calc('ABSOLUTE', y)
        # Mask out the ridge and the neighbouring wordmarks. Both body
        # panels share one continuous developed-height field. Keep the
        # original ink and material outputs beyond the transfer.
        run = self.plus(.167, z, x)
        # On the new surface the wordmark is displaced relative to
        # the old projection. Reserve its actual UV silhouette.
        rear = 0.
        if key == 'Cover':
            u,v,_ = self.xyz(self.node('TexCoord', 'Rear print').outputs['UV'])
            d = self.calc('ABSOLUTE', sub(mul(8192.,u),4352.))
            row = mul(8192., sub(1.,v))
            r,_,_ = self.xyz(colour)
            rear = mul(band(d,71.,244.,1.), band(row,2853.,3198.,1.5),
                       ramp(.011,.125,r))
        upper = mul(band(x, .399, .816), band(h, .748, 1.15))
        if key == 'Shoulder':
            edge = ramp(.137, .169, z)
        else:
            edge = ramp(.024, .038, z)
        region = mul(band(x, .676, 1.507, .006), band(h, .492, .894, .007),
                     ramp(.721, .758, run), ramp(.32, .304, z),
                     edge, sub(1., rear), sub(1., upper), start.outputs['Transfer'])
        X = mul(1000., x)
        T = self.plus(-800., h, mul(600., z))
        unit = Spoke().g
        value = 0.
        for i, (centre, drop, radius) in enumerate(FOIL):
            s = self.node('Group', 'Silver foil / '+str(i+1), node_tree=unit)
            wire(g, sub(X, float(centre)), s.inputs[0])
            wire(g, sub(T, float(drop)), s.inputs[1])
            wire(g, float(radius), s.inputs[2])
            value = self.calc('MAXIMUM', value, s.outputs['Silver'])
        silver = ramp(.02, .39, value)
        pigment = self.mix(value, colour, 'f9faff', label='Split silver print')
        result = self.mix(region, colour, pigment, label='Clear at the edges')
        wire(g, result, end.inputs[0])
        # Only the silver arms receive a new binder. Between them the
        # original lacquer and its reflections continue uninterrupted.
        foil = (.307, .381, .291, .164, .556)
        mask = mul(region, silver)
        for j, (old, flash) in enumerate(zip(film, foil, strict=True)):
            wire(g, self.plus(mask, sub(flash, old), old), end.inputs[j+1])
        self.layout(end)


def apply(sc,code,groups=None):
    if groups is None:groups={}
    assert TAG not in sc
    total={}
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat.get('Finish')
        if key not in sections(code):continue
        total[key]=total.get(key,0)+1
        assert not mat.library
        if TAG in mat:
            assert mat[TAG]==identity()
            continue
        block=mat.node_tree
        p,=[n for n in block.nodes if n.type=='BSDF_PRINCIPLED']
        if key not in groups:
            groups[key]=Transfer(code,key).g
            groups[key+' stock']=Substrate(key)
        groups[key+' stock'].clean(block)
        q=block.nodes.new('ShaderNodeGroup')
        q.node_tree=groups[key]
        q.label=TAG
        q.width=274
        q.use_custom_color=True
        q.color=(.258,.198,.107)
        q.location=p.location
        p.location.x+=362.
        for n in block.nodes:
            if n.type=='OUTPUT_MATERIAL':n.location.x+=362.
        for k in TARGET:
            s=p.inputs[k]
            assert s.is_linked and s.links[0].from_node.label=='Paddock • '+key+' / '+code
            wire(block,s.links[0].from_socket,q.inputs[k])
            wire(block,q.outputs[k],s)
        mat[TAG]=identity()
    assert set(total)==set(sections(code)),(code,sc.name,total)
    sc[TAG]=identity()
    assert total==check(sc,code)
    return total


def check(sc,code):
    total={}
    assert sc[TAG]==identity()
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat['Finish']
        if key not in sections(code):
            assert TAG not in mat
            continue
        assert not mat.library and mat[TAG]==identity()
        total[key]=total.get(key,0)+1
        p,=[n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
        q,=[n for n in mat.node_tree.nodes if n.label==TAG]
        release,=[n for n in mat.node_tree.nodes if n.label=='Registered unprinted stock']
        assert len(release.outputs[0].links)>=2 and release.inputs[0].is_linked
        assert q.node_tree['Application']==identity() and q.inputs['Transfer'].default_value==1.
        for k in TARGET:
            assert p.inputs[k].links[0].from_node==q
            assert q.inputs[k].links[0].from_node.label=='Paddock • '+key+' / '+code
    assert set(total)==set(sections(code))
    return total
