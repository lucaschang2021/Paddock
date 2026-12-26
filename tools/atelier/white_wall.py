"""Re-render the W17 endplate intervention in matched white-model cameras.

The two assemblies use shared procedural definitions. Do not stage a
second STEP, GLB, Blender project, or any individual image files.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import white_audit as wa
from assembly import specific
from edition import ASSETS, TRACK
from grid import GRID
from track_endplate_check import original, TARGET

WIDTH = 1040
VIEWS = {
    'wall': ((-1., .052, -.143), (-2484, 222, 676), 638, 1.61),
    'shell': ((-.47, .35, .902), (-2464, 235, 690), 710, 1.65)
}
PAPER, INK, GRAY, GREEN = '#f5f4ee', '#161d22', '#4c565b', '#00635e'


def typeface(size, bold):
    choices = (('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc'),
               '/System/Library/Fonts/PingFang.ttc',
               '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc')
    return ImageFont.truetype(next(q for q in choices if Path(q).is_file()), size)


def photos(parts):
    # Isolate the module at the body joint. No separate adjustment of the
    # frame, plate location, shadows, wireframe or stripe period is allowed.
    car = GRID[0]
    obj = wa.assembly(car, parts=[p for p in parts if p.group in (0, 1)])
    assert not any(q[-2] or q[-1] for q in obj[6] if q[1] == 1)
    scene = wa.make_scene(obj, False)
    return {view:wa.draw(scene, view, WIDTH, 18, True) for view in VIEWS}


def three_crests(folder, metrics):
    """Match daylight cavities, reflection bands and visible triangulation."""
    page = Image.new('RGB', (2440, 3110), PAPER)
    pen = ImageDraw.Draw(page)
    width = 752
    def lines(x, y, label, size, bold=False, colour=INK):
        font = typeface(size, bold)
        box = pen.textbbox((x,y),label,font=font,anchor='lt')
        assert box[0] >= 0 and box[2] < page.width and box[3] < page.height, label
        pen.text((x,y),label,font=font,anchor='lt',fill=colour)
    lines(65,42,'前翼端板的上缘与安装面',64,True)
    lines(1980,60,'PADDOCK    /    2026',36,True,GREEN)
    lines(65,157,'每组上排为原状，下排为调整后。主翼、两层襟翼和轮胎位置不动。偏差以宽 1,200 像素的巴林侧照为准。',34,False,GRAY)
    for col,caption in enumerate(('白模','表面反射线','装配线框')):
        lines(65+col*778,233,caption,30,True,GREEN)
    topics = (('SF-26','法拉利','抬高前缘转角，保留后缘的高度。'),
              ('FW48','威廉姆斯','前角后移，外壁中段向内收。'),
              ('R26','奥迪','抬高后半段，向外展开上缘，重新定位锁钉。'))
    for i,(k,name,action) in enumerate(topics):
        y = 301+900*i
        car = next(c for c in GRID if c.code == k)
        attempt = metrics['cars'][k]['crest']
        a, b = (attempt[stage]['side']['meanPx'] for stage in ('earlier','current'))
        pen.line((65,y,2375,y),fill=INK,width=3)
        lines(65,y+27,f'{k}    {name}',40,True)
        lines(843,y+34,action,30)
        lines(1864,y+32,f'侧面     {a:.2f} → {b:.2f} px',34,True,GREEN)
        wa.PLATES['tip'] = ((-.48,.33,.862),(-2454,234,687),752,1.91)
        try:
            for r, assemble in enumerate((original, specific)):
                obj = wa.assembly(car, parts=[p for p in assemble(car) if p.group == 1])
                assert not any(q[-2] or q[-1] for q in obj[6])
                frames = wa.draw(wa.make_scene(obj, False), 'tip', width, 20, True)
                for j,mode in enumerate(('clay', 'zebra', 'wire')):
                    page.paste(frames[mode], (65+j*778, y+88+r*399))
        finally:
            del wa.PLATES['tip']
    lines(65,3030,'上缘定位依赖可见边界。不同分站的翼片可能有变化，装配结果与两个斜拍机位的分项数据见 Checks / Endplates.json。',29,False,GRAY)
    name = folder/'White'/'Crests.jpg'
    page.save(name, quality=95, subsampling=0, optimize=True)
    metrics['crests'] = dict(file=name.name, size=list(page.size),
                            sha256=sha256(name.read_bytes()).hexdigest())
    print(name, page.size)


def build(folder):
    if not TRACK:
        raise RuntimeError('Use the circuit assembly')
    src = folder/'Checks'/'Endplates.json'
    metrics = json.loads(src.read_bytes())
    assert metrics['mesh'] == sha256((ASSETS/'Atelier.mesh').read_bytes()).hexdigest()
    assert metrics['target'] == sha256(TARGET.read_bytes()).hexdigest()
    row = metrics['cars']['W17']['source']
    old = metrics['before']
    prior = old['frontal']
    current = row['detail']
    before = sum(t['meanPx'] for t in prior)*.5
    after = sum(t['meanPx'] for t in current)*.5
    minimum = min(t['landing']['minMM'] for t in current)
    cover = min(x['minCoverMM'] for t in current for x in t['foils'].values())
    front = json.loads(TARGET.read_bytes())
    pictures = []
    wa.PLATES.update(VIEWS)
    try:
        for build_parts in (original, specific):
            pictures.append(photos(build_parts(GRID[0])))
    finally:
        for name in VIEWS:
            del wa.PLATES[name]
    page = Image.new('RGB', (2240, 3032), PAPER)
    pen = ImageDraw.Draw(page)
    def text(x, y, label, size, color=INK, bold=False, anchor='lt'):
        font = typeface(size, bold)
        pen.text((x, y), label, font=font, fill=color, anchor=anchor)
        bounds = pen.textbbox((x,y), label, font=font, anchor=anchor)
        if bounds[0] < 0 or bounds[2] >= page.width or bounds[3] >= page.height:
            raise ValueError('Outside sheet '+label)
    def rule(y):
        pen.line((65,y,2175,y),fill=INK,width=3)
    def line(y, name, comment):
        text(65,y,name,36,INK,True)
        text(2175,y+5,comment,29,GRAY,False,'rt')
    text(65,44,'W17    前翼端板',70,INK,True)
    text(2175,68,'PADDOCK     /     2026     +     01',35,GREEN,True,'rt')
    rule(151)
    text(65,186,'调整前',42,INK,True)
    text(1135,186,'调整后',42,GREEN,True)
    text(1105,198,'原外壁与底脚',27,GRAY,False,'rt')
    text(2175,198,'上缘内收，向底脚外翻',27,GRAY,False,'rt')
    for i, shot in enumerate(pictures):
        x = 65+i*1070
        page.paste(shot['wall']['clay'], (x,263))
        page.paste(shot['shell']['zebra'], (x,1020))
        page.paste(shot['shell']['wire'], (x,1763))
    line(935,'01    正前偏内侧','三片翼面保持原位，端板下半段包住翼端。')
    line(1677,'02    外表面反射线','观察带状反射如何沿上缘转过前角，再过渡到下沿。')
    line(2419,'03    外壁与底脚的装配','两侧各九处连接。线框叠加在同一个三角网格上。')
    rule(2496)
    for x, title, metric, caption in (
            (65, '正面十个高度的平均偏差', f'{before:.2f} → {after:.2f} px','参考图宽 1,200 像素'),
            (861,'翼面末端最小包覆量',f'{cover:.2f} mm','两侧共 452 个检查点'),
            (1577,'底脚最小搭接量',f'{minimum:.2f} mm','每侧测量 421 个位置')):
        text(x,2549,title,31,GRAY)
        text(x,2610,metric,58,GREEN,True)
        text(x,2701,caption,28,GRAY)
    pen.line((65,2774,2175,2774),fill='#b4b5b1',width=2)
    side0 = old['side']['meanPx']
    side1 = row['silhouette']['meanPx']
    text(65,2826,f'巴林侧照的六处边缘偏差由 {side0:.2f} 增至 {side1:.2f} 像素。正面与侧面分开记录，原始相机参数不变。',34)
    text(65,2902,'测量以静态展示装配和照片中的可见边缘为准。底脚数值不包括两端离开搭接面的圆角。',31,GRAY)
    assert len(front['rows']) == 10
    dest = folder/'White'/'Endplates.jpg'
    page.save(dest, quality=95, subsampling=0, optimize=True)
    print(dest, page.size)
    metrics['sheet'] = dict(file=dest.name, size=list(page.size),
                            sha256=sha256(dest.read_bytes()).hexdigest())
    three_crests(folder, metrics)
    src.write_text(json.dumps(metrics, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('track', type=Path)
    build(cli.parse_args().track)
