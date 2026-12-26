"""Matched diagnostic plate for all eleven rear-end revisions."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

from PIL import Image, ImageDraw

from edition import ASSETS, TRACK
from white_wall import typeface, INK, PAPER, GRAY, GREEN
import white_audit as wa
from assembly import specific
from grid import GRID
from track_rear_check import original, name
from track_rear_wall import WALL, SIGNAL, PINS

VIEW = ((.36, .156, -1.), (2190, 606, -508), 922, 1.17)


def develop(car, parts, width, samples):
    group = [p for p in parts if p.group == 2]
    obj = wa.assembly(car, parts=group)
    assert not any(q[-2] or q[-1] for q in obj[6])
    # A removable white inspection coat on the two end fences only.
    # Preserve the same rough steel, carbon and aperture in each pair.
    for i, part in enumerate(group):
        colour = {WALL: 0, PINS: 3, SIGNAL: 2}.get(part.name)
        if colour is not None:
            obj[4][obj[5] == i] = colour
    wa.PLATES['rear_wall'] = VIEW
    try:
        return wa.draw(wa.make_scene(obj, False), 'rear_wall', width, samples, True)
    finally:
        del wa.PLATES['rear_wall']


def build(folder):
    source = folder/'Checks'/'Stern.json'
    results = json.loads(source.read_bytes())
    assert TRACK and results['mesh'] == sha256((ASSETS/'Atelier.mesh').read_bytes()).hexdigest()
    width = 436
    height = round(width/VIEW[-1])
    stride = height+19
    page = Image.new('RGB', (3040, 4876), PAPER)
    draw = ImageDraw.Draw(page)

    def label(x, y, copy, size=26, color=INK, bold=False, edge=None):
        font = typeface(size, bold)
        box = draw.textbbox((x, y), copy, font=font, anchor='lt')
        assert box[0] >= 0 and box[2] < (edge or page.width) and box[3] < page.height
        draw.text((x, y), copy, color, font=font, anchor='lt')

    label(50, 36, 'PADDOCK     /     ATELIER                                    2026     +     11 TEAMS', 26, GREEN, True)
    label(50, 97, '尾翼端板的后缘与收口', 68, INK, True)
    label(1858, 112, '同机位对照     /     后侧局部     /     七个高度取样', 33, GRAY)
    draw.line((49, 207, 2990, 207), fill=GRAY, width=2)
    label(50, 243, '车型', 29, INK, True)
    label(50, 309, '平均偏差  ·  像素', 22, GRAY)
    for j, title in enumerate(('白模', '斑马纹', '线框')):
        x = 316 + 896*j
        label(x, 243, title, 29, INK, True)
        label(x, 308, '精修前', 24, GRAY)
        label(x+width+4, 308, '精修后', 24, GREEN, True)
    for i, car in enumerate(GRID):
        code = name(car)
        measurements = results['cars'][code]
        y = 360+i*stride
        label(50, y+42, code, 34, INK, True, 302)
        for n, (k, t) in enumerate((('fixed', '原侧视机位'), ('perspective', '轮胎推算机位'))):
            pre = measurements['before'][k]['mean']
            post = measurements['installed']['edge'][k]['mean']
            label(50, y+130+108*n, t, 22, GRAY)
            label(50, y+167+108*n, f'{pre:.2f}  →  {post:.2f}', 27, GREEN, True, 302)
        for n, version in enumerate((original, specific)):
            frames = develop(car, version(car), width*2, 22)
            for j, style in enumerate(('clay', 'zebra', 'wire')):
                photo = frames[style].resize((width, height), Image.Resampling.LANCZOS)
                page.paste(photo, (316+896*j+(width+4)*n, y))
        print(code, flush=True)
    draw.line((49, 4693, 2990, 4693), fill=GRAY, width=2)
    label(50, 4737, '后轮已隐藏以展示端板。仅在本页给端板施加白色检测涂层。灯座、固定件与支架维持原材质分区。', 28)
    label(50, 4800, '偏差取自 1200 像素宽的巴林侧照与量化后的整车网格。两组机位各自固定，估算的透视不用于更新原相机。', 26, GRAY)
    path = folder/'White'/'Stern.jpg'
    page.save(path, quality=95, subsampling=0, optimize=True)
    results['sheet'] = dict(file=path.name, size=list(page.size), sha256=sha256(path.read_bytes()).hexdigest())
    source.write_text(json.dumps(results, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('track', type=Path)
    build(parser.parse_args().track)
