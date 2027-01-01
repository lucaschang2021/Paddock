"""Repair the inner transfers in the five-scene edition.

Invoke with Blender in the same environment as forebody_side_marks.py.
Use the original SideMarks hard links as the rollback point. Only accept an
unedited original or a verified, earlier crown registration as the input.
The earlier crown uses the same mesh and artwork as the completed edition.
"""
import json
import os
from hashlib import sha256
import numpy as np
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_side_marks import (baseline, ed, safe, scene_check, surfaces as originals, signature, open_scene,
                                 revise, examine, crown)
from forebody_installation import surface_deck
import forebody_assembly as assembly
import forebody_deck as stock

BEFORE = '69577f727ddb4b129d5e05ce8a31d000519609d0ffdd63aca9e0d2f550a79390'


def surfaces(code):
    rows = originals(code)
    if code != 'VCARB-03':
        return rows
    for i in range(1, 5):
        sc = bpy.data.scenes[ed.title(code, i)]
        ob, seat = stock.bay(sc, code)
        rows.pop('object/'+ob.name, None)
        # Before and after the local slot override, compare the linked
        # vertices, polygons, UVs, transform and actual seat index.
        data = ob.data
        key = sha256(data.name.encode())
        key.update(bytes([seat]))
        key.update(np.ascontiguousarray(ob.matrix_basis, dtype=np.float32))
        arrays = [(data.vertices, 'co', 3, np.float32), (data.loops, 'vertex_index', 1, np.int32),
                  (data.polygons, 'loop_total', 1, np.int32),
                  (data.polygons, 'material_index', 1, np.int32)]
        arrays.extend((uv.data, 'uv', 2, np.float32) for uv in data.uv_layers)
        for elements, name, width, dtype in arrays:
            a = np.empty(width*len(elements), dtype=dtype)
            elements.foreach_get(name, a)
            key.update(a)
        rows['insert/'+sc.name] = key.hexdigest()
    return rows


def check(code, doc, mesh):
    scene_check(code, doc)
    assert signature(surfaces(code)) == mesh == doc['sideMarks']['geometry']
    stock.validate(doc)
    if code in crown.DIES:
        crown.validate(doc)
        examine(code, doc, mesh)
    for i in range(1, 5):
        sc = bpy.data.scenes[ed.title(code, i)]
        assert stock.inspect(sc, code) == doc['returnFilm']['groups'][str(i)]
    assert stock.TAG not in bpy.data.scenes[ed.title(code, 5)]
    assert not any(x.is_missing for x in (*bpy.data.images, *bpy.data.libraries))
    ed.show(bpy.data.scenes[ed.title(code, 1)])


def assemble(code, doc, old, receipt, mesh):
    if 'crown' in doc:
        # Reuse the published artwork only after checking its geometry,
        # original parent and all inputs to the print across all four scenes.
        assert code in crown.DIES
        active = doc['sideMarks']
        assert active['parent'] == old['sha256'] and active['record'] == ed.digest(receipt)
        assert active['geometry'] == mesh
        assert active['author'] == ed.digest(Path(__file__).with_name('forebody_side_marks.py'))
        assert {k: v for k, v in doc.items() if k not in ('sideMarks', 'crown', 'sha256')} == {
            k: v for k, v in old.items() if k != 'sha256'}
        stamp = doc['crown']['authors']
        expected = crown.authors()
        assert stamp == expected or stamp == dict(expected, **{'forebody_installation.py': BEFORE})
        examine(code, doc, mesh)
        doc['crown']['authors'] = expected
        crown.validate(doc)
    else:
        assert doc == old
        if code in crown.DIES:
            revise(code, doc, old)
    cache, groups = {}, {}
    for i in range(1, 5):
        sc = bpy.data.scenes[ed.title(code, i)]
        groups[str(i)] = stock.apply(sc, code, cache, ed.replace)
    doc['sideMarks'] = dict(parent=old['sha256'], record=ed.digest(receipt), geometry=mesh,
                            author=ed.digest(Path(__file__)))
    doc['returnFilm'] = dict(authors=stock.authors(), groups=groups)
    check(code, doc, mesh)


def run(code, action):
    assert __debug__ and code in stock.TEAMS and action in ('trial', 'publish', 'verify', 'restore')
    book, ledger = safe(ed.path(code)), safe(ed.receipt(code))
    parent, prior = baseline(book), baseline(ledger)
    orig = ed.read(prior)
    assert ed.digest(parent) == orig['sha256']
    expected = (ed.digest(book), ed.digest(ledger))
    doc = ed.read(ledger)
    assert doc['sha256'] == expected[0]
    tmp = safe(book.with_name('.SideMarks.next.blend'))
    note = safe(ledger.with_suffix('.pending'))
    assert not tmp.exists() and not note.exists()

    def restore():
        os.link(parent, tmp)
        os.link(prior, note)
        os.replace(tmp, book)
        os.replace(note, ledger)
        assert ed.read(ledger) == orig and ed.digest(book) == orig['sha256']

    if action == 'restore':
        assert doc['sideMarks']['parent'] == orig['sha256']
        assert doc['sideMarks']['record'] == ed.digest(prior) and 'returnFilm' in doc
        restore()
        return
    if action == 'verify' or 'returnFilm' in doc:
        assert surface_deck(ed.root, code) == doc
        open_scene(book)
        check(code, doc, doc['sideMarks']['geometry'])
        print('Verified return', code, doc['sha256'], flush=True)
        return

    assert assembly.surface_deck(ed.root, code) == doc
    open_scene(book)
    scene_check(code, doc)
    mesh = signature(surfaces(code))
    assemble(code, doc, orig, prior, mesh)
    try:
        ed.relative()
        ed.save_staged(tmp)
        open_scene(tmp)
        check(code, doc, mesh)
        doc['sha256'] = ed.digest(tmp)
        print('Reopened return', code, mesh, doc['sha256'], flush=True)
        if action == 'trial':
            return
        with note.open('x', encoding='utf8') as f:
            json.dump(doc, f, indent=1, ensure_ascii=False, allow_nan=False)
        assert ed.read(note) == doc and (ed.digest(book), ed.digest(ledger)) == expected
        # Use directory entry replacement to keep the baseline links immutable.
        os.replace(tmp, book)
        try:
            os.replace(note, ledger)
            assert surface_deck(ed.root, code) == doc
        except BaseException:
            if note.is_file():
                safe(note).unlink()
            restore()
            raise
        print('Published return', code, doc['sha256'], flush=True)
    finally:
        for p in (tmp, note):
            if safe(p).is_file():
                p.unlink()


if __name__ == '__main__':
    action, *cars = ed.args[2:]
    assert cars
    for car in cars:
        run(car, action)
