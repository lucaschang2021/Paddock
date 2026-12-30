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
    engine = code == 'W17'
    kind = 'Mantle' if engine else 'Board'
    name = code+'-'+kind+'Study' if high else kind+'Test'
    target = work/'audit'/(name+'.webp')
    receipt = work/'checks'/(name+'.json')
    original = get(receipt) if receipt.exists() else None
    if original:
        assert original['file'] == target.name and original['sha256'] == sha(target)
    assert sources['chart'] == sha(Path(__file__)) and (not high or sources['current'])
    note = root/'Checks'/(code+'-'+kind+'.json')
    assert sha(note) == sources['checks']
    solid = get(note)
    assert sha(root/solid['file']) == solid['sha256'] == sources['step']
    width = 1640 if high else 844
    height = width//2
    size = (width, height)
    frames, details = {}, {}
    tiles, changed = {}, {}
    assert set(shots) == {'Foot','Zebra','Wire'}
    for key, shot in shots.items():
        rig = shot['rig']
        assert [rig['width'], rig['height']] == list(size)
        assert rig['camera'] == shots['Foot']['rig']['camera']
        assert rig['span'] == shots['Foot']['rig']['span']
        assert shot['setup'] == shots['Foot']['setup']
        assert len(shot['frames']) == 2
        tiles[key] = []
        for n, info in enumerate(shot['frames']):
            png = proof/info['file']
            assert png.name == f'Board-{key}-{n}.png' and png.parent == proof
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
                if key == 'Foot' and not engine:
                    y0, x0 = np.nonzero(pixels[:,:,1]>68)
                    clear = min(x0.min(), y0.min(), width-x0.max()-1, height-y0.max()-1)
                    assert clear > width*.026, (code, n, 'Crop edge', int(clear))
                tiles[key].append(pic.copy())
        if len(tiles[key]) == 2:
            a, b = [np.asarray(p, dtype='i2') for p in tiles[key]]
            mask = abs(a-b).max(axis=2) >= 8
            changed[key] = int(mask.sum())
            assert changed[key] > 10, (code, key, changed[key])
    accent = SWATCH[code]
    pad, gap = 34, 18
    top, bar, foot = 164, 72, 104
    sheet = Image.new('RGB', (2*width+2*pad+gap, 3*(height+bar)+top+foot), INK)
    draw = ImageDraw.Draw(sheet)
    right = sheet.width-pad
    drop = '驾驶舱肩板与引擎盖' if engine else ('轮后导流板' if code != 'RB22' else '轮后导流板与后支座')
    section = '03   /   W17      •      2026' if engine else 'C2   /   07      •      2026'
    draw.text((pad, 51), code+'    '+drop, font=style(49, 'bold'), fill=LIGHT, anchor='lm')
    draw.text((right, 51), section, font=style(35, 'mono'), fill=accent, anchor='rm')
    if engine:
        assert len(solid['items']) == 3 and len(solid['shafts']) == 12
        assert max(solid['shafts']) < .001
        note = '局部放大。检查座舱两侧高台如何过渡到引擎盖。'
        metric = '两片肩板    /    一片引擎盖'
        footnote = '只显示本次重新放样的三片外壳。相机与照明相同，部分车身延伸至画外。'
    else:
        controls = list(solid['controls'].values())
        a = abs(min(min(row['peak']) for row in controls))
        b = min(min(row['lowerBounds']) for row in controls)
        fixed = sum(int(row['changed']) for row in controls)
        note = f"左右共 {len(controls)} 片，调整 {fixed} 片"
        metric = f"原板最大越界 {a:.2f} mm    /    修后余量下界 {b:.2f} mm"
        footnote = '同一机位与光源。仅展示近侧导流板及安装件。数值按模型轴线与基准面计算。'
    draw.text((pad, 119), note, font=style(32), fill=GREY, anchor='lm')
    draw.text((right, 119), metric,
              font=style(32, 'bold'), fill=accent, anchor='rm')
    cells = {}
    for j, (key, title) in enumerate([('Foot','白模'), ('Zebra','反射条纹'), ('Wire','三角网格')]):
        y = top+j*(height+bar)
        draw.line((pad, y, right, y), fill='#3a4047', width=2)
        cells[key] = []
        for i, (x, caption) in enumerate(((pad,'原版'), (pad+width+gap,'精修'))):
            draw.text((x, y+bar//2), title+'    /    '+caption, fill=accent if i else GREY,
                      font=style(32,'bold'), anchor='lm')
            box = [x, y+bar, x+width, y+bar+height]
            sheet.paste(tiles[key][i], box)
            cells[key].append(box)
    draw.text((pad, sheet.height-54), footnote,
              font=style(29), fill=GREY, anchor='lm')
    result = dict(code=code, file=target.name, sources=sources, shots=shots, changedPixels8=changed,
                  dimensions=list(sheet.size), cells=cells)
    if not engine:
        result.update(originalExcess=a, guaranteed=b)
    result['sha256'] = publish(target, sheet, None if not original else original['sha256'])
    write_json(receipt, result)
    assert get(receipt) == result and sha(target) == result['sha256']
    assert all(not f.is_symlink() and f.parent == proof and f.suffix == '.json'
               and sha(f) == h for f,h in details.items())
    remove_sources(proof, frames)
    for f in details:
        f.unlink()
    print('Board plate', code, changed, flush=True)


if __name__ == '__main__':
    root, directory = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and root.name == 'Forebody'
    assert directory == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root, directory, json.loads(sys.stdin.buffer.read()))
