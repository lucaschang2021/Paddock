"""Fit the local cover projection to the measured Bahrain camera.

Refresh only existing colour scenes. Preserve the white model, meshes,
linked cameras, original print proofs and the signatures of earlier passes.
"""
from copy import deepcopy
import json
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_side_marks import baseline, ed, open_scene, safe, surface_deck
from forebody_deck_pass import check
from forebody_mark_books import publish
import forebody_deck as stock
import forebody_cowl_print as cowl


def run(code, mode):
    assert __debug__ and code in cowl.DIES and mode in ('publish', 'verify')
    path, ledger = safe(ed.path(code)), safe(ed.receipt(code))
    before = surface_deck(ed.root, code)
    assert ed.digest(path) == before['sha256'] and ed.read(ledger) == before
    assert before['sideMarks']['parent'] == ed.digest(baseline(path))
    assert before['sideMarks']['record'] == ed.digest(baseline(ledger))
    mesh = before['sideMarks']['geometry']
    prior = before['returnFilm']

    def verify():
        data = surface_deck(ed.root, code)
        assert data['returnFilm']['authors'] == stock.authors()
        open_scene(path)
        check(code, data, mesh)
        print('Verified fin', code, mesh, data['sha256'], flush=True)

    if mode == 'verify' or 'fin' in prior['groups']['1']:
        return verify()

    def build(stage, report):
        open_scene(path)
        check(code, before, mesh)
        revised = deepcopy(before)
        layer = revised['returnFilm']
        plates = {}
        for index in range(1, 5):
            sc = bpy.data.scenes[ed.title(code, index)]
            painting = cowl.fit(sc, code, plates)
            layer['groups'][str(index)]['fin'] = painting
            assert layer['groups'][str(index)] == stock.inspect(sc, code)
        layer['authors'] = stock.authors()
        stock.validate(revised)
        ed.relative()
        ed.save_staged(stage)
        open_scene(stage)
        check(code, revised, mesh)
        revised.update(file=stage.name, sha256=ed.digest(stage))
        with report.open('x', encoding='utf8') as stream:
            json.dump(revised, stream, ensure_ascii=False, indent=1, allow_nan=False)
        assert ed.read(report) == revised

    publish(path, ledger, build, verify)


if __name__ == '__main__':
    mode, *cars = ed.args[2:]
    assert cars
    for car in cars:
        run(car, mode)
