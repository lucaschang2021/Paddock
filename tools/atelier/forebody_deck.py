"""Side returns and the calibrated path across the thin fin.

Each shipped finish is reproducible from its own original source files.
The Cadillac revision is archived, byte for byte, in forebody_reserve.
Only three cars add the new film coordinates. No mesh is re-exported.
"""
from pathlib import Path

import forebody_reserve as reserve
import forebody_cowl_print as cowl
from forebody_index import digest
from forebody_reserve import (ALPINE, REGISTER, BADGES, TAG, TEAMS, accept,
    banks, bay, die, finish, front, wheel_authors, keep_seam, rail, rail_authors,
    CADILLAC, SEAM, inks, stripe)


def authors():
    return dict(reserve.authors(), **{
        name: digest(Path(__file__).with_name(name))
        for name in ('forebody_reserve.py', 'forebody_cowl_print.py')})


def spec(code):
    item = reserve.spec(code)
    if code in cowl.DIES:
        item['fin'] = cowl.chart(code)
    return item


def validate(deck):
    layer = deck['returnFilm']
    signed, code = layer['authors'], deck['code']
    if 'forebody_reserve.py' in signed:
        assert signed == authors()
        settings = spec(code)
    elif 'forebody_rail.py' in signed:
        expected = reserve.authors()
        expected['forebody_deck.py'] = digest(Path(reserve.__file__))
        assert signed == expected
        settings = reserve.spec(code)
    else:
        return reserve.validate(deck)
    assert layer['groups'] == {str(i): settings for i in range(1, 5)}


def inspect(scene, code):
    item = reserve.inspect(scene, code)
    if code in cowl.DIES:
        stamps = {node.node_tree.get(cowl.TAG) for node in cowl.plates(scene, code)}
        if stamps != {None}:
            item['fin'] = cowl.check(scene, code)
    return item


def apply(scene, code, cache=None, exchange=None):
    if cache is None:
        cache = {}
    item = reserve.apply(scene, code, cache, exchange)
    if code in cowl.DIES:
        item['fin'] = cowl.fit(scene, code, cache.setdefault(cowl.TAG, {}))
    assert item == spec(code)
    return item
