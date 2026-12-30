"""Compose the calibrated contact sheet; no resculpt, relight or photo paintover."""
import sys
import os
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from forebody_joint_plate import (sha, get, style, write_json, publish, remove_sources,
                                  SWATCH, LIGHT, GREY, INK)


def compose(root, work, shot_photo, content):
    proof = work/'profile'
    sources, shots = content['sources'], content['shots']
    code = sources['code']
    high = sources['quality'] == 'print'
    name = code+'-SilverStudy' if high else 'SilverTest'
    target = work/'audit'/(name+'.webp')
    receipt = work/'checks'/(name+'.json')
    original = get(receipt) if receipt.exists() else None
    if original:
        assert original['file'] == target.name and original['sha256'] == sha(target)
    assert sources['chart'] == sha(Path(__file__)) and (not high or sources['current'])
    assert code == 'W17' and sha(shot_photo) == sources['reference']
    width = 1620 if high else 832
    height = width//2
    size = (width, height)
    frames, details = {}, {}
    tiles, changed = {}, {}
    assert set(shots) == {'Side','Reverse','Crown'}
    for key, shot in shots.items():
        rig = shot['rig']
        assert [rig['width'], rig['height']] == list(size)
        assert len(shot['frames']) == 2
        tiles[key] = []
        for n, info in enumerate(shot['frames']):
            png = proof/info['file']
            assert png.name == f'Silver-{key}-{n}.png' and png.parent == proof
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
    accent = SWATCH['W17']
    draw.text((pad, 55), 'W17    银色星纹与引擎盖肩线', font=style(49,'bold'), fill=LIGHT, anchor='lm')
    draw.text((sheet.width-pad, 55), 'W17    /    01   •   02   •   03', font=style(33,'mono'), fill=accent, anchor='rm')
    draw.text((pad, 121), '引擎盖与肩板使用相同的曲面坐标。三组照片分别校准，组内两张模型图沿用同一机位与光源。',
              font=style(32), fill=GREY, anchor='lm')
    cells = {}
    for j, (key, label) in enumerate((('Side','左侧'), ('Reverse','右侧'), ('Crown','俯视'))):
        y = top+j*(height+bar)
        draw.line((pad, y, sheet.width-pad, y), fill='#373d44', width=2)
        setup = shots[key]['setup']
        src = shot_photo if key == 'Crown' else work.parent/'shared'/'reference'/setup['file']
        assert sha(src) == setup['sha256']
        with Image.open(src) as pic:
            crop = pic.crop(setup['rect']).convert('RGB')
            assert crop.width == 2*crop.height
            tile = crop.resize(size, Image.Resampling.LANCZOS)
        cells[key] = []
        for i, (part, frame) in enumerate(zip(('参考图','原版','精修'),[tile]+tiles[key],strict=True)):
            x = pad+i*(width+gap)
            draw.text((x, y+bar//2), label+'    /    '+part, font=style(32,'bold'),
                      fill=accent if i == 2 else GREY, anchor='lm')
            box = [x,y+bar,x+width,y+bar+height]
            cells[key].append(box)
            sheet.paste(frame, box)
    draw.text((pad, sheet.height-47), '左右两侧可配对 19 处，尾端另有 1 处从俯视参考图辨认。车身坐标由照片估计。',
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
    print('Silver plate', code, changed, flush=True)


if __name__ == '__main__':
    root, directory, shot = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and root.name == 'Forebody'
    assert directory == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root, directory, shot, json.loads(sys.stdin.buffer.read()))
