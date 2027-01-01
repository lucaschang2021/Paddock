"""Keep side-elevation ink off the inboard return and the separate top skin.

Dimensions in body metres. The bitmap plate is a side elevation. A ray from
the side can cross the outboard lip, its inner valley, and the cowl. Only
the first of those surfaces carries the sponsor. The roll curves below are
fitted to cross-sections of the production 16-byte vertex stream and the
two high-resolution Sidepod meshes. Use the same windows for RGB and the
uncoloured response plate. No UV layers, models, or atlas pixels are edited.
"""
from pathlib import Path

from forebody_index import digest
from forebody_crown import packed, sources

HERE = Path(__file__).resolve().parent
TAG = 'Side print / return'
TEAMS = {'SF-26': 1, 'MCL40': 2, 'AMR26': 4, 'A526': 5, 'FW48': 6,
         'VCARB-03': 7, 'VF-26': 8, 'R26': 9, 'MAC-26': 10}


def authors():
    return {f: digest(HERE/f) for f in ('forebody_deck.py', 'forebody_installation.py',
            'forebody_enamel.py', 'forebody_crown.py')}


def spec(code):
    assert code in TEAMS
    return dict(banks=2, response=True, team=TEAMS[code], topCoat=code in FILM,
                registration=list(BADGES.get(code, ())))


def validate(deck):
    layer = deck['returnFilm']
    assert layer['authors'] == authors()
    assert layer['groups'] == {str(i): spec(deck['code']) for i in range(1, 5)}


FILM = {'MAC-26', 'VCARB-03', 'VF-26'}


def finish(c, code, x, y, h, base, response, foil=None, shell=False):
    """Shared stock, lettering windows and lateral roll for the two renderers."""
    z = c.calc('ABSOLUTE', y)
    r, g, b = c.xyz(base)
    sub, add, mul, mad, step = c.sub, c.add, c.mul, c.plus, c.ramp
    band = c.window
    colour, binder = base, response

    def panel(a, b, lo, hi, rake=0.):
        v = mad(rake, x, h) if rake else h
        return mul(band(x, a, b, .003), band(v, lo, hi, .002))

    def return_at(a, b, d):
        # Inboard side of the shoulder tangent. A soft stop accounts for
        # different sampling densities in the print and the mobile pack.
        return step(.009, -.009, sub(z, mad(mad(d, x, b), x, a)))

    def lay(mask, stock, rm, label, clear='ffffff'):
        nonlocal colour, binder, foil
        colour = c.mix(mask, colour, stock, label=label)
        if binder is not None:
            binder = c.mix(mask, binder, packed(rm) if isinstance(rm, str) else rm,
                           label='Response / '+label)
        if foil is not None:
            foil = c.mix(mask, foil, packed(clear), label='Top coat / '+label)

    if code == 'SF-26':
        # ZYN and IBM belong to the cockpit rail, above the tricolore.
        lip = c.calc('MAXIMUM', step(.217, .206, z), band(z, .400, .707, .005))
        lay(mul(panel(-.095, .446, .615, .719), lip, step(.83, .66, r)),
            'f5f5f2', '2c5d05', 'White rail')
    elif code == 'MCL40':
        back = return_at(.594, -.085, -.168)
        # Do not erase the black leading edge or the thin graphite keyline.
        lip = c.calc('MAXIMUM', step(.217, .206, z), band(z, .399, .697, .005))
        lay(mul(panel(-.025, .181, .603, .704), lip, step(.88, .69, r)),
            'ff6600', '4f614a', 'Cisco / intake')
        lay(mul(panel(.281, .578, .277, .419), back, step(.009, .051, r)),
            '131316', '425c11', 'Mastercard / channel')
        lay(mul(panel(-.082, .226, .380, .495), back, step(.056, .168, b)),
            '131316', '425c11', 'OKX / channel')
        lay(mul(panel(1.095, 1.353, .516, .638), step(.82, .65, r)),
            'ff6600', '4f614a', 'Dell / return')
    elif code == 'AMR26' and shell:
        lay(panel(.969, 1.416, .766, .821), '005950', 'cf45be', 'Spine / green')
    elif code == 'AMR26':
        # One pale island of the aramco transfer falls between the channel
        # and the cooling panel. Retain the yellow fade and the red disc.
        lay(mul(panel(-.125, .104, .533, .628), band(z, .391, .540, .006),
                step(.012, .044, r)), '005950', 'cf45be', 'Aramco / green return')
        lay(mul(panel(-.072, .005, .560, .611), band(z, .402, .464, .004)),
            '005950', 'cf45be', 'Aramco / spot keyline')
    elif code == 'A526':
        # Return the navy piping behind BWT. Retain the narrow keyline
        # across its crest, then carry the metallic blue into the valley.
        top = c.calc('MAXIMUM', mad(-.02935, sub(x, .505), .469),
                     mad(-.16849, sub(x, .505), .469))
        low = mad(-.12167, sub(x, .698), .449)
        navy = mul(step(-.001, .001, sub(h, c.calc('MINIMUM', top, low))),
                   step(.001, -.001, sub(h, c.calc('MAXIMUM', top, low))))
        stock = c.mix(navy, '1056bd', '101630', label='Alpine / piping')
        lay(panel(.049, .824, .208, .477), stock, 'b54ba1', 'BWT / return')
    elif code == 'FW48':
        # The circular Gulf mark belongs on the cover. Extrapolate the white
        # wedge behind it across the two unequal diagonals of its sidepod.
        edge = c.calc('MINIMUM', mad(-.43307, sub(x, 1.14), .394),
                      mad(-.950, sub(x, 1.14), .394))
        dark = step(-.001, .001, sub(h, edge))
        stock = c.mix(dark, 'f5f5f2', '0b1016', label='Williams / wedge')
        film = c.mix(dark, packed('2c5d05'), packed('e83c0d')) if binder is not None else None
        u, v = sub(x, 1.168), sub(h, .446)
        disc = step(.0096, .0086, mad(u, u, mul(v, v)))
        lay(disc, stock, film, 'Gulf / return')
    elif code == 'VCARB-03':
        if not shell:
            lay(mul(panel(-.128, .289, .598, .708), band(z, .397, .700, .006)),
                'f5f5f2', 'bd429c', 'Cash App / intake')
        lay(mul(panel(.874, 1.175, .411, .569, .06993), step(.0075, .017, g)),
            '08142d', 'e83c0d', 'Ford / return', '000000')
    elif code == 'VF-26':
        # Use the original HAAS rake. Only pick up dark pigment inside
        # the die. The red and the lower exposed carbon survive untouched.
        back = return_at(.606, -.018, -.153)
        box = panel(-.312, .907, .321, .594, .19982)
        lay(mul(box, back, step(.514, .338, r)), 'f2f2f1', 'bd429c', 'HAAS / channel')
    elif code == 'R26':
        # Leave the red taper, the stamped flutes and the Dzus outline.
        back = return_at(.550, .187, -.352)
        lay(mul(panel(-.225, .431, .384, .559), back, step(.34, .227, r)),
            'b2b3b6', 'a251f3', 'Revolut / titanium')
    else:
        assert code == 'MAC-26'
        # TWG sits below the silver tongue on the outer wall. The opposite
        # side reverses the graphite and ivory pigments independently.
        back = return_at(.605, -.118, -.126)
        swap = step(-.001, .001, y)
        stock = c.mix(swap, '46474a', 'a1a4af', label='Opposite titanium')
        lay(mul(panel(-.169, .673, .358, .588, .3839), back, step(.207, .232, h)),
            stock, '7b55af', 'TWG / return')
    return colour, binder, foil


# name, centre aft, height above ground, width, height, vertical rake.
# Leave the whole impression on one side of the slot (even at full roll).
BADGES = {
    'A526': ('bwt', .440, .325, .729, .208, 0.),
    'FW48': ('gulf', 1.180, .478, .176, .162, 0.),
    'VCARB-03': ('fordfull', 1.044, .466, .268, .133, -.06993),
    'AMR26': ('aston', 1.217, .802, .401, .037, 0.),
}
SHELLS = {'AMR26': 890, 'FW48': 864, 'VCARB-03': 878}


def accept(c, code, x, y):
    z = c.calc('ABSOLUTE', y)
    if code == 'FW48':
        return c.ramp(.285, .262, z)
    if code == 'VCARB-03':
        return c.ramp(.327, .310, z)
    if code == 'AMR26':
        return c.ramp(.039, .024, z)
    assert code == 'A526'
    # The signed edge of the outer face bends inboard towards the tail.
    # Keep BWT continuous here, without bridging the channel onto the deck.
    limit = c.plus(c.plus(-.312, x, .158), x, .565)
    return c.ramp(-.007, .007, c.sub(z, limit))


def register(c, code, axes, values):
    # Transparent masters are sampled in the new tangent plane. At the
    # join, a panel can be drawn twice only when both pixels coincide.
    from forebody_crown import MASTER, INK
    assert digest(MASTER) == INK
    x, y, h = axes
    colour, binder, foil = values
    key, station, height, width, depth, rake = BADGES[code]

    def artwork(dx=0., dy=0.):
        return c.label(key, x, y, h, -station+dx, height+dy, width, depth, rake=rake)

    mask, dye = artwork()
    support = accept(c, code, x, y)
    if code == 'A526':
        # Eight sub-stamps preserve the four-millimetre dark keyline on
        # outside corners and in the counters of the B independently.
        edge = mask
        for i, j in ((1, 0), (0, 1), (-1, 0), (0, -1), (.707, .707),
                     (.707, -.707), (-.707, .707), (-.707, -.707)):
            edge = c.calc('MAXIMUM', edge, artwork(.005*i, .005*j)[0])
        colour = c.mix(c.mul(support, edge), colour, '121734', label='BWT / keyline')
        dye, response = 'ef7db2', 'ba4936'
    elif code == 'FW48':
        response = '5a5015'
    elif code == 'VCARB-03':
        # The Bahrain oval has a white script on blue, with positive
        # RACING below it. The signed artwork stores the knockout version.
        u = c.sub(x, station)
        v = c.plus(-rake, u, c.sub(h, height))
        a = c.mul(1./(.464*width), u)
        b = c.mul(1./.349, c.plus(1./depth, v, -.153))
        rr = c.plus(a, a, c.mul(b, b))
        oval = c.ramp(1.028, .981, rr)
        fill = c.mul(oval, support)
        colour = c.mix(fill, colour, '162e68', label='Ford / enamel')
        binder = c.mix(fill, binder, packed('bd429c'), label='Ford / lacquer')
        if foil is not None:
            foil = c.mix(fill, foil, packed('ffffff'), label='Ford / clear')
        stroke = c.mul(c.ramp(.81, .76, rr), c.sub(1., mask))
        rim = c.mul(oval, c.ramp(.892, .941, rr))
        mask = c.add(c.add(stroke, rim), c.mul(c.ramp(-.255*depth, -.286*depth, v), mask))
        dye, response = 'f9f9f6', 'bd429c'
    else:
        dye, response = 'f9f9f6', '2c5d05'
    opacity = c.mul(mask, support)
    colour = c.mix(opacity, colour, dye, label=key+' / pigment')
    binder = c.mix(opacity, binder, packed(response), label=key+' / response')
    if foil is not None:
        foil = c.mix(opacity, foil, packed('ffffff'), label=key+' / top coat')
    return colour, binder, foil


def bay(scene, code):
    number = SHELLS[code]
    target = f'{number:04d} Engine cowling'
    rows = [o for o in scene.objects if o.type == 'MESH' and not o.hide_render and
            (str(o.get('Recessed kit', '')) == str(number) or
             (o.get('Fitted part') == target and len(o.data.uv_layers)))]
    obj, = rows
    index = 0 if obj.get('Fitted part') else 2
    assert not obj.parent and obj.material_slots[index].material
    assert max(abs(obj.matrix_world[i][j]-int(i == j)) for i in range(4) for j in range(4)) < 1.e-5
    return obj, index

def graph(code, shell):
    import bpy
    from forebody_enamel import Coat, wire
    c = Coat.__new__(Coat)
    t = c.g = bpy.data.node_groups.new(TAG+' / '+code, 'ShaderNodeTree')
    t['Application'] = digest(Path(__file__))
    names = ['Pigment', 'Response']
    if code in FILM:
        names.append('Top coat')
    for direction in ('INPUT', 'OUTPUT'):
        for name in names:
            t.interface.new_socket(name=name, in_out=direction, socket_type='NodeSocketColor')
    src, dst = t.nodes.new('NodeGroupInput'), t.nodes.new('NodeGroupOutput')
    axes = c.xyz(c.node('TexCoord', 'Body metres').outputs['Object'])
    outputs = finish(c, code, *axes, *src.outputs[:len(names)], shell=shell)
    if code in BADGES and (code != 'AMR26' or shell):
        outputs = register(c, code, axes, outputs)
    for i in range(len(names)):
        wire(t, outputs[i], dst.inputs[i])
    c.layout(dst)
    return t


def panels(scene, code):
    rows = [o for o in scene.objects if 'Original finish' in o and
            o.active_material.get('Finish') == 'Shoulder']
    assert len(rows) == 2 and all(not o.library for o in rows)
    for obj in rows:
        mat = obj.active_material
        assert not mat.library and obj.name.startswith('Sidepod')
        yield mat, False
    if code in SHELLS:
        from forebody_crown import cover
        yield cover(scene, code), True
        obj, index = bay(scene, code)
        mat = obj.material_slots[index].material
        assert not obj.library and not mat.library
        yield mat, True


def paths(tree, code):
    # Preserve earlier registrations in the graph. Their two channels
    # are inputs to this layer and remain independently inspectable.
    from forebody_crown import TAG as prior
    crowns = [n for n in tree.nodes if n.label == prior]
    if crowns:
        node, = crowns
        values = list(node.outputs[:2])
    else:
        values = [n.outputs[0] for n in sources(tree)]
    if code in FILM:
        film, = [n for n in tree.nodes if n.type == 'TEX_IMAGE' and n.image and
                 n.image.name.startswith('circuit-film.png')]
        assert film.image.colorspace_settings.is_data
        values.append(film.outputs[0])
    return values


def localize(scene, code, cache, exchange):
    # The catalogue already separates the painted draw. In the linked
    # edition the cowling shares mesh data and only slot 2 needs an override.
    if code != 'VCARB-03':
        return
    obj, index = bay(scene, code)
    prior = obj.material_slots[index].material
    if not obj.library and not prior.library:
        return
    if prior not in cache:
        clone = prior.copy()
        clone.name = code+' / Ford mounting'
        cache[prior] = clone
    target = obj.copy() if obj.library else obj
    slot = target.material_slots[index]
    slot.link = 'OBJECT'
    slot.material = cache[prior]
    assert target.data == obj.data and target.matrix_basis == obj.matrix_basis
    if obj.library:
        assert exchange is not None
        exchange(scene.collection, {obj: target}, 'Flank print')


def apply(scene, code, cache=None, exchange=None):
    import bpy
    from forebody_enamel import wire
    assert code in TEAMS and TAG not in scene
    if cache is None:
        cache = {}
    localize(scene, code, cache, exchange)
    for mat, shell in panels(scene, code):
        if TAG in mat:
            continue
        key = (code, shell)
        if key not in cache:
            cache[key] = graph(code, shell)
        tree = mat.node_tree
        sockets = paths(tree, code)
        node = tree.nodes.new('ShaderNodeGroup')
        node.node_tree, node.label, node.width = cache[key], TAG, 238.
        node.location = (max(s.node.location.x for s in sockets)+300.,
                         max(s.node.location.y for s in sockets)-68.)
        for n in tree.nodes:
            if n != node and n.location.x >= node.location.x-25.:
                n.location.x += 304.
        for i, socket in enumerate(sockets):
            targets = [link.to_socket for link in socket.links]
            assert targets
            wire(tree, socket, node.inputs[i])
            for target in targets:
                wire(tree, node.outputs[i], target)
        mat[TAG] = node.node_tree['Application']
    scene[TAG] = digest(Path(__file__))
    bpy.context.view_layer.update()
    return inspect(scene, code)


def inspect(scene, code):
    import bpy
    groups = set()
    for mat, shell in panels(scene, code):
        tree = mat.node_tree
        node, = [n for n in tree.nodes if n.label == TAG]
        assert node.node_tree['Application'] == scene[TAG] == mat[TAG] == digest(Path(__file__))
        for i, socket in enumerate(paths(tree, code)):
            link, = socket.links
            assert link.to_socket == node.inputs[i] and node.outputs[i].is_linked
        groups.add(node.node_tree)
    assert len(groups) == 1 + int(code in SHELLS)
    from forebody_index import read
    from forebody_crown import MASTER, INK
    plates = [n for group in groups for n in group.nodes if n.type == 'TEX_IMAGE']
    if code in BADGES:
        assert digest(MASTER) == INK
        name = BADGES[code][0]
        expected = read(HERE/'impressions.json')[name]['sha256']
        assert len(plates) == {'AMR26': 1, 'A526': 9}.get(code, 2)
        assert all(n.label == name and n['Reference'] == expected and not n.image.is_missing
                   and Path(bpy.path.abspath(n.image.filepath)).resolve() == MASTER for n in plates)
    else:
        assert not plates
    return spec(code)
