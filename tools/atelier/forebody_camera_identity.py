"""Verify the visible camera ID against the chosen driver or the photographed run.

The selected-driver colours follow the 2026 spotter's guide
https://www.motorsport.com/f1/news/mon-the-2026-formula-1-spotters-guide/10801164/
Course and Daylight deliberately use the reference session's finish instead.
No changes to mesh, shaders or photo files. Pixel counts are a colour test,
not an estimate of the physical dimensions or of the number of sensors.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import re

import numpy as np
from PIL import Image

from forebody_photo_marks import MARKS, SWAPS


# Chassis, gallery number, gallery ID, Course ID, first daylight ID. 1 = yellow.
CHASSIS = (
    ('W17', 63, 0, 0, 0), ('SF-26', 44, 1, 1, 1), ('MCL40', 1, 1, 0, 0),
    ('RB22', 3, 0, 0, 0), ('AMR26', 14, 1, 0, 1), ('A526', 43, 1, 1, 0),
    ('FW48', 55, 1, 1, 1), ('VCARB-03', 41, 0, 0, 1), ('VF-26', 31, 0, 0, 0),
    ('R26', 27, 0, 1, 1), ('MAC-26', 11, 0, 1, 0),
)
HERE = Path(__file__).resolve().parent
APP = HERE.parents[1] / 'Paddock'
TRACK = APP / 'Resources/Track'


def read(path):
    return json.loads(path.read_bytes())


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def shaders():
    hashes = {}
    for path in (HERE / 'track.glsl', APP / 'UI/Atelier.metal'):
        source = path.read_text(encoding='utf-8')
        block, = source.split('if(mat==29.){')[1:]
        condition, = re.findall(r'bool yellow\s*=\s*([^;]+);', block.split('return yellow?', 1)[0])
        teams = [int(s) for s in re.findall(r'team\s*==\s*(\d+)\.', condition)]
        assert teams == [i for i, row in enumerate(CHASSIS) if row[2]], (path, teams)
        hashes[path.name] = digest(path)
    return hashes


def project(rig, cell, ends):
    x, y, w, h = cell
    world = np.asarray(ends, float)[:, [0, 2, 1]] * [.001, -.001, .001]
    m = np.array(rig['camera']).reshape(4, 4)
    q = (world - m[:3, 3]) @ m[:3, :3]
    assert np.all(q[:, 2] < 0) and rig['type'] in ('PERSP', 'ORTHO')
    scale = 1. / rig['span'] if rig['type'] == 'ORTHO' else -rig['lens'] / (rig['sensor'] * q[:, 2:])
    uv = [w / 2, h / 2] + (q[:, :2] * scale - rig['shift']) * [w, -w]
    zoom = .001 * w * np.mean(scale)
    left, top = np.floor(uv.min(0) - [42 * zoom, 15 * zoom]).astype(int)
    right, bottom = np.ceil(uv.max(0) + [38 * zoom, 15 * zoom]).astype(int)
    return [x + max(0, left), y + max(0, top), x + min(w, right), y + min(h, bottom)]


def inspect(pic, rect, expected, key):
    rect = list(map(int, rect))
    crop = pic.crop(rect)
    r, g, b = np.asarray(crop.convert('RGB'), float).transpose((2, 0, 1))
    # Chrome and the highlight roll-off can add a large neutral component.
    # For the chartreuse stripe use the direction of the chroma, independent
    # of that offset, with a minimum absolute difference above blue. This
    # rejects cyan bodywork and the orange, green and red sponsor patches.
    green_delta = g - b
    red_delta = r - b
    area = ((r > 95) & (g > 110) & (green_delta > 45) & (red_delta > 28) &
            (red_delta > .53*green_delta) & (red_delta < 1.21*green_delta))
    fraction = float(area.mean())
    assert area.size > 800 and (fraction > .06 if expected else fraction < .009), (key, expected, fraction)
    return dict(box=rect, yellow=bool(expected), fraction=round(fraction, 5))

def photographed(pic, cell, code, key):
    """Independent reference patches. Never translate the fitted camera to centre them."""
    x, y, w, h = cell
    assert (w, h) == (1380, 920)
    u, v, yellow = MARKS[code][int(key == 'Alternate')]
    box = [x+u-21, y+v-8, x+u+21, y+v+8]
    pixels = np.asarray(pic.crop(box).convert('RGB'), dtype=float)
    r, g, b = pixels.transpose(2, 0, 1)
    fraction = ((r > 95) & (g > 110) & (g > r*.8) & (b < g*.69) & (b < r*.65)).mean()
    dark = (pixels.max(axis=2) < 120).mean()
    if yellow:
        assert fraction > .40, (code, key, fraction)
    else:
        assert fraction < .01 and dark > .45, (code, key, fraction, dark)
    return dict(box=box, yellow=bool(yellow), fraction=round(float(fraction), 5),
                dark=round(float(dark), 5))


def run(root, final=False):
    for expect, colors in [(False, ((83, 217, 205), (244, 117, 10), (12, 215, 22),
                                    (235, 10, 13), (226, 224, 207), (17, 17, 21))),
                           (True, ((207, 229, 165), (180, 223, 9), (167, 170, 12)))]:
        for rgb in colors:
            card = Image.new('RGB', (40, 32), rgb)
            inspect(card, (0, 0, 40, 32), expect, ('swatch', rgb))
    check = root / 'checks'
    folder = root / 'audit'
    survey = read(check / 'InstalledHeads.json')
    cameras = {h['code']: h['surface'] for h in survey['cars']}
    if final:
        assert digest(TRACK / 'Atelier.mesh') == survey['mesh']
    grid = read(TRACK / 'Atelier.json')
    assert len(CHASSIS) == len(grid) == len(cameras) == 11
    report = dict(mesh=survey['mesh'], shader=shaders(), author=digest(Path(__file__)), cars={},
                  marks=digest(HERE/'forebody_photo_marks.py'), exposure=digest(HERE/'forebody_identity_exposure.py'))
    assert tuple(MARKS) == tuple(row[0] for row in CHASSIS)
    for car, (code, number, main, side, test) in zip(grid, CHASSIS):
        assert car['code'].replace(' ', '-') == code and int(car['number']) == number
        data = dict(number=number, span=cameras[code]['span'], windows=len(cameras[code]['windows']))
        ends = cameras[code]['ends']
        for study, views in [('Elevation', ('Side',)), ('RoofStudy', ('Primary', 'Alternate'))]:
            info = read(check / (code + '-' + study + '.json'))
            if study == 'Elevation':
                data['model'] = info['sources']['current']
            else:
                assert info['sources']['current'] == data['model']
            chart = folder / info['file']
            assert digest(chart) == info['sha256']
            data[study] = info['sha256']
            with Image.open(chart) as picture:
                for key in views:
                    if key == 'Side':
                        rig, cell, expected = info['rig'], info['cells'][2], side
                    else:
                        photo = photographed(picture, info['cells'][key+'Photo'], code, key)
                        data[key+'Photo'] = photo
                        expected = photo['yellow']
                        if key == 'Primary':
                            assert expected == bool(test)
                        elif code in SWAPS:
                            stamp = info['sources']['daylightID']
                            assert stamp == dict(author=report['exposure'], marks=report['marks'],
                                                 yellow=[test, int(expected)])
                            for item in info['shots'][key]['frames']:
                                faces = item['assignment']
                                assert faces['shade'] == int(expected) and faces['endDiscs'] == 76
                                assert min(faces['untouched']) >= 480 and faces['bar'] > 500
                        rig, cell = info['shots'][key]['rig'], info['cells'][key + '1']
                    data[key] = inspect(picture, project(rig, cell, ends), expected, (code, key))
        if final:
            name = code + '-front.jpg'
            plate = TRACK / 'Stills' / name
            item = read(check / (code + '-portable.json'))[name]
            assert item['mobile'] == digest(plate)
            data['plate'] = item['mobile']
            with Image.open(plate) as img:
                # Locked front-camera portraits have a neutral sky above
                # the head and a centred horizontal bar. Exclude the halo.
                assert img.size == (1920, 1200)
                data['Driver'] = inspect(img, (846, 91, 1074, 177), main, (code, 'front'))
        report['cars'][code] = data
        print(code, number, ' '.join(key + '=' + str(data[key]['fraction']) for key in
                                    ('Side', 'Primary', 'Alternate', 'Driver') if key in data))
    return report


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('latest', type=Path)
    parser.add_argument('--final', action='store_true')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    assert __debug__ and (args.final or not args.check)
    result = run(args.latest, args.final)
    if args.final:
        target = args.latest / 'checks/CameraIdentity.json'
        if args.check:
            assert read(target) == result
        else:
            temp = target.with_suffix('.pending')
            assert not temp.exists() and not temp.is_symlink() and not target.is_symlink()
            temp.write_text(json.dumps(result, indent=1, allow_nan=False), encoding='utf-8')
            temp.replace(target)
