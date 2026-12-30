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
    name = code+'-Datum' if high else 'DatumTest'
    target = work/'audit'/(name+'.webp')
    receipt = work/'checks'/(name+'.json')
    original = get(receipt) if receipt.exists() else None
    if original:
        assert original['file'] == target.name and original['sha256'] == sha(target)
    assert sources['chart'] == sha(Path(__file__)) and (not high or sources['current'])
    note = root/'Checks'/(code+'-Datum.json')
    assert sha(note) == sources['checks']
    solid = get(note)
    assert sha(root/solid['file']) == solid['sha256'] == sources['step']
    width = 1800 if high else 812
    height = width//2
    size = (width, height)
    frames, details = {}, {}
    tiles, changed = {}, {}
    cameras = ('Ridge', 'Arch', 'RidgeJP', 'ArchJP')
    assert set(shots) == set(cameras) | {start+kind for start in ('Nose','Arc') for kind in ('Foot','Zebra','Wire')}
    for key, shot in shots.items():
        rig = shot['rig']
        assert [rig['width'], rig['height']] == list(size)
        if key not in cameras:
            base = 'NoseFoot' if key.startswith('Nose') else 'ArcFoot'
            assert rig['camera'] == shots[base]['rig']['camera']
            assert rig['span'] == shots[base]['rig']['span']
            assert shot['setup'] == shots[base]['setup']
        assert len(shot['frames']) == (1 if key.endswith('Wire') else 2)
        tiles[key] = []
        for n, info in enumerate(shot['frames']):
            png = proof/info['file']
            assert png.name == f'Datum-{key}-{1 if key.endswith("Wire") else n}.png' and png.parent == proof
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
            assert roi.width > 500 if key.endswith('JP') else 260 <= roi.width <= 280
            return roi.resize(size, Image.Resampling.LANCZOS)

    accent = SWATCH[code]
    survey = get(work/'checks'/'DatumSurvey.json')
    japan = survey['oblique']['views'][0]
    assert sha(work/'checks'/'DatumSurvey.json') == sources['oblique']

    def metric(key):
        if key.endswith('JP'):
            field = 'nose' if key == 'RidgeJP' else 'halo'
            return [japan[when][field]['mae'] for when in ('before', 'after')]
        field = 'crest' if key == 'Ridge' else 'top'
        return [survey[when]['groups'][field]['mae'] for when in ('before', 'after')]

    rows, labels = [], []
    for key, subtitle in zip(cameras, ('巴林   /   鼻背', '巴林   /   Halo 上沿',
                                       '铃鹿   /   鼻背', '铃鹿   /   Halo 上沿'), strict=True):
        a, b = metric(key)
        assert b < a
        rows.append((reference(key), *tiles[key]))
        labels.append(('实拍   ·   '+subtitle, f'精修前   ·   {a:.2f} px', f'精修后   ·   {b:.2f} px'))

    def sections():
        chart = Image.new('RGB', (1800,900), '#181d22')
        draw = ImageDraw.Draw(chart)
        samples = solid['items'][0]['sections']
        for key, color in (('old', '#929ca8'), ('new', accent)):
            path = [(122+r['setback']*1.19, 786-r[key]*1.86) for r in samples]
            draw.line(path, fill=color, width=8, joint='curve')
            for x, y in path:
                draw.ellipse((x-8,y-8,x+8,y+8), color)
        for x in (0,300,600,900,1200):
            draw.text((122+x*1.19,840), str(x), font=style(34,'mono'), fill=GREY, anchor='mm')
        for y in (0,100,200,300):
            draw.text((92,786-1.86*y), str(y), font=style(32,'mono'), fill=GREY, anchor='rm')
        draw.text((122,66), '截面高度  /  mm', font=style(42,'bold'), fill=LIGHT, anchor='lm')
        draw.text((1736,840), '距鼻尖', font=style(36), fill=GREY, anchor='rm')
        draw.text((125,167), '原截面', font=style(40), fill='#929ca8', anchor='lm')
        draw.text((340,167), '精修截面', font=style(40), fill=accent, anchor='lm')
        return chart.resize(size, Image.Resampling.LANCZOS)

    rows.extend([(*tiles['NoseWire'], *tiles['NoseFoot']),
                 (sections(), *tiles['NoseZebra']),
                 (*tiles['ArcWire'], *tiles['ArcFoot']),
                 (reference('Arch'), *tiles['ArcZebra'])])
    labels.extend([('鼻锥   ·   精修网格', '鼻锥   ·   原装配白模', '鼻锥   ·   精修白模'),
                   ('鼻背   ·   24 个模型截面', '鼻背   ·   原反射条纹', '鼻背   ·   精修反射条纹'),
                   ('Halo   ·   精修网格', '支柱与基座   ·   原白模', '支柱与基座   ·   精修白模'),
                   ('实拍   ·   内弧与前支柱', 'Halo   ·   原反射条纹', 'Halo   ·   精修反射条纹')])
    gap, pad, top, row, bottom = 16, 48, 135, 96, 105
    sheet = Image.new('RGB', (pad*2+width*3+gap*2, top+(height+row)*len(rows)+bottom), INK)
    draw = ImageDraw.Draw(sheet)
    right = sheet.width-pad
    draw.text((pad, 62), code+'    /    鼻锥与 Halo    ·    双视角复核', font=style(49, 'bold'), fill=LIGHT, anchor='lm')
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
    caption = '数字为指定轮廓采样点的平均绝对偏差，按各自照片原始像素计算。同一行渲染采用相同机位和灯光。'
    draw.text((pad, sheet.height-52), caption, font=style(30), fill=GREY, anchor='lm')
    draw.text((right, sheet.height-52), '侧面按前后轮心定位   /   斜前视角独立标定', font=style(32,'bold'),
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
    print('Datum plate', code, changed, flush=True)


if __name__ == '__main__':
    root, directory = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and root.name == 'Forebody'
    assert directory == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root, directory, json.loads(sys.stdin.buffer.read()))
