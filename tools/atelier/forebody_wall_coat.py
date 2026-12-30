"""Small, reversible physical changes to the registered top laminate.

All lengths are measured in chassis metres. Preserve the parent transfers,
including the exposed carbon, the helmet reflections and every glyph.
"""
from pathlib import Path
import hashlib
import numpy as np
import forebody_nose_finish as film
import forebody_brow_paint as enamel
from forebody_enamel import srgb

TAG = 'Trackside sample'
# Roughness, specular, coat, coat spread, metallic.
COATS = {
    'W17': ('bdc2c7', (.194, .25, .370, .093, .794)),
    'R26': ('bbbdc1', (.187, .233, .362, .105, .775)),
    'MAC-26': ('f0f1ee', (.264, .26, .267, .119, .207)),
}
# y-intercept and taper of each side edge of the turquoise vinyl
TAPE = ((.024, -.005, .026, -.002), (.041, .006, .039, .001))
LIP = (-.009, -.006)


def near(a, b):
    return bool(np.allclose(a, b, rtol=0., atol=1.e-6))


def setting(target, slot, old, new, active, scale):
    before = np.asarray(old)
    v = before+(np.asarray(new)-before)*scale
    val = v.tolist()
    if active:
        assert not target.inputs[slot].is_linked
        raw = target.inputs[slot].default_value
        assert near(raw, old), (target.label, slot, repr(raw), old)
        target.inputs[slot].default_value = val
    assert near(target.inputs[slot].default_value, val), (target.name, slot, val)


def resin(node, old, new, active, scale):
    mask = node.inputs[0].links[0].from_socket
    # Each physical channel is mixed with its own upstream value.
    # Match the source constant, never the node's localized default name.
    ports = [p.to_node.inputs[1].links[0].from_node for p in mask.links
             if p.to_node.type == 'MATH' and p.to_node.operation == 'MULTIPLY_ADD']
    assert len(ports) == len(new) == 5
    found = [(q, float(q.inputs[0].default_value)) for q in ports
             if q.operation == 'SUBTRACT' and not q.inputs[0].is_linked]
    for a, b in zip(old, new):
        key = a if active else a+(b-a)*scale
        match, = [q for q, v in found if near(v, key)]
        setting(match, 0, a, b, active, scale)


def tune(group, code, active, scale):
    name = code+' / substrate'
    tint, coat = COATS[code]
    source, base = film.REGISTER[code][-2:]
    dye, = [p for p in group.nodes if p.label == name]
    setting(dye, 2, srgb(source), srgb(tint), active, scale)
    primary, = [p for p in group.nodes if p.label == 'Upper laminate']
    resin(primary, base, coat, active, scale)
    if code == 'W17':
        for a, b, c, d in TAPE:
            key = a if active else a+(c-a)*scale
            q, = [p for p in group.nodes if p.type == 'MATH' and p.operation == 'MULTIPLY_ADD'
                  and p.inputs[0].is_linked and p.inputs[0].links[0].from_node.type == 'MAP_RANGE'
                  and not p.inputs[1].is_linked and not p.inputs[2].is_linked
                  and near(p.inputs[2].default_value, key)]
            setting(q, 2, a, c, active, scale)
            setting(q, 1, b, d, active, scale)


class Ring(enamel.Coat):
    """Cover just the old crescent outside the pressed rim.

    Backing silver is sampled from the adjacent clean field. Do not
    blind the metal BSDF or paint a fake specular highlight on the rim.
    """
    def __init__(self):
        import bpy
        g = self.g = bpy.data.node_groups.new('W17 / Centred foil seat', 'ShaderNodeTree')
        for direction in ('INPUT', 'OUTPUT'):
            for j, key in enumerate(film.TARGET):
                port = g.interface.new_socket(name=key, in_out=direction,
                                              socket_type='NodeSocketFloat' if j else 'NodeSocketColor')
                if j:
                    port.min_value = 0.
                    port.max_value = 1.
        inputs = g.nodes.new('NodeGroupInput')
        exit_port = g.nodes.new('NodeGroupOutput')
        x, y, z = self.xyz(self.node('TexCoord', 'Local metres').outputs['Object'])
        u = self.mul(self.add(x, 2.727), 1./.0923)
        v = self.mul(y, 1./.0653)
        radius = self.calc('SQRT', self.add(self.mul(u, u), self.mul(v, v)))
        seat = self.mul(self.ramp(.981, .995, radius), self.ramp(1.146, 1.103, radius),
                        self.ramp(.211, .227, z))
        lip = self.mul(self.ramp(.985, .994, radius), self.ramp(1.010, 1.002, radius))
        backing = self.mix(self.ramp(-1., 1., u), 'abb0b6', 'a4abb2', label='Shoulder silver')
        edge = self.mix(lip, backing, '323741', label='Perimeter keyline')
        enamel.wire(g, self.mix(seat, inputs.outputs[0], edge), exit_port.inputs[0])
        for j, (base, dark) in enumerate(zip((.207, .235, .355, .101, .746),
                                             (.325, .212, .103, .167, .070)), 1):
            source = inputs.outputs[j]
            layer = self.plus(lip, dark-base, base)
            enamel.wire(g, self.plus(seat, self.sub(layer, source), source), exit_port.inputs[j])
        self.layout(exit_port)


def seat(mat, active):
    b = mat.node_tree
    transfer, = [n for n in b.nodes if n.label == film.TAG]
    name = 'Printed seat / W17'
    if active:
        assert not any(n.label == name for n in b.nodes)
        plate = b.nodes.new('ShaderNodeGroup')
        plate.node_tree = Ring().g
        plate.label = name
        plate.location = (transfer.location.x, transfer.location.y - 638.)
        plate.width = 268.
        for key in film.TARGET:
            sink = transfer.inputs[key]
            enamel.wire(b, sink.links[0].from_socket, plate.inputs[key])
            enamel.wire(b, plate.outputs[key], sink)
    plate, = [n for n in b.nodes if n.label == name]
    for key in film.TARGET:
        assert transfer.inputs[key].links[0].from_node == plate
        assert plate.inputs[key].is_linked
    assert not plate.node_tree.library


def press(mat, update, scale):
    """Register the inherited die to the measured ring, not to the nose tip.

    The 2144 x 608 transfer is one mm per texel. Its mark is centred
    at (133,304), i.e. x = -2.727 m. Keep the three spoke ridges below
    the outer edge and leave colour/material nodes on the same die.
    """
    p, = [n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED']
    relief = p.inputs['Normal'].links[0].from_node
    assert relief.type == 'BUMP' and relief.label == 'Embossed foil • shoulder and three ridges'
    assert p.inputs['Coat Normal'].links[0].from_node == relief
    saw = set()

    def walk(n):
        if n in saw:
            return
        saw.add(n)
        for port in n.inputs:
            for link in port.links:
                walk(link.from_node)

    walk(relief.inputs['Height'].links[0].from_node)
    applying = update and TAG not in relief
    assert near(relief.inputs['Distance'].default_value, .00078)
    for op, slot, a, b, count in (
            ('ADD', 1, 2.733, 2.727, 1),
            ('MULTIPLY', 1, 1./.0925, 1./.0923, 1),
            ('MULTIPLY', 1, 1./.0655, 1./.0653, 1),
            ('SUBTRACT', 0, .047, .044, 1),
            ('MULTIPLY', 0, .168, .1575, 3),
            ('SUBTRACT', 0, .923, .992, 3)):
        key = a if applying else a+(b-a)*scale
        nodes = [q for q in saw if q.type == 'MATH' and q.operation == op
                 and not q.inputs[slot].is_linked and near(q.inputs[slot].default_value, key)]
        assert len(nodes) == count, (mat.name, op, key, len(nodes))
        for q in nodes:
            setting(q, slot, a, b, applying, scale)
    seat(mat, applying)
    if applying:
        relief[TAG] = scale
    assert relief[TAG] == scale
    return [133, 304, 92.3, 65.3]


def apply(scene, code, update=False, scale=1., root=None):
    import bpy
    from forebody_wall_labels import apply as finish
    target = root or Path(bpy.data.filepath).parent
    wing = finish(scene, code, target, update)
    if code not in COATS:
        return dict(wing=wing)
    stamp = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()+'-'+str(scale)
    groups, materials = set(), set()
    for ob in scene.objects:
        if 'Original finish' not in ob or ob.active_material.get('Finish') != 'Nose':
            continue
        n, = [q for q in ob.active_material.node_tree.nodes if q.label == film.TAG]
        groups.add(n.node_tree)
        materials.add(ob.active_material)
    assert len(groups) == 1
    g, = groups
    assert not g.library
    change = update and TAG not in g
    tune(g, code, change, scale)
    if change:
        g[TAG] = stamp
    assert g[TAG] == stamp
    data = dict(settings=stamp, deck=COATS[code][0], wing=wing)
    if code == 'W17':
        mat, = materials
        data['press'] = press(mat, update, scale)
    if code == 'MAC-26':
        parent = enamel.group(enamel.rail.arch(scene)).node_tree
        page, = [p.node_tree for p in parent.nodes if p.label == enamel.TAG]
        assert not page.library
        change = update and TAG not in page
        lo = -.017 if change else -.017+(LIP[0]+.017)*scale
        hi = -.013 if change else -.013+(LIP[1]+.013)*scale
        q, = [p for p in page.nodes if p.type == 'MAP_RANGE'
              and near(p.inputs[1].default_value, lo) and near(p.inputs[2].default_value, hi)]
        setting(q, 1, -.017, LIP[0], change, scale)
        setting(q, 2, -.013, LIP[1], change, scale)
        if change:
            page[TAG] = stamp
        assert page[TAG] == stamp
        data['lowerReturn'] = stamp
    return data
