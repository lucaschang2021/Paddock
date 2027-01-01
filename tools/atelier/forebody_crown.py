"""Single impression on each bank of a rolled engine cover, in body metres.

Blend lateral depth with height before stamping. This keeps the derivative
non-zero over the shoulder where a pure elevation projection is singular.
Clean and restamp both original circuit plates before the varnish network.
"""
from pathlib import Path

from forebody_index import digest, read

HERE = Path(__file__).resolve().parent
MASTER = HERE/'CircuitPrint.png'
INK = '20b9ba3cdcded10f1311f1c52ae3c56548766ae45838cac828b5ea1fdff5c468'
TAG = 'Paddock • Cover transfers'
# key, station aft, roll coordinate, width, depth, rise towards nose
DIES = {
    'MCL40': [
        ['geminiword', 0.833, 0.532, 0.403, 0.098, -0.027],
        ['gemini', 1.105, 0.53, 0.112, 0.125, -0.027],
        ['allwyn', 0.344, 0.733, 0.286, 0.069, -0.006],
    ],
    'FW48': [
        ['atlword', 0.891, 0.474, 0.711, 0.093, -0.03],
        ['atlassian', 0.891, 0.609, 0.165, 0.135, -0.03],
    ],
    'A526': [
        ['eni', 0.72, 0.566, 0.462, 0.157, -0.115],
    ],
}
CIRCUIT = ('circuit.png', 'circuit-rm.png')


def authors():
    return {name: digest(HERE/name) for name in (
        'forebody_crown.py', 'forebody_installation.py', 'forebody_enamel.py', 'impressions.json')}


def spec(code):
    return dict(banks=2, panels={'MCL40': 6, 'FW48': 4, 'A526': 2}[code],
                master=INK, dies=DIES[code])


def validate(deck):
    code = deck['code']
    layer = deck['crown']
    assert layer['authors'] == authors() and digest(MASTER) == INK
    assert layer['groups'] == {str(i): spec(code) for i in range(1, 5)}


def packed(rgb):
    """Linear data in the non-colour film plate, not sRGB pigment."""
    return tuple(a/255. for a in bytes.fromhex(rgb)) + (1.,)


def star(c, x, y, s, die):
    """Use the same angular colour stops as emblems.badge, on both faces."""
    _, centre, height, width, depth, rake = die
    run = c.sub(x, centre)
    u = c.mul(c.calc('SIGN', y), run, -1./width)
    v = c.mul(c.plus(rake, run, c.sub(s, height)), -1./depth)
    phase = c.calc('ARCTAN2', v, u)
    colour = '00a864'
    stops = [(-3.142, '00a864'), (-2.43, 'ffc11a'), (-1.59, 'ea4134'),
             (-.24, '4584f6'), (1.78, '4383f4'), (3.142, '00a864')]
    for (lo, _), (hi, tint) in zip(stops, stops[1:]):
        colour = c.mix(c.ramp(lo, hi, phase), colour, tint)
    return colour


def graph(code):
    import bpy
    from forebody_enamel import Coat, wire
    c = Coat.__new__(Coat)
    g = c.g = bpy.data.node_groups.new(TAG+' / '+code, 'ShaderNodeTree')
    g['Application'] = digest(Path(__file__))
    for direction in ('INPUT', 'OUTPUT'):
        for name in ('Pigment', 'Response'):
            g.interface.new_socket(name=name, in_out=direction, socket_type='NodeSocketColor')
    src, dst = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput')
    base, response = src.outputs[:2]
    x, y, h = c.xyz(c.node('TexCoord', 'Body metres').outputs['Object'])
    z = c.calc('ABSOLUTE', y)
    r, green, b = c.xyz(base)
    mul, step, sub, plus = c.mul, c.ramp, c.sub, c.plus

    def box(x0, x1, h0, h1):
        return mul(c.window(x, x0, x1, .003), c.window(h, h0, h1, .003))

    def union(a, b):
        return c.calc('MAXIMUM', a, b)

    # The carrier is already on the model. Gate the neutral ink separately
    # to protect the race digits, the copper intake and the blade outline.
    if code == 'MCL40':
        light = step(.009, .015, c.calc('MINIMUM', green, b))
        high = mul(box(.156, .485, .911, .996), light)
        word = mul(box(.587, 1.057, .695, .828), light)
        edge = plus(.33835, sub(x, 1.186), .697)
        badge = mul(box(1.078, 1.227, .681, .827), step(-.001, .002, sub(h, edge)))
        release = union(high, union(word, badge))
        blank = c.mix(high, '131316', '111317', label='Graphite / intake')
        film = '425c11'
    elif code == 'A526':
        release = mul(box(.540, 1.055, .718, .895), step(.006, .011, r), step(.252, .322, b))
        blank, film = '0c429a', 'b54ba1'
    else:
        assert code == 'FW48'
        field = union(box(.526, 1.345, .643, .742), box(.815, 1.026, .739, .900))
        # On the fitted cowling the stock tops of A, T and L rise to
        # 761 mm at the sidepod shoulder, above the flat chart's 737 mm.
        field = union(field, box(.515, .840, .719, .779))
        release = mul(field, step(.0095, .016, r))
        # Restore the original two-tone diagonal exactly across the mark.
        def join(a, b, m1, m2):
            run = sub(x, a)
            return c.calc('MINIMUM', plus(m1, run, b), plus(m2, run, b))
        top = join(.907, .869, -.31759, -.09574)
        foot = join(.848, .802, -.36383, -.05837)
        sky = mul(step(-.001, .001, sub(top, h)), step(-.001, .001, sub(h, foot)))
        sill = sub(plus(.07623, sub(x, .783), .616), h)
        blue = c.mix(step(-.001, .001, sill), '1645d9', '096fca')
        blank, film = c.mix(sky, blue, '106ede', label='Continuous diagonal'), 'de3eae'
    pigment = c.mix(release, base, blank, label='Clean stock')
    carrier = c.mix(release, response, packed(film), label='Unprinted film')

    roll = plus(.85, h, mul(-.527, z))
    flank = step(.024, .037, z)
    opposite = step(.002, -.002, y)
    for die in DIES[code]:
        key, axis, height, width, depth, rake = die
        # The four-point star precedes Gemini in both photographs. Move
        # the complete lock-up across the bank, never mirror the artwork.
        station, ordinate = x, roll
        if key == 'geminiword':
            station = plus(-.092, opposite, x)
        elif key == 'gemini':
            station = plus(.450, opposite, x)
            ordinate = plus(-.018, opposite, roll)
        a, _ = c.label(key, station, y, ordinate, -axis, height, width, depth, rake=-rake)
        mask = mul(a, flank)
        tint = star(c, station, y, ordinate, die) if key == 'gemini' else 'f9f9f6'
        pigment = c.mix(mask, pigment, tint, label='Pigment / '+key)
        carrier = c.mix(mask, carrier, packed('2c5d05'), label='Response / '+key)
    wire(g, pigment, dst.inputs[0])
    wire(g, carrier, dst.inputs[1])
    c.layout(dst)
    return g


def cover(scene, code):
    mat, = {ob.active_material for ob in scene.objects if 'Original finish' in ob
            and ob.active_material.get('Finish') == 'Cover'}
    assert not mat.library
    assert sum(n.label == 'Paddock • Cover / '+code for n in mat.node_tree.nodes) == 1
    return mat


def sources(tree):
    for name in CIRCUIT:
        n, = [n for n in tree.nodes if n.type == 'TEX_IMAGE' and n.image and n.image.name.startswith(name)]
        assert tuple(n.image.size) == (8192, 8192)
        assert n.image.colorspace_settings.is_data == (name == CIRCUIT[1]), n.image.colorspace_settings.name
        yield n


def cowling(scene, code):
    # The shark fin and intake are on the cover. The main curved flank
    # belongs to a removable insert with a separate, sometimes linked slot.
    part = {'MCL40': 868, 'FW48': 864, 'A526': 948}[code]
    name = f'{part:04d} Engine cowling'
    rows = [ob for ob in scene.objects if ob.type == 'MESH' and not ob.hide_render
            and (str(ob.get('Recessed kit', '')) == str(part) or
                 (ob.get('Fitted part') == name and len(ob.data.uv_layers)))]
    assert len(rows) == 1, (scene.name, name, [o.name for o in rows])
    obj, = rows
    seat = 0 if obj.get('Fitted part') else 2
    assert not obj.parent and len(obj.data.uv_layers)
    assert max(abs(obj.matrix_world[i][j]-int(i == j)) for i in range(4) for j in range(4)) < .00001
    return obj, seat


def adjacent(scene, code):
    # The shoulder lips cross the old print rectangle on these two cars.
    # MCL40 also has a pair of independent, pocketed cockpit rails.
    if code == 'A526':
        return []
    shoulders = [(ob, ob.active_material_index) for ob in scene.objects if 'Original finish' in ob
                 and ob.active_material.get('Finish') == 'Shoulder']
    assert len(shoulders) == 2
    if code == 'MCL40':
        for number in ('0785', '0853'):
            rail, = [ob for ob in scene.objects if ob.type == 'MESH' and not ob.hide_render
                     and ob.name.startswith(number+' Cockpit shoulder rail') and ob.data.uv_layers]
            shoulders.append((rail, len(rail.material_slots)-1))
    assert all(not ob.library for ob, _ in shoulders)
    return shoulders


def bind(mat, code, cache):
    from forebody_enamel import wire
    assert not mat.library
    if TAG not in mat:
        tree = mat.node_tree
        if code not in cache:
            cache[code] = graph(code)
        plates = tuple(sources(tree))
        node = tree.nodes.new('ShaderNodeGroup')
        node.node_tree, node.label, node.width = cache[code], TAG, 244.
        node.location = max(p.location.x for p in plates)+276., max(p.location.y for p in plates)+44.
        for n in tree.nodes:
            if n != node and n.location.x >= node.location.x-30.:
                n.location.x += 304.
        for i, p in enumerate(plates):
            targets = [link.to_socket for link in p.outputs[0].links]
            assert targets
            wire(tree, p.outputs[0], node.inputs[i])
            for target in targets:
                wire(tree, node.outputs[i], target)
        mat[TAG] = cache[code]['Application']


def apply(scene, code, cache=None, exchange=None):
    import bpy
    assert code in DIES and TAG not in scene and digest(MASTER) == INK
    if cache is None:
        cache = {}
    mat = cover(scene, code)
    bind(mat, code, cache)
    # Retain UVs and modifiers. Override just the painted slot on each
    # object. The five scene edition also has a linked removable insert.
    for obj, seat in [cowling(scene, code), *adjacent(scene, code)]:
        original = obj.material_slots[seat].material
        if original not in cache:
            film = original.copy()
            title = 'Sidepod' if obj.name.startswith('Sidepod') else obj.name.split(' •')[0]
            film.name = code+' / Registered '+title
            bind(film, code, cache)
            cache[original] = film
        clone = obj.copy() if obj.library else obj
        slot = clone.material_slots[seat]
        slot.link = 'OBJECT'
        slot.material = cache[original]
        assert clone.data == obj.data and slot.material != original
        if obj.library:
            assert exchange is not None
            exchange(scene.collection, {obj: clone}, 'Cover print')
    scene[TAG] = mat[TAG]
    bpy.context.view_layer.update()
    return inspect(scene, code)


def inspect(scene, code):
    import bpy
    materials = [cover(scene, code)]
    for ob, seat in [cowling(scene, code), *adjacent(scene, code)]:
        assert not ob.library and ob.material_slots[seat].link == 'OBJECT'
        materials.append(ob.material_slots[seat].material)
    assert len(materials) == spec(code)['panels']
    groups = set()
    for mat in materials:
        tree = mat.node_tree
        node, = [n for n in tree.nodes if n.label == TAG]
        assert scene[TAG] == mat[TAG] == node.node_tree['Application'] == digest(Path(__file__))
        for i, p in enumerate(sources(tree)):
            link, = p.outputs[0].links
            assert link.to_socket == node.inputs[i] and node.outputs[i].is_linked
        groups.add(node.node_tree)
    group, = groups
    plates = [n for n in group.nodes if n.type == 'TEX_IMAGE']
    assert sorted(t.label for t in plates) == sorted(die[0] for die in DIES[code])
    reference = read(HERE/'impressions.json')
    for t in plates:
        assert t['Reference'] == reference[t.label]['sha256']
        assert not t.image.is_missing and Path(bpy.path.abspath(t.image.filepath)).resolve() == MASTER
    return spec(code)
