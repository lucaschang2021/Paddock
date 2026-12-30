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
    assert code=='VCARB-03'
    section='Service'
    name = code+'-'+section+'Study' if high else section+'Test'
    target = work/'audit'/(name+'.webp')
    receipt = work/'checks'/(name+'.json')
    original = get(receipt) if receipt.exists() else None
    if original:
        assert original['file'] == target.name and original['sha256'] == sha(target)
    assert sources['chart'] == sha(Path(__file__)) and (not high or sources['current'])
    width = 1440 if high else 832
    height = width//2
    size = (width, height)
    frames, details = {}, {}
    tiles, changed = {}, {}
    assert set(shots) == {'Side','Reverse','Clay','Zebra','Wire'}
    for key, shot in shots.items():
        rig = shot['rig']
        assert [rig['width'], rig['height']] == list(size)
        assert len(shot['frames']) == 2
        tiles[key] = []
        for n, info in enumerate(shot['frames']):
            png = proof/info['file']
            assert png.name == f'{section}-{key}-{n}.png' and png.parent == proof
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
    sheet = Image.new('RGB', (width*3+2*(gap+pad), top+(height+bar)*4+foot), INK)
    draw = ImageDraw.Draw(sheet)
    accent = SWATCH[code]
    draw.text((pad, 55), 'VCARB 03    肩板接缝与快拆座', font=style(49,'bold'), fill=LIGHT, anchor='lm')
    draw.text((sheet.width-pad, 55), 'VCARB 03    /    SERVICE PANEL', font=style(33,'mono'), fill=accent, anchor='rm')
    caption='从巴林侧视图读取弯折接缝的位置，切入原肩板，嵌入封条与内六角锁扣。'
    draw.text((pad, 121), caption+'两次渲染沿用同一机位和灯光。',
              font=style(32), fill=GREY, anchor='lm')
    cells = {key: [] for key in shots}

    def place(col, row, view, title, frame, focus):
        x, y = pad+col*(width+gap), top+row*(height+bar)
        draw.line((x, y, x+width, y), fill='#373d44', width=2)
        draw.text((x, y+bar//2), title, font=style(32,'bold'), fill=accent if focus else GREY, anchor='lm')
        box = [x,y+bar,x+width,y+bar+height]
        cells[view].append(box)
        sheet.paste(frame,box)

    views=(('Side','巴林正侧'),('Reverse','巴林另一侧'))
    for j,(key,label) in enumerate(views):
        setup = shots[key]['setup']
        src = work.parent/'shared'/'reference'/setup['file']
        assert sha(src) == setup['sha256']
        with Image.open(src) as pic:
            crop = pic.crop(setup['rect']).convert('RGB')
            assert crop.width == 2*crop.height
            tile = crop.resize(size, Image.Resampling.LANCZOS)
        for i, (part, frame) in enumerate(zip(('实拍','原版','精修'),[tile]+tiles[key],strict=True)):
            place(i, j, key, label+'    /    '+part, frame, i == 2)
    for i, (key,label) in enumerate((('Clay','装配白模'),('Zebra','裸肩板反射'),('Wire','裸肩板网格'))):
        for j,frame in enumerate(tiles[key]):
            place(i, j+2, key, label+'    /    '+('精修' if j else '原版'), frame, j == 1)
    record=root/'Checks'/(code+'-'+section+'.json')
    assert sha(record)==sources['packet'] and get(record)['sha256']==sources['part']
    data=get(record)
    seated=sum(q['seat'] for q in data['pairs'])
    assert len(data['items'])==10 and seated==8 and data['trace']['size']==12
    footnote=('12 个采样点取自左上方的侧视照片。对侧接缝按镜像制作，斜视照片用于独立核对。'
              '两块原肩板保留 Halo 安装孔，新增 8 件。20 对实体回读检查中，8 对贴合，其余有间隙。')
    draw.text((pad, sheet.height-47), footnote,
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
    print('Service plate', code, changed, flush=True)


if __name__ == '__main__':
    root, directory = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and root.name == 'Forebody'
    assert directory == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root, directory, json.loads(sys.stdin.buffer.read()))
