"""Keep the test-day transfers legible behind the front wheel and floor stays.

Inputs are the signed impressions already used by the corresponding car.
No change to the geometry or the original albedo and response textures.
"""
from pathlib import Path

from forebody_index import digest

HERE = Path(__file__).resolve().parent
TAG = 'Front clearances / registration'
PANELS = {'MCL40': 'Nose', 'AMR26': 'Floor'}
# Body metres. Each sphere/letter pair shares one axis on both banks.
ORBIT = {
    'sphere': ((1.047, -.171, .497, .106, .077), (1.002, -.158, .507, .098, .071)),
    'letters': ((1.047, .057, .494, .319, .041), (1.002, .053, .504, .296, .038)),
}
# The outer edges of the actual carbon stays bound a 314 mm clear span.
OPENING = (.595, .909)
LINE = (sum(OPENING)*.5, .252, .286, .048)


def spec(code):
    if code == 'MCL40':
        return {k: list(data[1]) for k, data in ORBIT.items()}
    assert code == 'AMR26'
    return dict(cognizant=list(LINE), opening=list(OPENING))


def stock(scene, code):
    key = PANELS[code]
    mats = {ob.active_material for ob in scene.objects if 'Original finish' in ob
            and ob.active_material.get('Finish') == key}
    assert mats and all(not m.library for m in mats), (code, scene.name, len(mats))
    return mats


def prior(node, socket, operation=None):
    link, = node.inputs[socket].links
    p = link.from_node
    assert not operation or (p.type == 'MATH' and p.operation == operation)
    return p


def controls(plate, name):
    # Follow the graph from the named transparent original, never by node
    # number. The UV and the clipping mask must share these same inputs.
    tex, = [n for n in plate.nodes if n.type == 'TEX_IMAGE' and n.label == name]
    assert tex.image and tex.image.name.startswith('ForebodyPrint.png')
    uv = prior(tex, 'Vector')
    assert uv.label == 'Transfer • '+name
    ux, uy = (prior(prior(uv, k, 'MULTIPLY_ADD'), 0, 'MULTIPLY_ADD') for k in (0, 1))
    delta = prior(prior(ux, 0, 'MULTIPLY'), 1, 'ADD')
    centre = prior(delta, 1, 'MULTIPLY_ADD')
    rise = prior(uy, 0, 'MULTIPLY_ADD')
    assert prior(rise, 0) == delta
    shift = prior(rise, 2, 'SUBTRACT')
    return (centre.inputs[2], centre.inputs[1], shift.inputs[1], ux.inputs[1], uy.inputs[1])


def orbit(plate, update=False):
    for k, (before, after) in ORBIT.items():
        def values(cx, lateral, z, w, h):
            return (cx, lateral, z, -1./w, 1./h)
        for socket, old, new in zip(controls(plate, k), values(*before), values(*after), strict=True):
            assert not socket.is_linked
            if update:
                assert abs(socket.default_value-old) < 5.e-6, (k, socket.default_value, old)
                socket.default_value = new
            assert abs(socket.default_value-new) < 5.e-6


def owner(tree):
    node, = [n for n in tree.nodes if n.type == 'GROUP' and n.node_tree
             and n.node_tree.name.startswith('Finish / MCL40 / Nose')]
    return node


def connections(group):
    return [(s.name, link.from_node.name, link.to_node.name)
            for s in (*group.inputs, *group.outputs) for link in s.links]


def script():
    """Re-use the 244 px wordmark in the official 320 px lockup."""
    import bpy
    from forebody_enamel import Coat, wire, TARGET
    class Carrier(Coat):
        def __init__(self):
            self.g = bpy.data.node_groups.new('AMR26 / stay aperture', 'ShaderNodeTree')

    c = Carrier()
    g = c.g
    for direction in ('INPUT', 'OUTPUT'):
        for i, key in enumerate(TARGET):
            g.interface.new_socket(name=key, in_out=direction,
                                   socket_type='NodeSocketFloat' if i else 'NodeSocketColor')
    src = g.nodes.new('NodeGroupInput')
    dst = g.nodes.new('NodeGroupOutput')
    x, y, h = c.xyz(c.node('TexCoord', 'Floor • body metres').outputs['Object'])
    side = c.calc('SIGN', y)
    across = c.calc('ABSOLUTE', y)
    old = c.mul(c.window(x, -.934, -.478), c.window(h, .207, .292, .002), c.ramp(.669, .702, across))
    station, centre, width, height = LINE
    w = width*320./244.
    offset = c.plus(side, -w*38./320., station)
    mark, _ = c.label('cognizant', x, y, h, offset, centre, w, height)
    # The symbol sits outside the usable area on this plate. Avoid a
    # detached icon on the support to the left of the live wordmark.
    printed = c.mul(old, mark, c.window(x, -station-width*.5, -station+width*.5, .00015))
    coat = c.mix(old, src.outputs[0], '0d0d11', label='Unprinted graphite')
    colour = c.mix(printed, coat, 'f9f9f6', label='Between stays / wordmark')
    wire(g, colour, dst.inputs[0])
    for i, (raw, white) in enumerate(zip((.423,.195,.109,.235,.096),(.39,.26,.084,.22,.023)), 1):
        value = src.outputs[i]
        clean = c.plus(old, c.sub(raw, value), value)
        wire(g, c.plus(printed, c.sub(white, clean), clean), dst.inputs[i])
    c.layout(dst)
    return g


def label_floor(tree, cache):
    from forebody_enamel import TARGET, wire
    node = tree.nodes.new('ShaderNodeGroup')
    if TAG not in cache:
        cache[TAG] = script()
    node.node_tree = cache[TAG]
    node.label = TAG
    terminal, = [n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED']
    node.location = terminal.location
    node.width = 258.
    terminal.location.x += 344.
    for out in tree.nodes:
        if out.type == 'OUTPUT_MATERIAL':
            out.location.x += 344.
    for key in TARGET:
        slot = terminal.inputs[key]
        wire(tree, slot.links[0].from_socket if slot.is_linked else slot.default_value, node.inputs[key])
        wire(tree, node.outputs[key], slot)


def floor_panel(scene):
    panel, = [ob for ob in scene.objects if 'Original finish' in ob
              and ob.active_material.get('Finish') == 'Floor']
    return panel


def remount(panel, cache):
    # After joining the lower CAD leaf, Blender evaluates an additional
    # material slot for the retained central leaf. Route just that material,
    # leaving the lower leaf, support brackets and mesh attributes intact.
    import bpy
    stock = panel.data.materials[0]
    assert stock and 'Livery.circuit' in stock.name
    source = cache.setdefault('skins', {})
    if stock not in source:
        dye = stock.copy()
        dye.name = 'AMR26 / central leaf • Cognizant'
        label_floor(dye.node_tree, cache)
        dye[TAG] = digest(Path(__file__))
        source[stock] = dye
    if panel.modifiers.get(TAG) is not None:
        return
    group = bpy.data.node_groups.new('AMR26 / central leaf • material', 'GeometryNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        group.interface.new_socket(name='Geometry', in_out=direction, socket_type='NodeSocketGeometry')
    a, b = group.nodes.new('NodeGroupInput'), group.nodes.new('NodeGroupOutput')
    a.location.x, b.location.x = -310., 310.
    transfer = group.nodes.new('GeometryNodeReplaceMaterial')
    transfer.inputs['Old'].default_value = stock
    transfer.inputs['New'].default_value = source[stock]
    group.links.new(a.outputs[0], transfer.inputs[0])
    group.links.new(transfer.outputs[0], b.inputs[0])
    panel.modifiers.new(TAG, 'NODES').node_group = group


def carried(scene):
    panel = floor_panel(scene)
    mod = panel.modifiers[TAG]
    assert mod.show_render and mod.show_viewport and not mod.node_group.library
    nodes = mod.node_group.nodes
    transfer, = [n for n in nodes if n.bl_idname == 'GeometryNodeReplaceMaterial']
    assert len(nodes) == 3 and transfer.inputs[0].is_linked and transfer.outputs[0].is_linked
    assert transfer.inputs['Old'].default_value == panel.data.materials[0]
    return transfer.inputs['New'].default_value


def probe_leaf(scene):
    import bpy
    from mathutils.bvhtree import BVHTree
    panel = floor_panel(scene)
    last = bpy.context.window.scene
    try:
        bpy.context.window.scene = scene
        bpy.context.view_layer.update()
        skin = carried(scene)
        dense = panel.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        assert dense.uv_layers.get('Paint')
        bvh = BVHTree.FromPolygons([v.co for v in dense.vertices],
                                   [p.vertices for p in dense.polygons])
        for face in (-1, 1):
            for x in (.626, .752, .873):
                p, _, idx, _ = bvh.ray_cast((-x, face*1.1, LINE[1]), (0, -face, 0))
                assert p is not None and p[1]*face > .70
                active = dense.materials[dense.polygons[idx].material_index]
                assert active.original == skin, (scene.name, x, face, active.name, skin.name)
    finally:
        bpy.context.window.scene = last


def fit(scene, code, cache=None):
    if cache is None:
        cache = {}
    stamp = digest(Path(__file__))
    assert TAG not in scene
    if code == 'AMR26':
        remount(floor_panel(scene), cache)
    for mat in stock(scene, code) if code == 'MCL40' else ():
        if TAG in mat:
            assert mat[TAG] == stamp
            continue
        tree = mat.node_tree
        group = owner(tree)
        key = group.node_tree
        if key not in cache:
            # Do not alter a shared group of the alternative unmarked
            # finishes. Only the race configuration gets this transfer.
            plate = key.copy()
            plate.name = 'Finish / MCL40 / Nose • DP World'
            orbit(plate, True)
            cache[key] = plate
        original = connections(group)
        group.node_tree = cache[key]
        assert original and connections(group) == original
        mat[TAG] = stamp
    scene[TAG] = stamp
    return inspect(scene, code)


def inspect(scene, code):
    from forebody_enamel import TARGET
    stamp = digest(Path(__file__))
    assert scene[TAG] == stamp
    mats = stock(scene, code) if code == 'MCL40' else [carried(scene)]
    for mat in mats:
        tree = mat.node_tree
        assert mat[TAG] == stamp
        if code == 'MCL40':
            group = owner(tree)
            assert connections(group)
            orbit(group.node_tree)
        else:
            group, = [n for n in tree.nodes if n.label == TAG]
            p, = [n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED']
            for key in TARGET:
                assert prior(p, key) == group
            word, = [n for n in group.node_tree.nodes if n.type == 'TEX_IMAGE']
            assert word.image and word.label == 'cognizant' and not word.image.is_missing
    return spec(code)
