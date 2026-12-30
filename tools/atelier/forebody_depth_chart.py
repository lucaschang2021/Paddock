"""Make a registered elevation and section ledger from a single clay scene."""
from pathlib import Path
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

from forebody_depth import design, envelope, mobile, compare
from forebody_joint_plate import INK, GREY, LIGHT, SWATCH, style, sha, get, publish, remove_sources, write_json

COLUMNS = (35, 160, 300, 600, 850, 1136, 1450, 1700, 2100)
BANDS = (35, 235, 425, 710, 1090, 1450, 1700, 2100)
LABELS = ('完整装配', '隐藏前轮、前轮立柱与悬架', '再隐藏前翼总成', '设计曲面与成品截面')
ACCENT = '#7ce0cb'
SOFT = '#8999a7'


def plate(outline, registered, axle, residuals):
    # The two renders and the drawing have exactly the same framing.
    # The dimensions are from the B-spline surface, not from this raster.
    w, h = 2688, 1056
    im = Image.new('RGB', (w, h), '#171b20')
    pen = ImageDraw.Draw(im)
    px = w/3528.
    def x(d): return int(round(w-(120.+d)*px))
    def y(z): return int(round(h*.5+(552.-z)*px))
    def text(xy, s, size=26, color=LIGHT, anchor='lm', weight='regular'):
        pen.text(xy, s, font=style(size, weight), fill=color, anchor=anchor)
    def dashed(x0, a, b, c=SOFT):
        for t in range(a, b, 12):
            pen.line((x0, t, x0, min(t+5, b)), c, 2)
    rows = {v['d']:v for v in registered}
    def height(row, key):
        b, t, _ = row[key]
        return t-b
    # The table sits aft of the last section. It never covers the trace.
    pad = 44
    text((pad, 65), '纵向测站', 35, LIGHT, 'lm', 'bold')
    text((878, 68), 'mm', 28, GREY, 'rm', 'mono')
    columns = (154, 330, 514, 698, 878)
    for u, name in zip(columns, ('距鼻尖', '曲面高度', '白模高度', '手机高度', '曲面宽度')):
        text((u, 155), name, color=GREY, anchor='rm')
    pen.line((pad, 193, 917, 193), '#44505c', 2)
    for j, d in enumerate(COLUMNS):
        v = rows[d]
        r = 239+60*j
        s = [str(d)]+[f'{height(v,k):.2f}' for k in ('cad','clay','mobile')]+[f'{v["cad"][2]:.2f}']
        for i, (u, word) in enumerate(zip(columns, s)):
            text((u, r), word, 32, ACCENT if i == 1 else LIGHT, 'rm', 'mono')
        pen.line((pad, r+30, 917, r+30), '#2d363f', 1)
    text((pad, 826), '全部测站的最大高度差', 25, GREY)
    for n, key in enumerate(('clay', 'mobile')):
        entry = residuals[key]['depth']
        text((pad, 883+n*54), ('白模','手机')[n])
        text((384, 883+n*54), f'{entry["maxMM"]:.3f} mm', 30, LIGHT, 'rm', 'mono')
        text((468, 883+n*54), f'距尖端 {entry["setbackMM"]:g} mm', 25, GREY)
    pen.line((935, 54, 935, 1010), '#3c4651', 2)
    for z in range(0, 901, 100):
        pen.line((1030, y(z), w-55, y(z)), '#28323b' if z else '#778694', 1 if z else 2)
    text((1032, 66), '正侧投影', 35, LIGHT, 'lm', 'bold')
    text((w-55, 66), 'X  /  Z     1 : 1', 29, GREY, 'rm', 'mono')
    text((w-55, 120), '距鼻尖  /  mm', 26, GREY, 'rm')
    for d in BANDS:
        dashed(x(d), 212, y(0))
    upper = [(x(d), y(z)) for d, _, z in outline]
    lower = [(x(d), y(z)) for d, z, _ in outline]
    pen.polygon(upper+lower[::-1], fill='#243a3b')
    pen.line(upper, ACCENT, 4)
    pen.line(lower, ACCENT, 4)
    # Mark the front axle using the measured registration of this car.
    dashed(x(axle), 142, y(0), '#dbab70')
    text((x(axle), y(0)+50), '前轴', 24, '#efbf8a', 'mm')
    text((w-55, y(0)+50), 'Z = 0', 26, SOFT, 'rm', 'mono')
    for d in BANDS:
        t = x(d)
        v = rows[d]
        b, a = map(y, v['cad'][:2])
        text((t, 182), str(d), 28, GREY, 'mm', 'mono')
        pen.line((t, a, t, b), '#c5ebdf', 2)
        for r in (a, b):
            pen.ellipse((t-5, r-5, t+5, r+5), fill=LIGHT)
        text((t, a-32), f"{height(v, 'cad'):.1f}", 29, LIGHT, 'mm', 'mono')
    text((1032, 120), '青线为上下外廓，白字为垂直高度', 24, GREY)
    return im


def section(root, work, code, mesh, source):
    # Use exactly the binary that is distributed to the phone.
    from edition import ASSETS, TRACK
    path = ASSETS/'Atelier.mesh'
    assert TRACK and sha(path) == source['mobile']
    origin, d, cad, outline = design(root, code)
    assert abs(origin-mesh['datum']) < .002
    assert mesh['stations'] == d.tolist()
    checks = root/'Checks'
    data = get(checks/(code+'-Complete.json'))
    assert mesh['net'] == data['nose']['net'] and source['step'] == data['sha256']
    registration = work/'checks'/(code+'-Register.json')
    assert sha(registration) == get(checks/(code+'-Surface.json'))['sources']['register']
    axle = -origin-get(registration)['shift']*1000
    assert 1150. < axle < 1350.
    clay = np.asarray(mesh['clay'])
    v, f = mobile(path, code)
    assert abs(v[:, 0].min()-origin) <= .06251
    mobile_sections = envelope(v, f, origin+d)
    result = {}
    for key, actual in [('mobile', mobile_sections), ('clay', clay)]:
        assert actual.shape == cad.shape and np.all(actual[:, 1] > actual[:, 0])
        result[key] = compare(d, cad, actual)
        for name, limit in [('depth', 1.), ('upper', 1.), ('lower', 1.), ('span', 3.)]:
            assert result[key][name]['maxMM'] < limit, (key, code, name, result[key])
    records = [dict(d=float(x), cad=a.tolist(), clay=b.tolist(), mobile=c.tolist())
               for x,a,b,c in zip(d, cad, clay, mobile_sections, strict=True)]
    return records, outline, float(axle), result

def compose(root, work, data):
    shots, source = data['shots'], data['sources']
    code = source['code']
    assert source['surface'] == get(root/'Checks'/(code+'-Surface.json'))['sha256']
    for name, signature in source['authors'].items():
        assert Path(name).name == name and sha(Path(__file__).with_name(name)) == signature
    main, stripped = shots['0'], shots['1']
    assert main['rig'] == stripped['rig'] == shots['2']['rig']
    assert not main['hidden'] and len(stripped['hidden']) >= 4
    extra = set(shots['2']['hidden'])-set(stripped['hidden'])
    assert len(extra) == 2 and set(stripped['hidden']) < set(shots['2']['hidden'])
    assert all(any(label in name for name in extra) for label in ('02 • Front wing','Rolled returns'))
    test = source['mode'] == 'test'
    label = 'DepthTest' if test else code+'-Depth'
    dest = work/'audit'/(label+'.webp')
    record = work/'checks'/(label+'.json')
    old = get(record) if record.is_file() else None
    if old:
        assert old['file'] == dest.name and sha(dest) == old['sha256']
    rig = main['rig']
    width, height = rig['width'], rig['height']
    assert (width, height) == ((1232, 484) if test else (2688, 1056))
    assert abs(rig['span']-3.528) < 1.e-6
    path = work/'profile'
    consumed, originals = {}, []
    for i in range(3):
        shot = shots[str(i)]
        f = path/shot['file']
        pkt = get(f.with_suffix('.json'))
        assert f.name == 'Depth-'+str(i)+'.png' and sha(f) == shot['sha256'] == pkt['sha256']
        assert pkt['signature'] == dict(sources=source, rig=rig, i=i, hidden=shot['hidden'])
        with Image.open(f) as im:
            assert im.size == (width, height)
            originals.append(im.convert('RGB'))
        consumed[f.name] = shot['sha256']
    co = [np.asarray(im.resize((504, 198)), dtype=np.int16) for im in originals]
    mask = np.max(abs(co[0]-co[1]), axis=-1) > 20
    assert .017 < mask.mean() < .32
    # A strong difference should be visible over the front axle and
    # very little change on the empty background above the car.
    rows, outline, axle, error = section(root, work, code, data['mesh'], source)
    centre = int(round(504-(120+axle)/7))
    assert mask[97:147, centre-34:centre+34].mean() > .22 and mask[:20].mean() < .02
    swept = np.max(abs(co[1]-co[2]), axis=-1) > 20
    assert swept[116:174,370:492].mean() > .16 and swept[:20].mean() < .02
    diagram = plate(outline, rows, axle, error)
    if test:
        diagram = diagram.resize((width, height), Image.Resampling.LANCZOS)
    gap, pad, top, foot = 16, 48, 204, 104
    sheet = Image.new('RGB', (pad*2+width*4+gap*3, top+height+foot), INK)
    draw = ImageDraw.Draw(sheet)
    right = sheet.width-pad
    color = SWATCH[code]
    draw.text((pad, 62), code+'    /    鼻锥与前舱', font=style(47, 'bold'), fill=LIGHT, anchor='lm')
    draw.text((right, 63), 'PADDOCK    /    ATELIER     2026', font=style(30,'mono'),
              fill=color, anchor='rm')
    draw.line((pad, 117, right, 117), '#525963', 2)
    cells = []
    for j, im in enumerate(originals+[diagram]):
        x0 = pad+(width+gap)*j
        draw.text((x0, 159), f'0{j+1}    '+LABELS[j], font=style(33, 'bold'),
                  fill=LIGHT if j == 0 else color, anchor='lm')
        sheet.paste(im, (x0, top))
        cells.append([x0, top, width, height])
    caption = ('前三图同机位、同照明。第四图按相同比例绘制。高度为垂直外廓间距，'
               '宽度为车身横向跨度。各数值只反映模型，不代表实车测量。')
    draw.text((pad, top+height+50), caption, font=style(28), fill=GREY, anchor='lm')
    draw.text((right, top+height+50), f'{len(rows)}   /   {rig["samples"]} spp',
              font=style(27, 'mono'), fill=color, anchor='rm')
    note = dict(code=code, file=dest.name, sources=source, shots=shots,
                cells=cells, dimensions=list(sheet.size), axleMM=axle, net=data['mesh']['net'],
                sections=rows, errors=error, changedFraction=float(mask.mean()), wingFraction=float(swept.mean()))
    note['sha256'] = publish(dest, sheet, None if not old else old['sha256'])
    write_json(record, note)
    assert get(record) == note and sha(dest) == note['sha256']
    remove_sources(path, consumed)
    print(label, 'slices', len(rows), 'vertical max mm', *[round(v['depth']['maxMM'], 4)
                                                           for v in error.values()], flush=True)


if __name__ == '__main__':
    source, folder = map(lambda p: Path(p).resolve(), sys.argv[1:])
    assert __debug__ and source.name == 'Forebody'
    assert folder == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(source, folder, json.loads(sys.stdin.buffer.read()))
