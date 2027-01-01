"""Register the fin and cowling as one print at the Bahrain elevation.

Coordinates are local metres. On a fin the measured half-width is only
9-15 mm. Keep its sides distinct and its top clean. Across the shoulder
use a small depth component to keep a finite scale as height levels out.
"""
from pathlib import Path

import forebody_crown as stock
from forebody_index import digest

TAG = 'Bahrain • fin registration'
# Longitudinal centre, elevation coordinate, width, depth, noseward rise.
DIES = {
    'MCL40': [
        ['geminiword', .806, .750, .399, .108, -.035],
        ['gemini', 1.119, .746, .157, .135, -.035],
        ['allwyn', .351, .751, .317, .095, -.006],
    ],
    'FW48': [
        ['atlword', .904, .674, .768, .090, -.025],
        ['atlassian', .891, .805, .198, .132, -.027],
    ],
    'A526': [
        ['eni', .767, .809, .493, .179, -.035],
    ],
}


def chart(code):
    return {'dies': DIES[code], 'halfWidthMM': [3, 7], 'slope': .10}


def plates(scene, code):
    materials = {stock.cover(scene, code)}
    for ob, seat in [stock.cowling(scene, code), *stock.adjacent(scene, code)]:
        materials.add(ob.material_slots[seat].material)
    for mat in materials:
        assert not mat.library
        node, = [n for n in mat.node_tree.nodes if n.label == stock.TAG]
        yield node


def graph(code):
    from forebody_enamel import Coat, wire
    c = Coat.__new__(Coat)
    # Keep the original seam repair and plate separation. Replace only
    # the stamps printed on top of the clean stock, in both plate channels.
    g = c.g = stock.graph(code)
    g[TAG] = digest(Path(__file__))
    out, = [n for n in g.nodes if n.type == 'GROUP_OUTPUT']
    def channel(label):
        node, = [n for n in g.nodes if n.label == label]
        return node.outputs[0]

    pigment = channel('Clean stock')
    carrier = channel('Unprinted film')
    x, y, h = c.xyz(channel('Body metres').node.outputs['Object'])
    z = c.calc('ABSOLUTE', y)
    flank = c.ramp(.003, .007, z)
    hand = c.calc('SIGN', y)
    opposite = c.ramp(.002, -.002, y)
    sheet = c.plus(-.10, z, h)
    # Share the small change of viewing angle between orthographic
    # inspection and the measured track lens. This limits shear where
    # the leading A steps from the thin fin to the rolled cover.
    outer = c.calc('MINIMUM',z,.220)
    if code == 'FW48':
        # Reduce the vertical shear on the A/T crossing the fin fillet.
        blend = c.ramp(1.025, 1.203, x)
        sheet = c.plus(c.mul(.075, blend), c.sub(outer, .090), sheet)
    shift = {'FW48': -.056, 'MCL40': -.061, 'A526': .033}[code]
    tangent = c.plus(shift,c.sub(outer,.155),x)
    for die in DIES[code]:
        key, axis, height, width, depth, rake = die
        station, ordinate, bank = tangent, sheet, flank
        if key == 'geminiword':
            station = c.plus(-.157, opposite, tangent)
        elif key == 'gemini':
            station = c.plus(.469, opposite, tangent)
        elif key == 'allwyn':
            # Wordmark only, 87..274 of the original 274 by 73 decal.
            run = c.sub(x, axis)
            station = c.plus(-width*43.5/187, hand, x)
            ordinate = c.plus(.85, h, c.mul(-.527, z))
            bank = c.mul(c.ramp(.024, .037, z),
                         c.window(run,-width/2, width/2, .0003))
            width *= 274/187
        alpha, _ = c.label(key, station, y, ordinate, -axis, height,
                           width, depth, rake=-rake)
        mask = c.mul(alpha, bank)
        tone = stock.star(c,station,y,ordinate,die) if key == 'gemini' else 'f9f9f6'
        pigment = c.mix(mask,pigment,tone,label='Pigment / '+key)
        carrier = c.mix(mask,carrier,stock.packed('2c5d05'),label='Response / '+key)
    wire(g, pigment, out.inputs[0])
    wire(g, carrier, out.inputs[1])
    # Purge only unreachable nodes of this new, private group.
    active, queue = set(), [out]
    while queue:
        node = queue.pop()
        if node in active:
            continue
        active.add(node)
        queue.extend(k.from_node for p in node.inputs for k in p.links)
    for node in list(g.nodes):
        if node not in active:
            g.nodes.remove(node)
    c.layout(out)
    return g


def fit(scene, code, cache):
    if code not in cache:
        stock.inspect(scene, code)
        cache[code] = graph(code)
    # Some of the four lighting scenes share only a subset of slots.
    # They can contain a mixture during the swap. After each scene there
    # must again be one common group, verified by check().
    for n in plates(scene, code):
        if n.node_tree != cache[code]:
            assert TAG not in n.node_tree
            assert n.node_tree['Application'] == digest(Path(stock.__file__))
            n.node_tree = cache[code]
    return check(scene, code)


def check(scene, code):
    stock.inspect(scene, code)
    group, = {n.node_tree for n in plates(scene, code)}
    assert group[TAG] == digest(Path(__file__))
    for kind in ('Pigment', 'Response'):
        assert sorted(n.label for n in group.nodes if n.label.startswith(kind+' / ')) == sorted(
            kind+' / '+die[0] for die in DIES[code])
    return chart(code)
