"""Build a registered elevation directly from undeformed source rectangles."""
import json
import os
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw
from forebody_joint_plate import (sha, get, style, write_json, publish, remove_sources,
                                  SWATCH, LIGHT, GREY, INK)

NAMES = {'W17': '梅赛德斯', 'R26': '奥迪', 'RB22': '红牛', 'MAC-26': '凯迪拉克',
         'SF-26': '法拉利', 'VCARB-03': '小红牛', 'AMR26': '阿斯顿·马丁',
         'MCL40': '迈凯伦', 'A526': '阿尔派', 'VF-26': '哈斯', 'FW48': '威廉姆斯'}


def compose(root, work, payload):
    source, rig, frames = (payload[k] for k in ('sources', 'rig', 'frames'))
    high = source['quality'] == 'print'
    code = source['code']
    label = code+'-Elevation' if high else 'ElevationTest'
    check, proof = work/'checks', work/'profile'
    assert source['chart'] == sha(Path(__file__))
    assert source['current'] == sha(root/source['installed']) and source['parent'] == sha(root/source['before'])
    assert source['trace'] == sha(check/'WheelTrace.json')
    assert source['calibration'] == sha(check/'WheelCamera.json')
    target, receipt = work/'audit'/(label+'.webp'), check/(label+'.json')
    original = get(receipt) if receipt.is_file() else None
    if original:
        assert target.name == original['file'] and sha(target) == original['sha256']
    photo = source['photo']
    src = work.parent/'shared'/'reference'/photo['file']
    assert photo['sha256'] == sha(src)
    w, h = photo['frame']
    width, height = rig['width'], rig['height']
    assert w == 1200 and width == w*(3 if high else 1) and width*h == w*height
    assert rig['type'] == 'ORTHO' and rig['samples'] == (128 if high else 8)
    with Image.open(src) as file:
        assert file.width == w and 0 <= photo['offset'] <= file.height-h
        stage = file.crop((0, photo['offset'], w, photo['offset']+h)).convert('RGB')
    images = [stage.resize((width, height), Image.Resampling.LANCZOS)]
    png, notes = {}, {}
    for side, frame in enumerate(frames):
        name = frame['file']
        assert name == f'Elevation-{side}.png'
        pic = proof/name
        note = pic.with_suffix('.json')
        png[name], notes[note] = frame['sha256'], frame['receipt']
        assert png[name] == sha(pic) and notes[note] == sha(note)
        assert get(note) == dict(sha256=png[name], signature=dict(source=source, rig=rig, side=side))
        with Image.open(pic) as im:
            assert im.size == (width, height) and im.mode == 'RGB'
            images.append(im.copy())
    assert len(images) == 3 and len(png) == len(notes) == 2
    changed = np.abs(np.asarray(images[1], np.int16)-np.asarray(images[2], np.int16)).max(axis=2) > 8
    assert changed.sum() > 100
    mul = width//w
    pad, axis, lip, foot = [mul*k for k in (18, 59, 32, 36)]
    sheet = Image.new('RGB', (width+2*pad, axis+3*(height+lip)+foot), INK)
    draw = ImageDraw.Draw(sheet)
    accent = SWATCH[code]
    draw.text((pad, axis*.52), NAMES[code]+'    '+code, font=style(25*mul, 'bold'), fill=LIGHT, anchor='lm')
    draw.text((pad+width, axis*.55), 'PADDOCK    /    ATELIER       2026', font=style(15*mul, 'mono'),
              fill=accent, anchor='rm')
    draw.line([(pad, axis), (pad+width, axis)], fill='#3c4148', width=mul)
    cells = []
    for i, (im, name, note) in enumerate(zip(images, ('实拍', '精修前', '精修后'),
            (f'{photo["file"]}   /   {w} × {h}', source['before'], source['installed']), strict=True)):
        y = axis+lip+(lip+height)*i
        ink = LIGHT if i != 2 else accent
        draw.text((pad, y-lip*.5), name, font=style(mul*14, 'bold'), fill=ink, anchor='lm')
        draw.text((pad+width, y-lip*.5), note, font=style(mul*13, 'mono'), fill=GREY, anchor='rm')
        sheet.paste(im, (pad, y))
        cells.append([pad, y, width, height])
    y = sheet.height-foot*.5
    draw.text((pad, y), '按实拍前后轮心标定。两版模型共用同一正投影、灯光与曝光。', font=style(12*mul),
              fill=GREY, anchor='lm')
    draw.text((pad+width, y), f'Cycles   /   {width} × {height}   /   {rig["samples"]} spp',
              font=style(mul*13, 'mono'), fill=GREY, anchor='rm')
    result = dict(code=code, file=target.name, cells=cells, dimensions=list(sheet.size),
                  changedPixels8=int(changed.sum()), **payload)
    result['sha256'] = publish(target, sheet, original['sha256'] if original else None)
    write_json(receipt, result)
    assert get(receipt) == result and sha(target) == result['sha256']
    assert all(not f.is_symlink() and f.parent == proof and f.suffix == '.json'
               and sha(f) == h for f, h in notes.items())
    remove_sources(proof, png)
    for f in notes:
        f.unlink()
    print('Elevation', code, int(changed.sum()), flush=True)


if __name__ == '__main__':
    root, directory = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and root.name == 'Forebody'
    assert directory == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root, directory, json.loads(sys.stdin.buffer.read()))
