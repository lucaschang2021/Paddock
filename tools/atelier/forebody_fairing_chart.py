"""Compose the calibrated contact sheet; no resculpt, relight or photo paintover."""
import sys
import os
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from forebody_joint_plate import (sha, get, style, write_json, publish, remove_sources,
                                  SWATCH, LIGHT, GREY, INK)


def plot(profile, color, size):
    """Relative tangent plane rotation along the exact intersection."""
    image = Image.new('RGB', (1800, 900), '#1a1e23')
    pen = ImageDraw.Draw(image)
    a = np.asarray(profile['before'])
    b = np.asarray(profile['after'])
    assert a.shape == b.shape == (49, 4)
    assert np.array_equal(a[:, 0], b[:, 0]) and np.all(a[:, 3] > b[:, 3])
    limit = max(30, int(np.ceil(a[:, 3].max()/10))*10)
    pen.text((88, 89), '两曲面的法线夹角', font=style(51, 'bold'), fill=LIGHT, anchor='lm')
    pen.text((1712, 89), '49   /   0.25 mm', font=style(40, 'mono'), fill=GREY, anchor='rm')
    x = lambda z: 194+(z+6.)*122.
    y = lambda deg: 678.-deg*460./limit
    for tick in range(0, limit+1, 10):
        pen.line((x(-6), y(tick), x(6), y(tick)), fill='#3f4953', width=2)
        pen.text((x(-6)-36, y(tick)), str(tick)+'°', font=style(36, 'mono'), fill=GREY, anchor='rm')
    for tick in (-6, -4, -2, 0, 2, 4, 6):
        pen.line((x(tick), y(0), x(tick), y(limit)), '#65717b' if not tick else '#30373f', 2)
        pen.text((x(tick), 723), str(tick), font=style(37, 'mono'), fill=GREY, anchor='mm')
    for j, (series, ink, name) in enumerate(((a, '#c1c7cd', '原件'), (b, color, '精修'))):
        pts = [(x(u), y(deg)) for u, _, _, deg in series]
        pen.line(pts, fill=ink, width=8, joint='curve')
        px, py = pts[24]
        pen.ellipse((px-12, py-12, px+12, py+12), fill=ink)
        left = 88+j*450
        pen.line((left, 817, left+68, 817), ink, 8)
        pen.text((left+96, 817), f'{name}  {series[24, 3]:.2f}°', font=style(41), fill=ink, anchor='lm')
    pen.text((1712, 817), '距车身中面  /  mm', font=style(38), fill=GREY, anchor='rm')
    return image if image.size == size else image.resize(size, Image.Resampling.LANCZOS)


def compose(root, work, content):
    proof = work/'profile'
    sources, shots = content['sources'], content['shots']
    code = sources['code']
    high = sources['quality'] == 'print'
    name = code+'-Fairing' if high else 'FairingTest'
    target = work/'audit'/(name+'.webp')
    receipt = work/'checks'/(name+'.json')
    original = get(receipt) if receipt.exists() else None
    if original:
        assert original['file'] == target.name and original['sha256'] == sha(target)
    assert sources['chart'] == sha(Path(__file__)) and (not high or sources['current'])
    note = root/'Checks'/(code+'-Fairing.json')
    assert sha(note) == sources['checks']
    solid = get(note)
    assert sha(root/solid['file']) == solid['sha256'] == sources['step']
    width = 1800 if high else 812
    height = width//2
    size = (width, height)
    frames, details = {}, {}
    tiles, changed = {}, {}
    assert set(shots) == {'Foot', 'Track', 'Oblique', 'Zebra', 'Wire'}
    for key, shot in shots.items():
        rig = shot['rig']
        assert [rig['width'], rig['height']] == list(size)
        if key not in ('Track', 'Oblique'):
            assert rig['camera'] == shots['Foot']['rig']['camera']
            assert rig['span'] == shots['Foot']['rig']['span']
            assert shot['setup'] == shots['Foot']['setup']
        assert len(shot['frames']) == (1 if key == 'Wire' else 2)
        tiles[key] = []
        for n, info in enumerate(shot['frames']):
            png = proof/info['file']
            assert png.name == f'Fairing-{key}-{1 if key == "Wire" else n}.png' and png.parent == proof
            meta = png.with_suffix('.json')
            assert sha(meta) == info['receipt'] and sha(png) == info['sha256']
            identity = get(meta)['signature']
            assert identity['source'] == sources and identity['rig'] == rig and identity['key'] == key
            assert identity['content'] == shot['setup']
            assert identity['side'] == (1 if key == 'Wire' else n)
            frames[png.name] = info['sha256']
            details[meta] = info['receipt']
            with Image.open(png) as pic:
                assert pic.size == size and pic.mode == 'RGB'
                pixels = np.asarray(pic)
                assert pixels.std() > 7
                tiles[key].append(pic.copy())
        if len(tiles[key]) == 2:
            a, b = [np.asarray(p, dtype='i2') for p in tiles[key]]
            mask = abs(a-b).max(axis=2) >= 8
            changed[key] = int(mask.sum())
            assert changed[key] > 10, (code, key, changed[key])
    def reference(key):
        setup = shots[key]['setup']
        photo = work.parent/'shared'/'reference'/setup['file']
        assert sha(photo) == setup['sha256']
        with Image.open(photo) as src:
            x0, y0, x1, y1 = setup['rect']
            assert 0 <= x0 < x1 <= src.width and 0 <= y0 < y1 <= src.height
            roi = src.crop(setup['rect']).convert('RGB')
            assert roi.width == 2*roi.height
            assert roi.size == (140, 70) if key == 'Track' else roi.height > 350
            return roi.resize(size, Image.Resampling.LANCZOS)

    accent = SWATCH[code]
    graph = plot(solid['profile'], accent, size)
    rows = ((reference('Track'), *tiles['Track']), (reference('Oblique'), *tiles['Oblique']),
            (*tiles['Wire'], *tiles['Foot']), (graph, *tiles['Zebra']))
    labels = (('实拍  ·  侧视原图局部', '原件  ·  赛道光', '精修  ·  赛道光'),
              ('实拍  ·  斜前原图局部', '原件  ·  斜前视角', '精修  ·  斜前视角'),
              ('精修  ·  实际三角网格', '原件  ·  装配白模', '精修  ·  装配白模'),
              ('顶部交线  ·  中面两侧各 6 mm', '原件  ·  反射条纹', '精修  ·  反射条纹'))
    gap, pad, top, row, bottom = 16, 48, 135, 96, 105
    sheet = Image.new('RGB', (pad*2+width*3+gap*2, top+(height+row)*len(rows)+bottom), INK)
    draw = ImageDraw.Draw(sheet)
    right = sheet.width-pad
    draw.text((pad, 62), code+'    /    Halo 前支柱与整流罩', font=style(49, 'bold'), fill=LIGHT, anchor='lm')
    draw.text((right, 63), 'PADDOCK    /    ATELIER     2026', font=style(32, 'mono'), fill=accent, anchor='rm')
    draw.line((pad, 122, right, 122), '#525963', 2)
    cells = []
    for i, group in enumerate(rows):
        y = top+row+i*(height+row)
        band = []
        for j, im in enumerate(group):
            x = pad+(width+gap)*j
            color = LIGHT if j != 2 else accent
            draw.text((x, y-49), labels[i][j], font=style(37, 'bold'), fill=color, anchor='lm')
            sheet.paste(im, (x,y))
            band.append([x, y, width, height])
        cells.append(band)
    mean = solid['profile']['meanDegrees']
    flank = solid['profile']['side']['meanDegrees']
    caption = ('首行左图为 140 × 70 像素的实拍局部。前后同机位、同光照。夹角为模型测量值。')
    draw.text((pad, sheet.height-52), caption, font=style(28), fill=GREY, anchor='lm')
    draw.text((right, sheet.height-52), (f'顶部 49 点均值    {mean[0]:.2f}° → {mean[1]:.2f}°'
                                        f'       侧面 50 点均值    {flank[0]:.2f}° → {flank[1]:.2f}°'),
              font=style(29, 'bold'), fill=accent, anchor='rm')
    result = dict(code=code, file=target.name, sources=sources, shots=shots, changedPixels8=changed,
                  dimensions=list(sheet.size), cells=cells, mean=mean, side=flank, centre=solid['profile']['centreDegrees'])
    result['sha256'] = publish(target, sheet, None if not original else original['sha256'])
    write_json(receipt, result)
    assert get(receipt) == result and sha(target) == result['sha256']
    assert all(not f.is_symlink() and f.parent == proof and f.suffix == '.json'
               and sha(f) == h for f,h in details.items())
    remove_sources(proof, frames)
    for f in details:
        f.unlink()
    print('Fairing plate', code, changed, flush=True)


if __name__ == '__main__':
    root, directory = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and root.name == 'Forebody'
    assert directory == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root, directory, json.loads(sys.stdin.buffer.read()))
