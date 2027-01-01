"""Apply the front-wheel and floor-stay clearances to the existing bank edition.

Each edit is made on a local material in the four coloured scenes. Verify
the incoming banks, the staged file and the installed file independently.
"""
import json
import sys
from pathlib import Path

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from forebody_deck_pass import baseline, check, ed, open_scene, safe, stock, surface_deck
from forebody_mark_books import publish


def fit(code, mode):
    assert __debug__ and code in stock.front.PANELS and mode in ('publish', 'verify')
    book, ledger = safe(ed.path(code)), safe(ed.receipt(code))
    before = ed.digest(baseline(book))
    prior = ed.digest(baseline(ledger))

    def verify(updated):
        data = surface_deck(ed.root, code)
        assert data['sha256'] == ed.digest(book)
        assert data['sideMarks']['parent'] == before and data['sideMarks']['record'] == prior
        open_scene(book)
        check(code, data, data['sideMarks']['geometry'])
        assert stock.front.TAG not in bpy.data.scenes[ed.title(code, 5)]
        if updated:
            assert data['returnFilm']['authors'] in (stock.wheel_authors(), stock.authors())
            for k in '1234':
                assert data['returnFilm']['groups'][k] == stock.spec(code)
                if code == 'AMR26':
                    stock.front.probe_leaf(bpy.data.scenes[ed.title(code, int(k))])
        return data

    def build(stage, report):
        data = verify(False)
        assert 'forebody_banks.py' not in data['returnFilm']['authors']
        groups, cache = {}, {}
        for k in '1234':
            scene = bpy.data.scenes[ed.title(code, int(k))]
            added = stock.front.fit(scene, code, cache)
            groups[k] = dict(data['returnFilm']['groups'][k], clearance=added)
        data['returnFilm'] = dict(groups=groups, authors=stock.authors())
        mesh = data['sideMarks']['geometry']
        check(code, data, mesh)
        ed.relative()
        ed.save_staged(stage)
        open_scene(stage)
        check(code, data, mesh)
        if code == 'AMR26':
            for k in '1234':
                stock.front.probe_leaf(bpy.data.scenes[ed.title(code, int(k))])
        data.update(file=stage.name, sha256=ed.digest(stage))
        with report.open('x', encoding='utf8') as stream:
            json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=1)
        print('Reopened wheel clearance', code, mesh, data['sha256'], flush=True)

    if mode == 'verify' or 'forebody_banks.py' in ed.read(ledger)['returnFilm']['authors']:
        current = verify(True)
        print('Verified wheel clearance', code, current['sha256'], flush=True)
    else:
        publish(book, ledger, build, lambda: verify(True))


if __name__ == '__main__':
    action, *cars = ed.args[2:]
    assert cars
    for car in cars:
        fit(car, action)
