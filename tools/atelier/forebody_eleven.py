"""Pair each complete real test frame with the verified, full-size side print."""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw
from forebody_joint_plate import sha, get, style, write_json, publish, SWATCH, LIGHT, GREY, INK
from forebody_elevation_chart import NAMES
from forebody_sakhir_side import CARS, checked

GUIDE = {
    'W17': '银色肩线、鼻尖下沿和 Halo 前支脚',
    'SF-26': '单体壳前端的厚度与前翼支座',
    'MCL40': '鼻尖后方的开口、主翼下缘和支座后折',
    'RB22': '深蓝漆与裸碳的交界、鼻锥后段',
    'AMR26': '前段的平直过渡与座舱上方的弧线',
    'A526': '鼻尖支撑的前缘、Halo 前支脚和车顶相机座',
    'FW48': '前轮前方的下沿与鼻尖收口',
    'VCARB-03': '鼻锥折线与前翼端板的遮挡关系',
    'VF-26': '前隔框的高度与鼻锥腹面',
    'R26': 'Revolut 面板起伏与红黑分色线',
    'MAC-26': '鼻锥上唇、驾驶舱前方的曲面与进气口',
}


def collect(root, work):
    assert len(GUIDE) == 11 and set(GUIDE) == set(NAMES)
    rows = {}
    mounted = all((work/'checks'/(car+'-SakhirSide.json')).exists() for car in CARS)
    for code in GUIDE:
        receipt = work/'checks'/f'{code}-Elevation.json'
        data = get(receipt)
        sources = data['sources']
        assert data['code'] == code and sources['quality'] == 'print'
        assert sources['installed'] == code+'-Surface.blend'
        assert sha(root/sources['installed']) == sources['current']
        assert sources['calibration'] == sha(work/'checks'/'WheelCamera.json')
        assert data['file'] == f'{code}-Elevation.webp'
        assert sha(work/'audit'/data['file']) == data['sha256']
        shot = sources['photo']
        assert shot['file'] in ('test-1.jpg', 'test-2.jpg')
        w, h = shot['frame']
        x, y, width, height = data['cells'][2]
        assert w == 1200 and h in (250, 300) and (width, height) == (3*w, 3*h)
        rows[code] = dict(proof=sha(receipt), frame=shot, image=data['file'],
                          crop=(x, y, x+width, y+height), comment=GUIDE[code])
        if mounted and code in CARS:
            test = checked(root, work, code)
            assert test['sources']['lens'] == shot and test['sources']['rig'] == data['rig']
            assert test['dimensions'] == [width, height]
            focus = {'RB22': '进气口两侧的短翼和支架、鼻锥后段',
                     'VF-26': '进气口轮廓、短翼与鼻锥腹面'}
            rows[code].update(kit=sha(work/'checks'/(code+'-SakhirSide.json')), image=test['file'],
                              crop=(0, 0, width, height), comment='巴林测试配置   /   '+focus[code])
    originals = {(r['frame']['file'], r['frame']['offset']) for r in rows.values()}
    assert len(originals) == 11
    return rows


def create(root, work):
    rows = collect(root, work)
    destination = work/'audit'/'Eleven.webp'
    receipt = work/'checks'/'Eleven.json'
    original = get(receipt) if receipt.exists() else {}
    base, gap, padding, left = 186, 12, 64, 34
    right = left+1200+gap
    dims = (right+1200+left, base+sum(padding+q['frame']['frame'][1] for q in rows.values())+91)
    board = Image.new('RGB', dims, INK)
    d = ImageDraw.Draw(board)
    title, item, caption = style(53, 'bold'), style(27, 'bold'), style(23)
    metric = style(25, 'mono')
    d.text((left, 26), '十一台赛车的侧面轮廓', LIGHT, font=title)
    d.text((dims[0]-left, 50), 'PADDOCK    /    ATELIER     2026     +     SIDE ELEVATION', GREY, font=metric, anchor='ra')
    d.text((left, 119), '巴林测试实拍', LIGHT, font=item)
    d.text((right, 119), '当前模型', LIGHT, font=item)
    d.text((right+151, 123), '按前后轮心与轮圈直径对齐，保留原始画幅比例。', GREY, font=caption)
    d.line([left, base-5, dims[0]-left, base-5], fill='#45484f', width=2)
    y = base
    for code, row in rows.items():
        shot = row['frame']
        w, h = shot['frame']
        src = work.parent/'shared'/'reference'/shot['file']
        assert sha(src) == shot['sha256']
        accent = SWATCH[code]
        d.rounded_rectangle((left, y+19, left+7, y+45), radius=3, fill=accent)
        d.text((left+22, y+12), NAMES[code], LIGHT, font=item)
        d.text((left+250, y+18), code, accent, font=metric)
        d.text((right, y+17), row['comment'], GREY, font=caption)
        y += padding
        with Image.open(src) as track, Image.open(work/'audit'/row['image']) as proof:
            off = shot['offset']
            assert track.width == w and 0 <= off <= track.height-h
            x0, y0, x1, y1 = row['crop']
            assert 0 <= x0 < x1 <= proof.width and 0 <= y0 < y1 <= proof.height
            board.paste(track.crop((0, off, w, off+h)), (left, y))
            board.paste(proof.crop(row['crop']).resize((w, h), Image.Resampling.LANCZOS), (right, y))
            row['cells'] = [[x, y, w, h] for x in (left, right)]
        y += h
    d.text((left, y+27), '不同场次的车手、贴花与空气动力套件会有变化。前轮与翼片遮挡处请结合斜前方照片和拆解视图判断。', GREY, font=caption)
    assert y+91 == dims[1]
    result = publish(destination, board, original.get('sha256'))
    write_json(receipt, dict(file=destination.name, dimensions=dims, sha256=result,
                             generator=sha(Path(__file__)), rows=rows))
    print(len(rows), dims, destination.stat().st_size, result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('work', type=Path)
    args = parser.parse_args()
    create(args.root, args.work)
