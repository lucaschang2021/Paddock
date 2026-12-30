"""Resolve the two A526 nose revisions on the same 24 physical stations."""
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw
from forebody_wall_fit import setup, validated, inputs, fixed_sections, read, digest, mounted
from forebody_joint_plate import INK, LIGHT, GREY, SWATCH, style, publish, write_json


def run(root, stage):
    setup(root)
    from forebody_front_package import fingerprint, build
    from forebody_cap_charts import image_field, graph
    from tip_pair_study import exterior
    from geometry import periodic
    code = 'A526'
    report = validated(root, code)
    cap = read(root/'Checks/A526-Cap.json')
    c, raw = mounted(code)
    _, last, now, _ = inputs(root, code)
    a, b, d = raw[0], last[0], now[0]
    start = cap['step']['items'][0]
    end = report['step']['items'][0]
    assert fingerprint(a.data[0]) == start['baseline']
    assert fingerprint(b.data[0]) == start['net'] == end['baseline']
    assert fingerprint(d.data[0]) == end['net']
    assert end['net'] == read(root/'Checks/A526-Complete.json')['nose']['net']
    # Use two independent parameter inversions: the pole shift also moves
    # the location at which a fixed X intersects the forward spline.
    measured = {}
    # The original cap has its own small signed radius correction at
    # X=5..15 mm. Validate the no-thinning rule only for the subsequent
    # seat revision. Read the original dimensions without taking absolute
    # values or clipping its negative contributions to the total.
    initial = {}
    shell = build(a, 0)
    fixed_sections(initial, shell, shell, a.data[0][:,:,0].min())
    fixed_sections(measured, build(d, 0), build(b, 0), b.data[0][:,:,0].min())
    for seed, row in zip(initial['sections'], measured['sections'], strict=True):
        assert seed['setback'] == row['setback']
        row['middle'] = row['old']
        row['old'] = seed['old']
        row['totalDelta'] = row['new']-row['old']
        row['lastUpper'] = row.pop('upper')
        row['lastLower'] = row.pop('lower')
    prior = {q['setback']: q for q in start['sections']}
    for row, check in zip(measured['sections'], end['sections'], strict=True):
        s = row['setback']
        assert s == check['setback'] and abs(row['new']-check['new']) < .00005
        if s in prior:
            assert abs(row['old']-prior[s]['old']) < .00005
            assert abs(check['old']-prior[s]['new']) < .00005
        assert abs(row['middle']-check['old']) < .00005
    assert len(prior) == 22 and len(measured['sections']) == 24
    dst = stage/'audit'/'A526-NoseStations.webp'
    note = stage/'checks'/'A526-NoseStations.json'
    base = read(note) if note.is_file() else {}
    accent = SWATCH[code]
    im = Image.new('RGB', (3488, 2220), INK)
    pen = ImageDraw.Draw(im)
    pen.text((42,54),'A526', font=style(60,'bold'), fill=accent, anchor='lm')
    pen.text((265,54),'鼻尖下缘与翼座   /   三次截面记录', font=style(48,'bold'), fill=LIGHT, anchor='lm')
    pen.text((3448,59),'同一反射场   ·   正侧面   ·   近端 440 mm',font=style(30),fill=GREY,anchor='rm')
    span = 440.
    net = periodic(32,10)[0] @ exterior(a.data[0], np.linspace(.01,span,150))[0]
    top = .5*(net[:,:,1].min()+net[:,:,1].max())+676.*span/2200.
    for j, (item, tag) in enumerate([(a,'基线'),(b,'第一轮鼻肩调整'),(d,'当前鼻尖与下缘')]):
        x = 42+1142*j
        pen.text((x,147),'0%d    %s' % (j+1,tag),font=style(33,'bold'),fill=accent if j==2 else LIGHT,anchor='lm')
        stripes, grid = image_field(item.data[0],span,top)
        im.paste(stripes,(x,196))
        pen.text((x,919),'截面网格    /    轴向间距 20 mm',font=style(26),fill=GREY,anchor='lm')
        im.paste(grid,(x,959))
    graph(im, c, a, d, accent)
    pen.text((48,1700),'实拍同列测厚偏差   /   原图像素',font=style(32,'bold'),fill=LIGHT,anchor='lm')
    first, final = (report['lip'][s]['paired'] for s in ['before','after'])
    for j, k in enumerate(first):
        y = 1780+j*74
        brief = '正侧照' if k == 'profile' else k
        pen.text((48,y),brief,font=style(31),fill=GREY,anchor='lm')
        pen.text((565,y),'%d 列' % first[k]['all']['n'],font=style(28),fill=GREY,anchor='lm')
        pen.text((748,y),'%.3f  →  %.3f' % (first[k]['all']['mae'],final[k]['all']['mae']),
                 font=style(34,'mono'),fill=LIGHT,anchor='lm')
    pen.text((2335,1700),'厚度   /   mm',font=style(32,'bold'),fill=LIGHT,anchor='lm')
    for j, key in enumerate(['距鼻尖','基线','第一轮','当前']):
        pen.text((2335+275*j,1768),key,font=style(27),fill=GREY,anchor='lm')
    table = {r['setback']:r for r in measured['sections']}
    for j, s in enumerate((10., 52., 70., 160.)):
        for col, key in enumerate(('setback', 'old', 'middle', 'new')):
            pen.text((2335+275*col,1826+j*49), '%.2f'%table[s][key], font=style(35,'mono'),
                     fill=accent if col==3 else LIGHT, anchor='lm')
    pen.line((42,2040,3446,2040),fill='#525861',width=2)
    delta = report['lip']['change']
    pen.text((44,2097),'左表对照第一轮和当前模型。中图按基线计算，右表取自 24 个相同位置的截面。',font=style(29),fill=GREY,anchor='lm')
    pen.text((44,2150),'在第一轮基础上检查 %d 个截面，最大增厚 %.3f mm，距鼻尖 %.1f mm。' %
             (delta['count'],delta['thickest'],delta['at']),font=style(29),fill=GREY,anchor='lm')
    pen.text((3446,2148),end['net'][:16].upper(),font=style(31,'mono'),fill=accent,anchor='rm')
    measured.update(code=code, after=end['net'], old=start['baseline'], middle=start['net'],
                    script=digest(Path(__file__)), file=dst.name, dimensions=list(im.size),
                    sha256=publish(dst, im, base.get('sha256')))
    write_json(note, measured)
    print(code, '24 stations', table[52.], measured['sha256'])


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]))
