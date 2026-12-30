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
    name = code+'-KeylineStudy' if high else ('KeylineTest' if code=='VF-26' else 'IndigoTest')
    target = work/'audit'/(name+'.webp')
    receipt = work/'checks'/(name+'.json')
    original = get(receipt) if receipt.exists() else None
    if original:
        assert original['file'] == target.name and original['sha256'] == sha(target)
    assert sources['chart'] == sha(Path(__file__)) and (not high or sources['current'])
    assert code in ('VF-26','RB22')
    haas = code=='VF-26'
    first = 'Bahrain' if haas else 'Japan'
    width = 1440 if high else 832
    height = width//2
    size = (width, height)
    frames, details = {}, {}
    tiles, changed = {}, {}
    assert set(shots) == {'Side','Reverse',first}
    for key, shot in shots.items():
        rig = shot['rig']
        assert [rig['width'], rig['height']] == list(size)
        assert len(shot['frames']) == 2
        tiles[key] = []
        for n, info in enumerate(shot['frames']):
            png = proof/info['file']
            assert png.name == f'Keyline-{key}-{n}.png' and png.parent == proof
            meta = png.with_suffix('.json')
            assert sha(meta) == info['receipt'] and sha(png) == info['sha256']
            identity = get(meta)['signature']
            assert identity['source'] == sources and identity['rig'] == rig and identity['key'] == key
            assert identity['content'] == shot['setup']
            assert identity['side'] == n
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
    pad, gap, bar, top, foot = 32, 18, 70, 166, 92
    sheet = Image.new('RGB', (width*3+2*(gap+pad), top+(height+bar)*3+foot), INK)
    draw = ImageDraw.Draw(sheet)
    accent = SWATCH[code]
    title = '后视镜支架与进气口上沿' if haas else '侧箱菱纹与肩部字标'
    note = ('白漆沿镜座向上延伸，横向翼片保留碳纤维。对照鼻背和进气口的红白边界，各组内只改变涂装。' if haas else
            '上沿的两组深蓝菱纹沿肩线展开。侧面看白字与大标之间的距离，再看俯拍中的落点和背光时的对比。')
    draw.text((pad, 55), code+'    '+title, font=style(49,'bold'), fill=LIGHT, anchor='lm')
    draw.text((sheet.width-pad, 55), code+'    /    01  ·  02  ·  03', font=style(33,'mono'), fill=accent, anchor='rm')
    draw.text((pad, 121), note,
              font=style(32), fill=GREY, anchor='lm')
    cells = {key: [] for key in shots}

    def place(col, row, view, title, frame, focus):
        x, y = pad+col*(width+gap), top+row*(height+bar)
        draw.line((x, y, x+width, y), fill='#373d44', width=2)
        draw.text((x, y+bar//2), title, font=style(32,'bold'), fill=accent if focus else GREY, anchor='lm')
        box = [x,y+bar,x+width,y+bar+height]
        cells[view].append(box)
        sheet.paste(frame,box)

    for j, (key, label) in enumerate(((first,'斜前方' if haas else '俯视'), ('Side','侧面'), ('Reverse','另一侧' if haas else '斜侧面'))):
        setup = shots[key]['setup']
        src = work.parent/'shared'/'reference'/setup['file']
        assert sha(src) == setup['sha256']
        with Image.open(src) as pic:
            crop = pic.crop(setup['rect']).convert('RGB')
            assert crop.width == 2*crop.height
            tile = crop.resize(size, Image.Resampling.LANCZOS)
        for i, (part, frame) in enumerate(zip(('实拍','原版','精修'),[tile]+tiles[key],strict=True)):
            place(i, j, key, label+'    /    '+part, frame, i == 2)
    draw.text((pad, sheet.height-47), '各组内保留原有车身、机位和照明。反射与投影随漆层变化，各机位使用同一套车身坐标。',
              fill=GREY, font=style(28), anchor='lm')
    result = dict(code=code, file=target.name, sources=sources, shots=shots, changedPixels8=changed,
                  dimensions=list(sheet.size), cells=cells)
    result['sha256'] = publish(target, sheet, None if not original else original['sha256'])
    write_json(receipt, result)
    assert get(receipt) == result and sha(target) == result['sha256']
    assert all(not f.is_symlink() and f.parent == proof and f.suffix == '.json'
               and sha(f) == h for f,h in details.items())
    remove_sources(proof, frames)
    for f in details:
        f.unlink()
    print('Keyline plate', code, changed, flush=True)


if __name__ == '__main__':
    root, directory = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and root.name == 'Forebody'
    assert directory == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root, directory, json.loads(sys.stdin.buffer.read()))
