"""Letter spacing on the Haas fin and Ferrari cockpit rail.

Older editions retain their exact signed source in forebody_fin. The Audi
test-day camera has eight staggered samples of the same colour bitmap to
recover the thin keyline. Only the central UV drives the return print.
"""
from pathlib import Path
from types import SimpleNamespace

import forebody_fin as prior
import forebody_lettering as letters
from forebody_index import digest
from forebody_fin import (ALPINE, REGISTER, BADGES, TAG, TEAMS, accept,
    banks, bay, die, finish, front, wheel_authors, keep_seam, rail, rail_authors,
    CADILLAC, SEAM, inks, stripe, cowl, reserve)


def authors():
    return dict(prior.authors(), **{
        name: digest(Path(__file__).with_name(name))
        for name in ('forebody_fin.py', 'forebody_lettering.py')})


def spec(code):
    item = prior.spec(code)
    if code in letters.DIES:
        item['letters'] = letters.chart(code)
    return item


def validate(deck):
    layer, code = deck['returnFilm'], deck['code']
    signed = layer['authors']
    if 'forebody_fin.py' in signed:
        assert signed == authors()
        if code in letters.DIES:
            assert len(layer['registration']['before']) == 64
            assert len(layer['registration']['inserts']) == (4 if code == 'VF-26' else 0)
        settings = spec(code)
    elif 'forebody_reserve.py' in signed:
        expected = prior.authors()
        expected['forebody_deck.py'] = digest(Path(prior.__file__))
        assert signed == expected
        settings = prior.spec(code)
    else:
        return prior.validate(deck)
    assert layer['groups'] == {str(i): settings for i in range(1, 5)}


def test_day(scene, code):
    """Recognize only the Audi camera rig from track_session_print.

    Validate both the eight offsets and the unique primary colour sampler.
    The extra taps remain wired to the high-resolution source, never to
    lettering already composited on the curved return.
    """
    if code != 'R26':
        return []
    rows = []
    for mat, shell in banks.panels(scene, code):
        assert not shell
        nodes = mat.node_tree.nodes
        ring = [n for n in nodes if n.label.startswith('Keyline • ')]
        if not ring:
            continue
        assert {n.label for n in ring} == {'Keyline • '+str(i) for i in range(1, 9)}
        assert len(ring) == 8
        tree = SimpleNamespace(nodes=[n for n in nodes if n not in ring])
        sockets = banks.paths(tree, code)
        assert len(sockets) == 2 and not sockets[0].node.inputs[0].is_linked
        assert all(n.type == 'TEX_IMAGE' and n.image == sockets[0].node.image
                   and n.inputs[0].is_linked and n.outputs[0].is_linked for n in ring)
        rows.append((mat, sockets))
    assert len(rows) in (0, 2)
    return rows


def inspect(scene, code):
    rig = test_day(scene, code)
    if rig:
        assert scene[TAG] == digest(Path(banks.__file__))
        group, = {letters.check_links(mat, sockets, scene[TAG], TAG) for mat, sockets in rig}
        assert group['Application'] == scene[TAG]
        return banks.spec(code)
    item = prior.inspect(scene, code)
    if letters.TAG in scene:
        item['letters'] = letters.check(scene, code)
    return item


def apply(scene, code, cache=None, exchange=None):
    if cache is None:
        cache = {}
    rig = test_day(scene, code)
    if rig:
        import bpy
        assert TAG not in scene
        group = banks.graph(code, False)
        for mat, sockets in rig:
            letters.interpose(mat, sockets, group, TAG)
        scene[TAG] = group['Application']
        bpy.context.view_layer.update()
        item = inspect(scene, code)
    else:
        item = prior.apply(scene, code, cache, exchange)
    if code in letters.DIES:
        item['letters'] = letters.fit(scene, code, cache.setdefault(letters.TAG, {}))
    assert item == spec(code)
    return item
