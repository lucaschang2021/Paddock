"""Present measured front-wing shoulders and matched Cycles pairs."""
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw
from forebody_joint_plate import get, sha, write_json, publish, remove_sources, style, SWATCH, INK, LIGHT, GREY


def plate(root, work, label):
    study = work/'checks'
    frames = work/'profile'
    pending = study/'WallPanel.pending.json'
    data = get(pending)
    sources = data['sources']
    code = sources['code']
    assert work.name == 'latest' and label in ('WallTest', code+'-Wing')
    report = root/'Checks'/(code+'-Wall.json')
    assert sha(report) == sources['wall'] and sha(Path(__file__)) == sources['chart']
    check = get(report)
    audit = check['audit']
    photo = work.parent/'shared'/'reference'/sources['plate']
    assert sha(photo) == sources['hash']
    src_x, src_y, rw, rh = sources['roi']
    fw, fh = sources['frame']
    top = src_y + (sources['row']-1)*fh
    with Image.open(photo) as source:
        grain = source.crop((src_x, top, src_x+rw, top+rh)).convert('RGB')
    width = 1428
    h = width//2
    outer, gap = 68, 24
    board = Image.new('RGB', (2*outer+3*width+2*gap, 2812), INK)
    pen = ImageDraw.Draw(board)
    accent = SWATCH[code]
    xs = [outer+i*(width+gap) for i in range(3)]
    ys = [284+i*(h+132) for i in range(3)]

    def text(x, y, s, size, colour=LIGHT, weight='regular', anchor='lt'):
        pen.text((x, y), s, fill=colour, font=style(size, weight), anchor=anchor)

    text(outer, 47, code, 80, accent, 'bold')
    text(outer+510, 57, '前翼端板  /  肩线与翼片连接', 64, LIGHT, 'bold')
    text(xs[2]+width, 76, 'PADDOCK     /     F R O N T   W I N G       2026', 42, GREY, 'mono', 'rt')
    pen.line((outer, 171, xs[2]+width, 171), fill='#515760', width=2)
    labels = ['01   巴林实拍 · 侧面','02   同机位轮廓采点','03   测量与装配复核']
    kinds = ['赛道涂装', '白模装配', '端板反射纹']
    cells = []
    temp = {}
    notes = {}
    for k, y in enumerate(ys):
        text(xs[0], y-67, labels[k], 39, GREY, 'bold')
        entry = data['views'][str(k)]
        pair = []
        coords = [[xs[0], y, width, h]]
        for j, (name, digest) in enumerate(entry['files']):
            x = xs[1+j]
            caption = ('调整前' if j == 0 else '调整后')+'   /   '+kinds[k]
            text(x, y-67, caption, 39, LIGHT if not j else accent, 'bold')
            path = frames/name
            note = path.with_suffix('.json')
            assert name == f'WallPanel-{k}-{j}.png' and not note.is_symlink()
            signed = get(note)
            identity = signed['signature']
            assert sha(path) == digest == signed['hash']
            assert identity['rig'] == entry['rig'] and identity['sources'] == sources
            assert identity['view'] == k and identity['stage'] == j
            with Image.open(path) as buf:
                im = buf.convert('RGB')
            assert abs(im.width-im.height*2) < 4
            raw = np.asarray(im).astype('i2')
            assert raw.std() > 8., (code, k, j, float(raw.std()))
            pair.append(raw)
            board.paste(im.resize((width, h), Image.Resampling.LANCZOS), (x, y))
            temp[name], notes[note] = digest, sha(note)
            coords.append([x, y, width, h])
        assert len(pair) == 2 and pair[0].shape == pair[1].shape
        diff = np.max(abs(pair[0]-pair[1]), axis=2)
        entry.update(changed=int((diff > 6).sum()), pixels=int(diff.size), size=list(diff.T.shape))
        assert entry['changed'] > 0, (code, k)
        cells.append(coords)
    board.paste(grain.resize((width, h), Image.Resampling.LANCZOS), (outer, ys[0]))
    # These are twelve separate point-to-silhouette distances. Connecting
    # sparse picks with a spline would imply accuracy between observations.
    prior = audit['before']['source']
    live = audit['after']['source']
    mobile = audit['after']['mobile']
    y = ys[1]
    x = outer
    pen.rectangle((x, y, x+width-1, y+h-1), fill='#1a1d22')
    peach = '#ffc08d'
    teal = '#63e7ce'
    for j, (title, colour) in enumerate([('实拍', LIGHT), ('调整前', peach), ('调整后', teal)]):
        point = x+66+300*j
        pen.ellipse((point, y+54, point+21, y+75), fill=colour)
        text(point+42, y+45, title, 34, colour)
    pts = audit['primary']+audit['second']
    screen = pts+prior['closest']+live['closest']
    x0, x1 = min(i[0] for i in screen), max(i[0] for i in screen)
    y0, y1 = min(i[1] for i in screen), max(i[1] for i in screen)
    scale = min((width-155)/(x1-x0), (h-285)/(y1-y0))
    def dot(p):
        return x+width*.5+(p[0]-(x1+x0)*.5)*scale, y+347+(p[1]-(y1+y0)*.5)*scale
    for start, a, b in zip(pts, prior['closest'], live['closest'], strict=True):
        for goal, colour in [(a, peach), (b, teal)]:
            pen.line((dot(start), dot(goal)), fill=colour, width=4)
            u, v = dot(goal)
            pen.ellipse((u-10, v-10, u+10, v+10), outline=colour, width=5)
        u, v = dot(start)
        pen.ellipse((u-5, v-5, u+5, v+5), fill=LIGHT)
    text(x+56, y+h-94, '每个白点对应实拍上的一处边缘。两色圆环标出最近的模型轮廓点。', 34, GREY)
    y = ys[2]
    pen.rectangle((x, y, x+width-1, y+h-1), fill='#1a1d22')
    text(x+55, y+48, '侧面投影平均偏差', 44, LIGHT, 'bold')
    text(x+width-56, y+59, '原图像素', 34, GREY, anchor='rt')
    for j, (title, a, b) in enumerate([
            ('第一组  /  6 点', prior['series'][0], live['series'][0]),
            ('第二组  /  6 点', prior['series'][1], live['series'][1]),
            ('12 点合计', prior['meanPx'], live['meanPx'])]):
        line = y+151+j*88
        text(x+56, line, title, 39, LIGHT)
        text(x+800, line, f'{a:.3f}', 49, peach, 'mono', 'rt')
        text(x+916, line, '→', 42, GREY)
        text(x+width-56, line, f'{b:.3f}', 49, teal, 'mono', 'rt')
    pen.line((x+56,y+429,x+width-56,y+429), fill='#41454e', width=2)
    text(x+56, y+475, '手机网格投影偏差   %.3f px       翼片行程   %d 个姿态' %
         (mobile['meanPx'], check['travel']['poses']), 38)
    text(x+56, y+557, '两组点都参与了选型，数值反映这个机位的贴合程度。', 34, GREY)
    text(x+56, y+614, '白模按原尺寸单独布光，反射纹只显示外侧端板。', 34, GREY)
    text(outer, 2735, '原始侧照  /  %s    •    第 %d 行     %d × %d px' %
         (sources['plate'], sources['row'], fw, fh), 35, GREY)
    text(xs[2]+width, 2735, '两列采用相同的机位、灯光、曝光和随机种子。', 35, GREY, anchor='rt')
    dst = work/'audit'/(label+'.webp')
    log = study/(label+'.json')
    before = get(log)['sha256'] if log.exists() else None
    data.update(code=code, cells=cells, file=dst.name, dimensions=board.size,
                sha256=publish(dst, board, before))
    write_json(log, data)
    assert get(log)['sha256'] == sha(dst)
    remove_sources(frames, temp)
    for path, digest in notes.items():
        assert not path.is_symlink() and sha(path) == digest
        path.unlink()
    assert not pending.is_symlink()
    pending.unlink()
    print('Front wing comparison', code, data['sha256'][:16], flush=True)


if __name__ == '__main__':
    plate(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
