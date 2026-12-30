"""Compose the calibrated contact sheet; no resculpt, relight or photo paintover."""
import sys
import os
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from forebody_joint_plate import (sha, get, style, write_json, publish, remove_sources,
                                  SWATCH, LIGHT, GREY, INK)


def compose(root, work, content):
    proof = work/'profile'
    sources, shots = content['sources'], content['shots']
    code = sources['code']
    high = sources['quality'] == 'print'
    name = code+'-BridgeStudy' if high else 'BridgeTest'
    target = work/'audit'/(name+'.webp')
    receipt = work/'checks'/(name+'.json')
    original = get(receipt) if receipt.exists() else None
    if original:
        assert original['file'] == target.name and original['sha256'] == sha(target)
    assert sources['chart'] == sha(Path(__file__)) and (not high or sources['current'])
    note = root/'Checks'/(code+'-Bridge.json')
    assert sha(note) == sources['checks']
    solid = get(note)
    assert sha(root/solid['file']) == solid['sha256'] == sources['step']
    width = 1800 if high else 812
    height = width//2
    size = (width, height)
    frames, details = {}, {}
    tiles, changed = {}, {}
    cameras = ('Ridge', 'RidgeJP')
    assert set(shots) == set(cameras) | {start+kind for start in ('Nose','Wing') for kind in ('Foot','Zebra','Wire')}
    for key, shot in shots.items():
        rig = shot['rig']
        assert [rig['width'], rig['height']] == list(size)
        if key not in cameras:
            base = 'NoseFoot' if key.startswith('Nose') else 'WingFoot'
            assert rig['camera'] == shots[base]['rig']['camera']
            assert rig['span'] == shots[base]['rig']['span']
            assert shot['setup'] == shots[base]['setup']
        assert len(shot['frames']) == (1 if key.endswith('Wire') else 2)
        tiles[key] = []
        for n, info in enumerate(shot['frames']):
            png = proof/info['file']
            assert png.name == f'Bridge-{key}-{1 if key.endswith("Wire") else n}.png' and png.parent == proof
            meta = png.with_suffix('.json')
            assert sha(meta) == info['receipt'] and sha(png) == info['sha256']
            identity = get(meta)['signature']
            assert identity['source'] == sources and identity['rig'] == rig and identity['key'] == key
            assert identity['content'] == shot['setup']
            assert identity['side'] == (1 if key.endswith('Wire') else n)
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
            assert roi.width > 500 if key.endswith('JP') else roi.width == 152
            return roi.resize(size, Image.Resampling.LANCZOS)

    accent = SWATCH[code]
    def reading(key):
        return solid['photo']['angle' if key.endswith('JP') else 'side']

    def metric(key):
        item = reading(key)
        a = [item[when]['mae'][-1] for when in ('before', 'after')]
        assert a[1] < a[0]
        return a

    rows, labels = [], []
    for key, title in zip(cameras, ('巴林   /   主翼下缘', '铃鹿   /   主翼上缘'), strict=True):
        a, b = metric(key)
        rows.append((reference(key), *tiles[key]))
        labels.append(('实拍   ·   '+title, f'原装配   ·   {a:.2f} px', f'精修   ·   {b:.2f} px'))

    def curve(key):
        info = reading(key)
        chart = Image.new('RGB', (1800, 900), '#181d22')
        draw = ImageDraw.Draw(chart)
        cap = 10 if key == 'Ridge' else 50
        x = np.asarray(info['columns'])
        col = 170+(x-x.min())*1490/np.ptp(x)
        for step in (0, cap//2, cap):
            y = 748-460*step/cap
            draw.line((163, y, 1670, y), '#424952', width=2)
            draw.text((118, y), str(step), font=style(42,'mono'), fill=GREY, anchor='rm')
        for stage, color in (('before', '#a4afbb'), ('after', accent)):
            d = abs(np.asarray(info[stage]['delta'])[:, -1])
            assert d.max() < cap
            path = list(zip(col, 748-460*d/cap, strict=True))
            draw.line(path, fill=color, width=8, joint='curve')
            for a, b in path:
                draw.ellipse((a-10,b-10,a+10,b+10), color)
        draw.text((104, 76), '轮廓绝对偏差   /   px', font=style(50, 'bold'), fill=LIGHT, anchor='lm')
        draw.text((118, 180), '原装配', font=style(44), fill='#a4afbb', anchor='lm')
        draw.text((375, 180), '精修', font=style(44), fill=accent, anchor='lm')
        for i in range(0, len(x), 3):
            draw.text((col[i], 815), str(int(x[i])), font=style(39,'mono'), fill=GREY, anchor='mm')
        draw.text((1670, 76), '原图横坐标', font=style(38), fill=GREY, anchor='rm')
        return chart.resize(size, Image.Resampling.LANCZOS)

    rows.extend([(*tiles['NoseWire'], *tiles['NoseFoot']),
                 (curve('Ridge'), *tiles['NoseZebra']),
                 (*tiles['WingWire'], *tiles['WingFoot']),
                 (curve('RidgeJP'), *tiles['WingZebra'])])
    labels.extend([('支座   ·   精修网格', '支座   ·   原白模', '支座   ·   精修白模'),
                   ('巴林   ·   下缘 13 点', '支座   ·   原反射条纹', '支座   ·   精修反射条纹'),
                   ('主翼   ·   精修网格', '主翼   ·   原白模', '主翼   ·   精修白模'),
                   ('铃鹿   ·   上缘 13 点', '主翼   ·   原反射条纹', '主翼   ·   精修反射条纹')])
    gap, pad, top, row, bottom = 16, 48, 135, 96, 105
    sheet = Image.new('RGB', (pad*2+width*3+gap*2, top+(height+row)*len(rows)+bottom), INK)
    draw = ImageDraw.Draw(sheet)
    right = sheet.width-pad
    draw.text((pad, 62), code+'    /    鼻锥下方的通道与主翼', font=style(49, 'bold'), fill=LIGHT, anchor='lm')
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
    caption = '数字为主翼单件轮廓与各自实拍的平均绝对偏差。白模拆去外侧端板，便于查看支座。'
    draw.text((pad, sheet.height-52), caption, font=style(30), fill=GREY, anchor='lm')
    draw.text((right, sheet.height-52), f"襟翼行程 {solid['validation']['flap']['samples']} 个位置   /   支座最小间隙 {solid['validation']['flap']['minimumMM']:.2f} mm", font=style(32,'bold'),
              fill=accent, anchor='rm')
    result = dict(code=code, file=target.name, sources=sources, shots=shots, changedPixels8=changed,
                  dimensions=list(sheet.size), cells=cells, measurements={k: metric(k) for k in cameras})
    result['sha256'] = publish(target, sheet, None if not original else original['sha256'])
    write_json(receipt, result)
    assert get(receipt) == result and sha(target) == result['sha256']
    assert all(not f.is_symlink() and f.parent == proof and f.suffix == '.json'
               and sha(f) == h for f,h in details.items())
    remove_sources(proof, frames)
    for f in details:
        f.unlink()
    print('Bridge plate', code, changed, flush=True)


if __name__ == '__main__':
    root, directory = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and root.name == 'Forebody'
    assert directory == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root, directory, json.loads(sys.stdin.buffer.read()))
