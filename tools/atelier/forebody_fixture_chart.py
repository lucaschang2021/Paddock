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
    assert code in ('A526','VCARB-03')
    alpine=code=='A526'
    section='Tower' if alpine else 'Struts'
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
    draw.text((pad, 55), 'A526    车载摄像机与天线' if alpine else 'VCARB 03    鼻锥与前翼支腿', font=style(49,'bold'), fill=LIGHT, anchor='lm')
    draw.text((sheet.width-pad, 55), 'A526    /    T-CAM' if alpine else 'VCARB 03    /    PYLONS', font=style(33,'mono'), fill=accent, anchor='rm')
    caption=('横梁上移 24 毫米，前后天线分别增高 5 和 6 毫米。端面加宽并收圆，保留黑色镜壳。' if alpine else
             '加厚两根支腿的内壁，向后延伸中段，保留主翼与椭圆孔。活动襟翼在 101 个角度下的最小间隙约 10.27 毫米。')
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

    views=(('Side','巴林侧视'),('Reverse','铃鹿斜前方')) if alpine else (('Side','上海近正面'),('Reverse','上海斜前方'))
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
    for i, (key,label) in enumerate((('Clay','白模'),('Zebra','反射条纹'),('Wire','网格'))):
        for j,frame in enumerate(tiles[key]):
            place(i, j+2, key, label+'    /    '+('精修' if j else '原版'), frame, j == 1)
    record=work/'checks'/(code+'-'+section+'Packet.json')
    assert sha(record)==sources['packet']
    samples=get(record)['registered']
    if alpine:
        a,b=[samples[k]['after']['maeXY'] for k in ('Bahrain','Suzuka')]
        footnote=(f'用轮心标定机位。两图的平均高度偏差为 {a[1]:.2f}、{b[1]:.2f} 像素。'
                  f'斜前方的水平偏差为 {b[0]:.2f} 像素。尺寸按公开照片推定。')
    else:
        a,b=[samples[k] for k in ('gp-rb-9.webp','gp-rb-6.webp')]
        footnote=('以椭圆孔为高度基准，量取两支腿间的可见宽度。'
                  f"近正面平均误差从 {a['before']['mae']:.2f} 降至 {a['after']['mae']:.2f} 像素，"
                  f"斜前方从 {b['before']['mae']:.2f} 降至 {b['after']['mae']:.2f} 像素。暗部仍有遮挡。")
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
    print('Fixture plate', code, changed, flush=True)


if __name__ == '__main__':
    root, directory = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and root.name == 'Forebody'
    assert directory == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root, directory, json.loads(sys.stdin.buffer.read()))
