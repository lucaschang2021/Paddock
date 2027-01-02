"""Set the GR join and the two rail transfers against the measured wheel camera.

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
from forebody_deck_pass import check, surfaces, signature
from forebody_mark_books import publish
import forebody_deck as stock
import forebody_lettering as lettering


def record_mounts(code):
    """Include the linked cowling before as well as after its local slot override."""
    import numpy as np
    from hashlib import sha256
    if code != 'VF-26':
        return {}
    result = {}
    for i in range(1, 5):
        sc = bpy.data.scenes[ed.title(code, i)]
        obj, index = lettering.insert(sc)
        mesh = obj.data
        assert mesh.library and index == 2
        stamp = sha256(mesh.name.encode('utf8'))
        stamp.update(np.ascontiguousarray(obj.matrix_basis, dtype=np.float32))
        stamp.update(bytes([index]))
        arrays = [(mesh.vertices, 'co', 3, np.float32), (mesh.loops, 'vertex_index', 1, np.int32),
                  (mesh.polygons, 'loop_total', 1, np.int32),
                  (mesh.polygons, 'material_index', 1, np.int32)]
        arrays.extend((uv.data, 'uv', 2, np.float32) for uv in mesh.uv_layers)
        for elements, name, width, dtype in arrays:
            a = np.empty(width*len(elements), dtype=dtype)
            elements.foreach_get(name, a)
            stamp.update(a)
        result[sc.name] = stamp.hexdigest()
    return result


def verify_geometry(code, data):
    report = data['returnFilm']['registration']
    assert record_mounts(code) == report['inserts']
    rows = surfaces(code)
    if code == 'VF-26':
        for name in report['inserts']:
            obj, index = lettering.insert(bpy.data.scenes[name])
            assert obj.data.library and obj.material_slots[index].link == 'OBJECT'
            rows.pop('object/'+obj.name)
    assert signature(rows) == report['before']
    check(code, data, data['sideMarks']['geometry'])


def run(code, mode):
    assert __debug__ and code in lettering.DIES and mode in ('proof', 'publish', 'verify')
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
        verify_geometry(code, data)
        print('Verified letters', code, data['returnFilm']['registration']['before'], data['sha256'], flush=True)

    if mode == 'verify' or 'letters' in prior['groups']['1']:
        return verify()

    def build(stage, report):
        open_scene(path)
        check(code, before, mesh)
        revised = deepcopy(before)
        layer = revised['returnFilm']
        layer['registration'] = dict(before=mesh, inserts=record_mounts(code))
        plates = {}
        for index in range(1, 5):
            sc = bpy.data.scenes[ed.title(code, index)]
            painting = lettering.fit(sc, code, plates, ed.replace)
            layer['groups'][str(index)]['letters'] = painting
            assert layer['groups'][str(index)] == stock.inspect(sc, code)
        layer['authors'] = stock.authors()
        stock.validate(revised)
        # The local object inventory now also lists the four material
        # holders. Verify the unchanged set and each linked data block.
        revised['sideMarks']['geometry'] = signature(surfaces(code))
        verify_geometry(code, revised)
        if mode == 'proof':
            # Same lens, light and shutter. A temporary low-sample proof
            # never updates the production asset or its calibration ledger.
            from forebody_elevation_camera import aim, registered, CHECK, PROOF
            path_out = PROOF/'InkTrack.webp'
            assert not path_out.exists() and not path_out.is_symlink()
            sc = bpy.data.scenes[before['scenes']['1']['name']]
            _, job = registered(code)
            rig = aim(sc, job, True, 'OPTIX')
            assert rig == ed.read(CHECK/('Matched-'+code+'.json'))['rig']
            sc.cycles.samples = 48
            sc.render.image_settings.file_format = 'WEBP'
            sc.render.image_settings.quality = 100
            sc.render.image_settings.color_mode = 'RGB'
            sc.render.filepath = str(path_out)
            bpy.ops.render.render(write_still=True, scene=sc.name)
            assert path_out.is_file() and ed.digest(path) == before['sha256']
            print('Trial exposure', code, ed.digest(path_out), flush=True)
            return
        ed.relative()
        ed.save_staged(stage)
        open_scene(stage)
        verify_geometry(code, revised)
        revised.update(file=stage.name, sha256=ed.digest(stage))
        with report.open('x', encoding='utf8') as stream:
            json.dump(revised, stream, ensure_ascii=False, indent=1, allow_nan=False)
        assert ed.read(report) == revised

    if mode == 'proof':
        return build(None, None)
    publish(path, ledger, build, verify)


if __name__ == '__main__':
    mode, *cars = ed.args[2:]
    assert cars
    for car in cars:
        run(car, mode)
