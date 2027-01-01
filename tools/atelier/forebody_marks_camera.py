"""Re-expose the actual linked, painted scenes through the test-day lens.

Use the existing elevation board's third crop as the exact pre-print car.
Its SHA must be the pre-edit snapshot. Do not synthesize a three-dimensional
view by transforming an orthographic studio photograph in two dimensions.
"""
import json
import os
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from forebody_elevation_camera import CHECK, aim, digest, ed, read, registered, root, work

AUDIT = work/'audit'
BASE = work.parent/'shared/v1_baseline/SideMarks'


def capture(code):
    assert code in read(CHECK/'WheelCamera.json')['cars']
    sheet = CHECK/f'{code}-Elevation.json'
    old = read(sheet)
    prior = old['sources']
    deck = read(root/'Checks'/f'{code}-Surface.json')
    assert deck['code'] == code and old['code'] == code and prior['quality'] == 'print'
    path = root/deck['file']
    assert path.name == prior['installed'] == f'{code}-Surface.blend'
    assert old['sha256'] == digest(AUDIT/old['file'])
    assert old['cells'][2][2:] == [old['rig']['width'], old['rig']['height']]
    assert prior['current'] == read(BASE/'snapshot.json')[path.name]['sha256']
    assert prior['current'] == deck['sideMarks']['parent'] == digest(BASE/path.name)
    assert deck['sha256'] == digest(path) != prior['current']
    photo, job = registered(code)
    assert photo == prior['photo']
    sources = dict(current=deck['sha256'], baseline=prior['current'], elevation=digest(sheet),
                   tool=digest(Path(__file__)))
    for key, name in [('calibration', CHECK/'WheelCamera.json'), ('trace', CHECK/'WheelTrace.json'),
                      ('lens', HERE/'forebody_tip_lens.py'), ('capture', HERE/'forebody_fairing_camera.py'),
                      ('projection', HERE/'track_projection.py'), ('roll', HERE/'track_shutter.py'),
                      ('tool', HERE/'forebody_elevation_camera.py')]:
        assert digest(name) == prior[key], name
    target = AUDIT/f'Matched-{code}.webp'
    receipt = CHECK/f'Matched-{code}.json'
    tmp = AUDIT/'Matched.next.webp'
    stamp = CHECK/'Matched.next.json'
    for item in (tmp, stamp, target, receipt):
        assert item.resolve() == item and not item.is_symlink()
    if receipt.exists():
        saved = read(receipt)
        assert saved['code'] == code and saved['file'] == target.name and digest(target) == saved['sha256']
        if saved['sources'] == sources and saved['rig'] == old['rig']:
            print('Current registered plate', code, flush=True)
            return
    else:
        assert not target.exists()
    assert not tmp.exists() and not stamp.exists()
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    assert all(not lib.is_missing for lib in bpy.data.libraries)
    scene = bpy.data.scenes[deck['scenes']['1']['name']]
    rig = aim(scene, job, True, 'OPTIX')
    assert rig == old['rig'], {k: (rig[k], old['rig'].get(k)) for k in rig if rig[k] != old['rig'].get(k)}
    render = scene.render
    render.image_settings.file_format = 'WEBP'
    render.image_settings.quality = 100
    render.image_settings.color_mode = 'RGB'
    render.filepath = str(tmp)
    print('Calibrated exposure', code, rig['width'], rig['height'], rig['samples'], flush=True)
    try:
        bpy.ops.render.render(write_still=True, scene=scene.name)
        assert digest(path) == sources['current'] and tmp.stat().st_size > 100000
        with tmp.open('rb') as f:
            assert f.read(16)[8:16] in (b'WEBPVP8L', b'WEBPVP8X', b'WEBPVP8 ')
        entry = dict(code=code, sources=sources, rig=rig, file=target.name, sha256=digest(tmp))
        stamp.write_text(json.dumps(entry, ensure_ascii=False, allow_nan=False), encoding='utf8')
        os.replace(tmp, target)
        os.replace(stamp, receipt)
        assert digest(target) == read(receipt)['sha256']
        print('Verified calibrated plate', code, target.stat().st_size, flush=True)
    finally:
        for item in (tmp, stamp):
            if item.is_file() and not item.is_symlink():
                item.unlink()


if __name__ == '__main__':
    assert __debug__ and ed.args[2:]
    for key in ed.args[2:]:
        capture(key)
