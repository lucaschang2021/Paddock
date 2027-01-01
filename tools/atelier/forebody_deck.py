"""Dispatch signed side prints and align the Alpine badge to the outer lip.

The first two tools are still used to engrave the base film and clearances.
Use their original bytes to authenticate archived scenes. Updating the BWT
die must not silently retag other cars or their unchanged cameras.
"""
from contextlib import contextmanager
from pathlib import Path

import forebody_wheel_print as wheel
from forebody_wheel_print import banks, front
from forebody_banks import TAG, TEAMS, accept, finish, bay
from forebody_index import digest

# Body metres from the origin, height, active width, depth, and rake.
# Leave the black keyline clear of the scoop under the projecting lip.
ALPINE = 'A526'
BADGES = dict(banks.BADGES, A526=('bwt', .382, .350, .745, .220, 0.))
REGISTER = 'BWT / outside rail'


def wheel_authors():
    return dict(wheel.authors(), **{'forebody_deck.py': digest(Path(wheel.__file__))})


def authors():
    return dict(wheel.authors(), **{'forebody_wheel_print.py': digest(Path(wheel.__file__))})


def spec(code):
    data = wheel.spec(code)
    if code == ALPINE:
        data['registration'] = list(BADGES[code])
    return data


def validate(deck):
    layer, code = deck['returnFilm'], deck['code']
    signed = layer['authors']
    if 'forebody_banks.py' not in signed:
        return wheel.validate(deck)
    if 'forebody_wheel_print.py' not in signed:
        assert signed == wheel_authors()
        case = wheel.spec(code)
    else:
        assert signed == authors()
        case = spec(code)
    assert layer['groups'] == {str(i): case for i in range(1, 5)}


@contextmanager
def die(code):
    # Blender creates the shader nodes on the main thread. Restore the
    # original die even on an interrupted generation or failed inspection.
    if code != ALPINE:
        yield
        return
    import threading
    assert threading.current_thread() is threading.main_thread()
    prior = banks.BADGES[code]
    try:
        banks.BADGES[code] = BADGES[code]
        yield
    finally:
        banks.BADGES[code] = prior


def apply(scene, code, cache=None, exchange=None):
    with die(code):
        data = wheel.apply(scene, code, cache, exchange)
    if code == ALPINE:
        scene[REGISTER] = digest(Path(__file__))
    assert data == spec(code)
    return data


def inspect(scene, code):
    if code != ALPINE or REGISTER not in scene:
        return wheel.inspect(scene, code)
    assert scene[REGISTER] == digest(Path(__file__))
    with die(code):
        return wheel.inspect(scene, code)
