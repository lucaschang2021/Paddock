"""Registered colour on both pod shoulders, including the thin Cadillac seam.

The immutable print and wheel/rail programs also authenticate previously
accepted scenes. Only a new engraving includes this seam correction in its
receipt. RGB, the response plate and the clearcoat must share one window.
"""
from pathlib import Path

import forebody_rail as rail
from forebody_rail import (ALPINE, REGISTER, BADGES, TAG, TEAMS, accept, banks,
                           bay, die, finish, front, wheel_authors)
from forebody_index import digest

CADILLAC = 'MAC-26'
SEAM = 'TWG / seam reserve'


def rail_authors():
    return dict(rail.authors(), **{'forebody_deck.py': digest(Path(rail.__file__))})


def authors():
    return dict(rail.authors(), **{'forebody_rail.py': digest(Path(rail.__file__))})


def spec(code):
    data = rail.spec(code)
    if code == CADILLAC:
        data['reserveMM'] = 5
    return data


def validate(deck):
    layer, code = deck['returnFilm'], deck['code']
    signed = layer['authors']
    if 'forebody_wheel_print.py' not in signed:
        return rail.validate(deck)
    if 'forebody_rail.py' not in signed:
        assert signed == rail_authors()
        case = rail.spec(code)
    else:
        assert signed == authors()
        case = spec(code)
    assert layer['groups'] == {str(i): case for i in range(1, 5)}


def keep_seam(c, x, h, mask):
    """Leave the original 5 mm line and its clearcoat behind the TWG die.

    Stations match flanks.cadillac. Only these three segments of the
    polyline pass through the ink rectangle. The projection is in metres.
    """
    a = c.plus(-47./219., c.sub(x, .023), .566)
    b = c.plus(-80./255., c.sub(x, .023), .566)
    d = c.plus(-81./329., c.sub(x, .278), .486)
    seam = c.calc('MAXIMUM', c.calc('MINIMUM', a, b), d)
    edge = c.window(c.sub(h, seam), -.0026, .0026, .00076)
    return c.mul(mask, c.sub(1., edge))


def stripe(graph):
    from forebody_enamel import Coat, wire
    c = Coat.__new__(Coat)
    c.g = graph
    base, = [n for n in graph.nodes if n.label == 'TWG / return']
    coords, = [n for n in graph.nodes if n.label == 'Body metres']
    x, _, h = c.xyz(coords.outputs['Object'])
    old, = base.inputs[0].links
    taps = [link.to_socket for link in old.from_socket.links]
    assert len(taps) == 3
    output = keep_seam(c, x, h, old.from_socket)
    output.node.label = SEAM
    for target in taps:
        wire(graph, output, target)
    dst, = [n for n in graph.nodes if n.type == 'GROUP_OUTPUT']
    c.layout(dst)


def inks(scene):
    groups = set()
    for material, shell in banks.panels(scene, CADILLAC):
        assert not shell
        node, = [n for n in material.node_tree.nodes if n.label == TAG]
        groups.add(node.node_tree)
    group, = groups
    return group


def inspect(scene, code):
    data = rail.inspect(scene, code)
    if code == CADILLAC:
        group = inks(scene)
        links = [n for n in group.nodes if n.label == SEAM]
        if not links:
            return data
        mask, = links
        assert mask.operation == 'MULTIPLY'
        ports = [link.to_socket for link in mask.outputs[0].links]
        assert len(ports) == 3 and all(p == p.node.inputs[0] for p in ports)
        assert all(p.node.label.endswith('TWG / return') for p in ports)
        data['reserveMM'] = 5
    return data


def apply(scene, code, cache=None, exchange=None):
    data = rail.apply(scene, code, cache, exchange)
    if code == CADILLAC:
        group = inks(scene)
        if not any(n.label == SEAM for n in group.nodes):
            stripe(group)
        data = inspect(scene, code)
    assert data == spec(code)
    return data
