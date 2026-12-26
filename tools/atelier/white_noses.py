"""Matched diagnostic plate for all eleven nose and front-wing couplings."""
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
from track_nose_check import previous
from track_bridge_check import NOSE, VISIBLE


def develop(car, parts):
    group = [p for p in parts if p.group in (0,1) and p.name in VISIBLE]
    obj = wa.assembly(car, parts=group)
    assert not any(q[-2] or q[-1] for q in obj[6])
    return wa.draw(wa.make_scene(obj, False), 'nose_tip', 960, 24, True)


def build(folder):
    source = folder/'Checks'/'NoseVolume.json'
    results = json.loads(source.read_bytes())
    assert TRACK and results['mesh'] == sha256((ASSETS/'Atelier.mesh').read_bytes()).hexdigest()
    width = 436
    height = 282
    stride = height+18
    page = Image.new('RGB', (3040, 3854), PAPER)
    draw = ImageDraw.Draw(page)

    def label(x, y, copy, size=26, color=INK, bold=False, edge=None):
        font = typeface(size, bold)
        box = draw.textbbox((x, y), copy, font=font, anchor='lt')
        assert box[0] >= 0 and box[2] < (edge or page.width) and box[3] < page.height
        draw.text((x, y), copy, color, font=font, anchor='lt')

    label(50, 36, 'PADDOCK     /     ATELIER                                    2026     +     11 TEAMS', 26, GREEN, True)
    label(50, 97, '鼻尖的体量与支架落点', 68, INK, True)
    label(1858, 112, '同机位对照     /     鼻肩截面     /     保留翼面遮挡', 33, GRAY)
    draw.line((49, 207, 2990, 207), fill=GRAY, width=2)
    label(50, 243, '车型', 29, INK, True)
    label(50, 309, '模型余量  ·  毫米', 22, GRAY)
    for j, title in enumerate(('白模', '斑马纹', '线框')):
        x = 316 + 896*j
        label(x, 243, title, 29, INK, True)
        label(x, 308, '精修前', 24, GRAY)
        label(x+width+4, 308, '精修后', 24, GREEN, True)
    for i, car in enumerate(GRID):
        code = car.code.replace(' ','-')
        measurements = results['cars'][code]
        y = 360+i*stride
        label(50, y+24, code, 34, INK, True, 302)
        label(50, y+91, '最小单侧覆盖余量', 22, GRAY)
        a,b=measurements['prior'],measurements['mould']
        label(50, y+128, f"{a['minimumCover']:+.1f}  →  {b['minimumCover']:+.1f}", 26, GREEN, True, 302)
        label(50, y+188, '前端纵向余量', 22, GRAY)
        label(50, y+225, f"{a['reach']:+.1f}  →  {b['reach']:+.1f}", 26, GREEN, True, 302)
        original=previous(car)
        nose=next(p for p in original if p.name==NOSE)
        x=nose.data[0][:,:,0].min()
        wa.PLATES['nose_tip']=((-.88,.57,-.57),(x+116.,207.,0.),630.,width/height)
        for n, version in enumerate((original, specific(car))):
            frames = develop(car, version)
            for j, style in enumerate(('clay', 'zebra', 'wire')):
                photo = frames[style].resize((width, height), Image.Resampling.LANCZOS)
                page.paste(photo, (316+896*j+(width+4)*n, y))
        print(code, flush=True)
    draw.line((49, 3692, 2990, 3692), fill=GRAY, width=2)
    label(50, 3734, '负数表示俯视时没有完全盖住 RS-NOSE。前端纵向余量以距前轴 1200 毫米的平面为准。含 AMR26 在内，11 台均已复核鼻锥后段。', 28)
    label(50, 3792, '检查使用统一的假定基准面。数值来自带分缝的曲面，白模、反射条纹与线框取自对应的离散网格。只显示鼻锥、支架及相关翼件。', 25, GRAY)
    path = folder/'White'/'Noses.jpg'
    page.save(path, quality=95, subsampling=0, optimize=True)
    results['sheet'] = dict(file=path.name, size=list(page.size), sha256=sha256(path.read_bytes()).hexdigest())
    source.write_text(json.dumps(results, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('track', type=Path)
    build(parser.parse_args().track)
