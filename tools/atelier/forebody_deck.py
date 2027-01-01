"""Join the existing sidepod print with the optional front clearances.

The signed bank treatment lives in forebody_banks.py, byte-for-byte as
engraved before the front wheel and stay adjustments. Its original receipt
uses the older filename. Do not reissue unchanged scenes or their CAD proofs.
"""
from pathlib import Path

import forebody_banks as banks
import forebody_clearance as front
from forebody_banks import BADGES, TAG, TEAMS, accept, finish
from forebody_index import digest


def authors():
    return dict(banks.authors(), **{name: digest(banks.HERE/name) for name in
                ('forebody_banks.py', 'forebody_clearance.py', 'CircuitPrint.png',
                 'ForebodyPrint.png', 'impressions.json')})


def spec(code):
    base = banks.spec(code)
    if code in front.PANELS:
        base['clearance'] = front.spec(code)
    return base


def validate(deck):
    layer = deck['returnFilm']
    code = deck['code']
    if 'forebody_banks.py' in layer['authors']:
        expected, case = authors(), spec(code)
    else:
        # Historical receipt. The entire source of the old engraving
        # must match, including the projection function and its validation.
        expected, case = banks.authors(), banks.spec(code)
        expected['forebody_deck.py'] = digest(Path(banks.__file__))
    assert layer['authors'] == expected
    assert layer['groups'] == {str(i): case for i in range(1, 5)}


def apply(scene, code, cache=None, exchange=None):
    if cache is None:
        cache = {}
    base = banks.apply(scene, code, cache, exchange)
    if code in front.PANELS:
        base['clearance'] = front.fit(scene, code, cache.setdefault(front.TAG, {}))
    assert base == spec(code)
    return base


def inspect(scene, code):
    base = banks.inspect(scene, code)
    if front.TAG in scene:
        base['clearance'] = front.inspect(scene, code)
    return base
