"""Surface handoff including optional, independently signed cover transfers.

The mechanical assembly remains byte-identical in forebody_assembly. Its
signature covers the registered car and camera rig. Only a car carrying a
second print consumes the additional signature and coating operation here.
"""
from hashlib import sha256
from pathlib import Path

import forebody_assembly as assembly
from forebody_assembly import replace, shoulders
from forebody_index import digest


def surface_deck(root, code):
    deck = assembly.surface_deck(root, code)
    if 'crown' in deck:
        from forebody_crown import validate
        validate(deck)
    if 'returnFilm' in deck:
        from forebody_deck import validate
        validate(deck)
    return deck


def installed(root, code, deck=None):
    if deck is None:
        deck = surface_deck(root, code)
    data = assembly.installed(root, code, deck)
    if 'crown' in deck:
        from forebody_crown import validate
        validate(deck)
        stamp = deck['crown']['authors']
        assert stamp['forebody_installation.py'] == digest(Path(__file__))
        fields = [data['installed'], deck['crown']['groups']['1']['master']]
        fields.extend(stamp[name] for name in sorted(stamp))
        data['installed'] = sha256(''.join(fields).encode('ascii')).hexdigest()
    if 'returnFilm' in deck:
        from forebody_deck import validate
        validate(deck)
        stamp = deck['returnFilm']['authors']
        fields = [data['installed'], *(stamp[name] for name in sorted(stamp))]
        data['installed'] = sha256(''.join(fields).encode('ascii')).hexdigest()
    return data


def refine(scene, root, code, view, mark, deck):
    scene = assembly.refine(scene, root, code, view, mark, deck)
    if 'crown' in deck and not view.startswith('mix'):
        from forebody_crown import apply
        assert apply(scene, code) == deck['crown']['groups']['1'], (code, view)
    if 'returnFilm' in deck and not view.startswith('mix'):
        from forebody_deck import apply
        assert apply(scene, code) == deck['returnFilm']['groups']['1'], (code, view)
    return scene
