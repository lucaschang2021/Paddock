"""Re-register W17 on the side photograph without resampling a mesh.

Run from Blender in trial, publish or verify mode. The approved original
is kept intact. Stage on the same volume and keep rollback links to the
loaded book until its replacement has been validated from disk.
"""
from copy import deepcopy
from pathlib import Path
import json
import os
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_side_marks import (baseline, ed, examine, open_scene, revise, safe,
                                 scene_check, signature, surface_deck, surfaces)
import forebody_silver_paint as silver


FIRST = ('3f380c763fa822b3765df96ce2fdf88fd8b8439373386d58fdfbdebea62553e1',
         '2561553032cfab412e9df30c651e20eb29b10818fa920db448f6d4a15a854968')
STUDIO = ('8bbb2a15e57ed16440f929be7f91331c8d88b67fc2e1e88006c5670e8cb550f7',
          'd4206b6f1cdd41d67677cca6f96aa6da5842bf4d0c65a895723eb139e54760ea')
CIRCUIT = ('2dbb652b8a37337f18f7c50e0aaa8033ea1311359de5e298428ace3be77766ba',
           'a0ec6361151fcdc9da3c44bb426c12d8abbfe8cc19ab4faf749f43e67bd6bc46')
CHEEK = ('f2a932cc011421db7808434f308175e25fc5a3aa0b35ef418af7f7d729068d17',
         '194b79b28934ef45ad0021d0a6fc4ca3d37137114da052fbe46530a3e0cd4fea')
CROWN = ('bb366055812c7cad6692270ef1e6bf4e735b1257797bcfd250e97651327ed0fe',
         '2c686806a3ce7739d4ff392f0247b3c7a8ecf8fcb0538095d246152d190257c1')
APPROVED = (FIRST, STUDIO, CIRCUIT, CHEEK, CROWN)
CODE = 'W17'


def check(doc):
    assert doc['sideMarks']['author'] == ed.digest(Path(__file__))
    examine(CODE, doc, doc['sideMarks']['geometry'])
    for i in range(1, 5):
        sc = bpy.data.scenes[ed.title(CODE, i)]
        silver.check_panels(sc)
    assert silver.GRID_TAG not in bpy.data.scenes[ed.title(CODE, 5)]


def proof():
    """Expose the materials in memory at the actual test-day azimuth."""
    from forebody_elevation_camera import aim, registered
    check = ed.read(ed.work/'checks/W17-Elevation.json')
    photo, job = registered(CODE)
    assert photo == check['sources']['photo']
    scene = bpy.data.scenes[ed.title(CODE, 1)]
    assert aim(scene, job, True, 'OPTIX') == check['rig']
    scene.cycles.samples = 44
    output = ed.work/'profile/InkTrack.webp'
    assert not output.is_symlink() and output.resolve() == output and not output.exists()
    scene.render.image_settings.file_format = 'WEBP'
    scene.render.image_settings.quality = 100
    scene.render.filepath = str(output)
    print('W17 optical proof', silver.identity(), flush=True)
    bpy.ops.render.render(write_still=True, scene=scene.name)
    assert output.stat().st_size > 100000


def overhead(deck):
    """Inspect both shoulders in the actual cockpit pose, without installing a print.

    The car and camera still refer to the immutable incoming assembly. Only
    the trial film is applied here. This crop never issues an edition receipt.
    """
    import forebody_outfit as outfit
    import track_studio as studio
    output = ed.work/'profile/InkTop.png'
    assert output.resolve() == output and not output.is_symlink() and not output.exists()
    assert ed.digest(ed.path(CODE)) == deck['sha256']
    original = sys.argv
    try:
        sys.argv = original[:original.index('--')+1] + [
            str(ed.root), str(output.parent), '--hdri', os.environ['ATELIER_HDR'],
            '--width', '1920', '--samples', '44', '--device', 'OPTIX',
            '--cars', CODE, '--views', 'cockpit']
        opts = studio.arguments()
    finally:
        sys.argv = original
    mark = outfit.installed(ed.root, CODE, deck)
    scene = studio.setup(opts, CODE, 'cockpit')
    outfit.seat(scene, ed.root, CODE)
    outfit.refine(scene, ed.root, CODE, 'cockpit', mark, deck)
    silver.check_panels(scene)
    assert scene['Atelier view'] == 'cockpit' and scene[silver.TAG] == silver.identity()
    r = scene.render
    assert (r.resolution_x, r.resolution_y, r.resolution_percentage) == (1920, 1200, 100)
    r.use_border = r.use_crop_to_border = True
    r.border_min_x, r.border_max_x = .0, .75
    r.border_min_y, r.border_max_y = .15, .85
    r.image_settings.file_format = 'PNG'
    r.filepath = str(output)
    print('W17 overhead proof', silver.identity(), flush=True)
    bpy.ops.render.render(write_still=True, scene=scene.name)
    assert output.stat().st_size > 100000


def run(mode):
    assert __debug__ and mode in ('trial', 'publish', 'verify', 'proof', 'overhead')
    book, receipt = safe(ed.path(CODE)), safe(ed.receipt(CODE))
    source, register = baseline(book), baseline(receipt)
    old = ed.read(register)
    assert old['sha256'] == ed.digest(source)
    expected = ed.digest(book), ed.digest(receipt)
    initial = ed.read(receipt)
    assert initial['sha256'] == expected[0]
    if mode == 'verify' or (initial.get('sideMarks', {}).get('author') == ed.digest(Path(__file__))
                            and initial['silver']['packet']['source'] == silver.identity()):
        assert surface_deck(ed.root, CODE) == initial
        assert initial['sideMarks']['parent'] == old['sha256']
        assert initial['sideMarks']['record'] == ed.digest(register)
        open_scene(book)
        check(initial)
        if mode == 'proof':
            proof()
        elif mode == 'overhead':
            overhead(initial)
        print('Verified side registration', expected[0], flush=True)
        return
    assert expected in APPROVED or (source.samefile(book) and register.samefile(receipt))
    revised = deepcopy(initial)
    previous = [safe(book.with_name('.W17-Side.prev.blend')),
                safe(receipt.with_name('.W17-Side.prev.json'))]
    stage = safe(book.with_name('.W17-Side.next.blend'))
    note = safe(receipt.with_name('.W17-Side.next.json'))
    assert not any(p.exists() or p.is_symlink() for p in (*previous, stage, note))
    try:
        os.link(book, previous[0])
        os.link(receipt, previous[1])
        open_scene(book)
        scene_check(CODE, initial)
        mesh = signature(surfaces(CODE))
        if expected in APPROVED:
            assert initial['sideMarks']['geometry'] == mesh
            assert initial['sideMarks']['parent'] == old['sha256']
            assert initial['sideMarks']['record'] == ed.digest(register)
        revise(CODE, revised, initial)
        groups = {}
        for i in range(1, 5):
            silver.registration(bpy.data.scenes[ed.title(CODE, i)], groups, initial['silver']['packet']['source'])
        revised['sideMarks'] = dict(parent=old['sha256'], record=ed.digest(register),
                                    geometry=mesh, author=ed.digest(Path(__file__)))
        assert {k: v for k, v in revised.items() if k not in ('sideMarks', 'silver', 'sha256')} == {
            k: v for k, v in old.items() if k not in ('silver', 'sha256')}
        if mode in ('proof', 'overhead'):
            check(revised)
            if mode == 'proof':
                proof()
            else:
                overhead(revised)
            assert expected == (ed.digest(book), ed.digest(receipt))
            return
        ed.relative()
        ed.save_staged(stage)
        open_scene(stage)
        check(revised)
        revised['sha256'] = ed.digest(stage)
        assert expected == (ed.digest(book), ed.digest(receipt))
        print('Reopened W17', mesh, revised['sha256'], flush=True)
        if mode == 'trial':
            return
        with note.open('x', encoding='utf8') as f:
            json.dump(revised, f, ensure_ascii=False, indent=1, allow_nan=False)
        assert ed.read(note) == revised
        os.replace(stage, book)
        try:
            os.replace(note, receipt)
            assert surface_deck(ed.root, CODE) == revised
        except BaseException:
            os.replace(previous[0], book)
            if not previous[1].samefile(receipt):
                os.replace(previous[1], receipt)
            raise
        print('Published W17 registration', revised['sha256'], flush=True)
    finally:
        for tmp in (stage, note, *previous):
            if safe(tmp).is_file():
                tmp.unlink()


if __name__ == '__main__':
    run(ed.args[2])
