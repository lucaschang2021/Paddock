"""W17. Inspect three registered views without camera-specific paint."""
from pathlib import Path
import json
import os
import subprocess
import sys
import bpy
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forebody_silver_pass as fit
from forebody_silver_pass import ed, surface_deck
from forebody_fairing_camera import record, inspection, VIEWS, stripe, wire, material
from forebody_surface import digest, read, work, root, show

BOARD = HERE/'forebody_silver_chart.py'
PROOF = work/'profile'


from forebody_fairing_camera import lens
from forebody_elevation_camera import registered
from w17_pose import TOP, TOP_HEIGHT

CODE = 'W17'
CHECK = work/'checks'
REF = work.parent/'shared'/'reference'
CROPS = {'Side': (204, 26, 530, 189),
         'Reverse': (1870, 584, 2570, 934), 'Crown': (628, 210, 1196, 494)}


def point(key, width, high, secondary, shot):
    sc = bpy.data.scenes[ed.title(CODE, list(CROPS).index(key)+1)]
    show(sc)
    box = CROPS[key]
    if key == 'Side':
        photo, job = registered(CODE)
        _, camera, _, name, offset = job
        measure = ('under', camera, box, name, offset)
        origin = photo['sha256']
    elif key == 'Reverse':
        t = np.array(secondary['lens'], float)
        t[4:] *= secondary['size'][0]/secondary['width']
        name, offset = secondary['file'], (0, 0)
        measure = ('reverse', t, box, name, offset)
        origin = secondary['sha256']
    else:
        # Reuse the original pose registration for the user's cockpit plate.
        import math
        x, z, angle, span = TOP
        frame = np.array([[1., 0., 0.], [0., -math.sin(angle), math.cos(angle)]])
        k = 1.2/span
        origin_px = np.array([600.,375.])-frame @ np.array([x,TOP_HEIGHT,z])*1000.*k
        back = np.array([0.,math.cos(angle),math.sin(angle)])
        name, offset = shot.name, (0, 0)
        measure = ('under', (frame*k, origin_px, back, k), box, name, offset)
        origin = read(root.parent/'Track/Checks/W17-Registration.json')['cockpit']['referenceSHA256']
    assert digest(shot if key == 'Crown' else REF/name) == origin
    lens.camera(sc, measure, width)
    sc.cycles.samples = 104 if high else 10
    sc.cycles.seed = 662
    sc.cycles.use_denoising = True
    sc.cycles.use_adaptive_sampling = high
    sc.cycles.max_bounces = 5
    return sc, dict(file=name, sha256=origin, rect=[a+b for a,b in zip(box,offset*2,strict=True)])


def expose(side, source, shots, device, secondary, shot):
    code = CODE
    high = source['quality'] == 'print'
    width = 1620 if high else 832
    for key in CROPS:
        sc, extras = point(key, width, high, secondary, shot)
        settings = record(sc, device)
        if key not in shots:
            shots[key] = dict(rig=settings, setup=extras, frames=[])
        view = shots[key]
        assert settings == view['rig'] and extras == view['setup'], (code, key, settings, view['rig'])
        assert settings['width'] == 2*settings['height'] == width
        frame = PROOF/f'Silver-{key}-{side}.png'
        note = frame.with_suffix('.json')
        assert all(p.resolve() == p and not p.is_symlink() for p in (frame, note))
        signature = dict(code=code, source=source, rig=settings, side=side, key=key, content=extras)
        if frame.is_file():
            assert note.is_file() and read(note)['sha256'] == digest(frame)
        if not frame.exists() or read(note)['signature'] != signature:
            print('Inspect', code, key, side, width, settings['samples'], flush=True)
            sc.render.filepath = str(frame)
            bpy.ops.render.render(write_still=True, scene=sc.name)
            assert frame.stat().st_size > 3000, (code, key, 'blank')
            with note.open('w', encoding='utf8') as fp:
                json.dump(dict(signature=signature, sha256=digest(frame)), fp, allow_nan=False)
        view['frames'].append(dict(file=frame.name, sha256=digest(frame), receipt=digest(note)))


def evaluate(quality, device, shot):
    path = ed.path(CODE)
    doc = surface_deck(root, CODE)
    installed = 'silver' in doc
    if quality == 'print':
        assert installed
    note = work/'checks'/('W17-SilverStudy.json' if quality == 'print' else 'SilverTest.json')
    original = fit.prior(path) if installed else path
    base = doc['silver']['parent'] if installed else doc['sha256']
    assert digest(original) == base
    secondary = read(CHECK/'Secondary.json')['cars'][CODE]
    source = dict(code=CODE, quality=quality, parent=base, current=doc['sha256'] if installed else None,
                  tool=digest(Path(__file__)), chart=digest(BOARD), paint=fit.fit.identity(),
                  mantle=digest(root/'W17-Mantle.step'), authors=fit.authors(),
                  lens=digest(HERE/'forebody_tip_lens.py'), pose=digest(HERE/'w17_pose.py'),
                  trace=digest(CHECK/'WheelTrace.json'), reference=digest(shot),
                  wheel=digest(CHECK/'WheelCamera.json'), reverse=secondary['lens'])
    if note.exists():
        result = read(note)
        if result['sources'] == source:
            assert result['sha256'] == digest(work/'audit'/result['file'])
            return
    shots = {}
    link = root/'.W17-Silver.link.blend'
    assert not link.exists() and not link.is_symlink() and link.resolve() == link
    try:
        if installed:
            os.link(original, link)
        for side in (0, 1):
            fit.open_scene(link if installed and not side else path)
            assert not any(lib.is_missing for lib in bpy.data.libraries)
            if side:
                if not installed:
                    fit.prepare(CODE,doc)
                for n in range(1,5):
                    scene = bpy.data.scenes[ed.title(CODE, n)]
                    show(scene)
                    result = fit.fit.check(scene,CODE)
                    assert result == {'Cover':1,'Shoulder':2}, (n, result)
            expose(side, source, shots, device, secondary, shot)
    finally:
        if installed and link.is_file() and not link.is_symlink() and link.samefile(original):
            link.unlink()
    assert digest(original) == base and digest(path) == doc['sha256']
    payload = dict(sources=source, shots=shots)
    subprocess.run([os.environ['ATELIER_FIT_PY'], '-B', str(BOARD), str(root), str(work), str(shot)],
                   input=json.dumps(payload, allow_nan=False).encode('utf8'),
                   check=True, cwd=HERE.parents[1])
    assert read(note)['sources'] == source


if __name__ == '__main__':
    mode, engine, reference = ed.args[2:]
    assert __debug__ and mode in ('test', 'print') and engine in ('CPU','OPTIX')
    evaluate(mode, engine, Path(reference).resolve())
