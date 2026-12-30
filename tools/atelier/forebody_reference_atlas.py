"""Assemble the two independent eleven-car photographic reviews.

Preserve the previous signed charts. Never resample the source to force
alignment with an element of the body. The reference pixels remain in
the local inspection folder, outside the shipped application.
"""
from pathlib import Path
import sys

from PIL import Image, ImageDraw

from forebody_joint_plate import sha, get, style, publish, write_json, SWATCH, LIGHT, GREY, INK
from grid import GRID

HERE = Path(__file__).resolve().parent
CARS = tuple(c.code.replace(' ', '-') for c in GRID)
LINE = '#343940'
GOLD = '#ffbd55'
AQUA = '#6ef6ec'


class Review:
    def __init__(self, work, name, inputs, columns, width, height):
        self.work = work
        self.study = work/'checks'
        self.audit = work/'audit'
        self.name = name
        self.sources = dict(chart=sha(Path(__file__)), **{n: sha(self.study/(n+'.json')) for n in inputs})
        self.notes = {}
        self.cells = {}
        self.w, self.h = width, height
        self.gap, self.pad, self.lead = 18, 46, 326
        self.top = 246
        self.stride = height+44
        self.columns = columns
        dim = self.x(len(columns))+self.pad-self.gap, self.top+len(CARS)*self.stride+74
        self.image = Image.new('RGB', dim, INK)
        self.d = ImageDraw.Draw(self.image)
        self.label(self.pad, 48, 'PADDOCK   /   ATELIER     +     2026', 24, GREY, 'mono')
        self.label(dim[0]-self.pad, 48, '11   /   11', 24, LIGHT, 'mono', 'ra')
        self.d.line((self.pad, 96, dim[0]-self.pad, 96), LINE, 2)
        for j, name in enumerate(columns):
            self.label(self.x(j), self.top-52, name, 29, LIGHT, 'bold')

    def label(self, x, y, s, px, colour=LIGHT, weight='regular', anchor='la'):
        f = style(px, weight)
        box = self.d.textbbox((x, y), s, font=f, anchor=anchor)
        assert box[0] >= 0 and box[2] < self.image.width and box[3] < self.image.height, s
        self.d.text((x, y), s, font=f, fill=colour, anchor=anchor)

    def x(self, i):
        return self.lead+i*(self.gap+self.w)+(36 if i >= 2 else 0)

    def heading(self, title, legend):
        self.label(self.pad, 120, title, 45, LIGHT, 'bold')
        self.label(self.image.width-self.pad, 135, legend, 27, GREY, anchor='ra')
        self.label(self.pad, self.top-52, '车型', 29, GREY, 'bold')

    def row(self, code, details):
        self.code = code
        top = self.top+CARS.index(code)*self.stride
        self.y = top
        self.label(self.pad, top+6, code, 44, SWATCH[code], 'bold')
        for j, item in enumerate(details):
            self.label(self.pad, top+84+j*47, item, 25, GREY)
        self.d.line((self.pad, top+self.h+21, self.image.width-self.pad, top+self.h+21), LINE, 2)
        self.cells[code] = []

    def tile(self, frame):
        assert frame.size == (self.w, self.h)
        cell = self.cells[self.code]
        x = self.x(len(cell))
        self.image.paste(frame, (x, self.y))
        cell.append([x, self.y, self.w, self.h])

    def save(self, foot):
        assert tuple(self.cells) == CARS == tuple(self.notes)
        assert all(len(v) == len(self.columns) for v in self.cells.values())
        self.label(self.pad, self.image.height-67, foot, 26, GREY)
        path = self.audit/(self.name+'.webp')
        receipt = self.study/(self.name+'.json')
        assert receipt.exists() == path.exists()
        previous = get(receipt) if receipt.is_file() else None
        note = dict(file=path.name, dimensions=list(self.image.size), sources=self.sources,
                    cars=self.notes, cells=self.cells)
        if previous and dict(previous, sha256=None) == dict(note, sha256=None):
            assert sha(path) == previous['sha256']
            return previous
        note['sha256'] = publish(path, self.image, previous['sha256'] if previous else None)
        write_json(receipt, note)
        print(self.name, self.image.size, note['sha256'], flush=True)
        return note

def trace(pic, box, zone, before, survey):
    """Two predictions at half-pixel X. Omit hidden/unknown pick markers."""
    x, y, w, h = box
    image = pic.resize((w*4, h*4), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(image)
    for curve, ink, dash in ((before['curves'][zone], AQUA, False), (survey['curves'], GOLD, True)):
        x0, hi, low = curve
        assert len(hi) == len(low)
        for edge in (hi, low):
            points = [(round(4*(x0+i*.5-x)), round(4*(t-y))) for i, t in enumerate(edge)]
            for start in range(0, len(points)-1, 20 if dash else len(points)):
                segment = points[start:start+(12 if dash else len(points))]
                draw.line(segment, fill='#17191b', width=7, joint='curve')
                draw.line(segment, fill=ink, width=4, joint='curve')
    for k, block in before['groups'].items():
        if block['item'] != zone:
            continue
        for a, b, _, _, state in survey[k]:
            if state == 'clear':
                u, v = round(4*(a-x)), round(4*(b-y))
                draw.ellipse((u-6, v-6, u+6, v+6), '#ffffff', '#111215', width=2)
    return image.resize((2*w, 2*h), Image.Resampling.LANCZOS)


def arc_report(work):
    sheet = Review(work, 'ArcStudy', ('InstalledSight', 'ArcPose'),
                   ('侧照    鼻锥与前翼', '投影    鼻锥', '侧照    驾驶舱上缘', '投影    Halo'), 640, 300)
    sheet.heading('轮心与轮胎外缘    侧面比对', '青色实线    轮心正投影        琥珀虚线    胎弧透视        白点    两组机位均可读的实拍位置')
    a, b = (get(sheet.study/(name+'.json')) for name in ('InstalledSight', 'ArcPose'))
    assert a['mesh'] == b['mesh'] and b['source'] == sheet.sources['InstalledSight']
    assert b['examiner'] == sha(HERE/'forebody_arc_survey.py')
    sheet.sources.update(mesh=b['mesh'], projection=b['examiner'])
    for code in CARS:
        first, second = a['cars'][code], b['cars'][code]
        path = work.parent/'shared/reference'/first['file']
        assert path.name == second['file'] and sha(path) == first['sha256'] == second['sha256']
        groups = second['survey']
        delta = second['tips'][1][0]-second['tips'][0][0]
        def line(k, label):
            zone = groups[k]
            first, last = (zone[j] for j in ('orthographic', 'perspective'))
            assert first['count'] == last['count'] and last['count'] > 0
            return f"{label}  {first['mae']:.2f} / {last['mae']:.2f}"
        sheet.row(code, [line('nose', '鼻锥'), line('halo', 'Halo'), f'鼻尖 Δx   {delta:+.1f} px'])
        note = sheet.notes[code] = dict(file=path.name, sha256=first['sha256'], row=second['row'],
                                        shift=round(delta, 4), windows={})
        with Image.open(path) as photo:
            for key in ('nose', 'halo'):
                x0, high, low = first['curves'][key]
                x = 880 if key == 'nose' else min(874, max(0, round(x0)-16))
                i = max(0, round(2*(x-x0)))
                y = max(0, round((min(high[i:])+max(low[i:])-150)*.5))
                y = min(y, (300 if path.name == 'test-1.jpg' else 250)-150)
                box = x, y, 320, 150
                region = photo.crop((x, y+second['row'], x+320, y+150+second['row'])).convert('RGB')
                sheet.tile(region.resize((640, 300), Image.Resampling.LANCZOS))
                sheet.tile(trace(region, box, key, first, groups[key]))
                note['windows'][key] = dict(box=list(box), **{m: groups[key][m] for m in ('orthographic','perspective')})
    return sheet.save('左列为共同可读点的平均绝对偏差，依次列出正投影与透视的原图像素值。鼻尖 Δx 表示换机位后的水平投影变化。轮廓包含被车轮和翼片遮挡的部分。')

def roof_report(root, work):
    sheet = Review(work, 'Inlets', ('InstalledHeads', 'Secondary'),
                   ('主机位    实拍', '主机位    车模', '第二机位    实拍', '第二机位    车模'), 672, 448)
    sheet.heading('进气口与车顶机械件', '11 辆基础车    /    22 组照片与 Cycles 对照')
    data, secondary = (get(sheet.study/(name+'.json')) for name in ('InstalledHeads', 'Secondary'))
    assert data['mesh'] == secondary['mesh']
    sheet.sources.update(mesh=data['mesh'], tool=sha(HERE/'forebody_lip_camera.py'),
                         panel=sha(HERE/'forebody_lip_chart.py'), lens=sha(HERE/'forebody_tip_lens.py'))
    for entry in data['cars']:
        code, profile = entry['code'], entry['surface']
        src = sheet.study/(code+'-RoofStudy.json')
        report = get(src)
        binding = get(root/'Checks'/(code+'-Surface.json'))
        b = report['sources']
        path = sheet.audit/report['file']
        assert b['quality'] == 'print' and b['code'] == report['code'] == code
        assert b['current'] == binding['sha256'] == sha(root/(code+'-Surface.blend'))
        assert b['parent'] == binding['fairing']['parent']
        assert sha(path) == report['sha256'] and path.stem == src.stem
        assert b['tool'] == sheet.sources['tool'] and b['chart'] == sheet.sources['panel']
        assert b['lens'] == sheet.sources['lens']
        assert b['reverse'] == secondary['cars'][code]['lens']
        assert len(b['photos']) == 2
        for filename, digest in b['photos'].items():
            assert sha(work.parent/'shared/reference'/filename) == digest
        stats = b['profile']
        tips = profile['tips']
        assert stats['span'] == profile['span'] and stats['windows'] == len(profile['windows'])
        assert len(tips) == len(profile['contact']) == 3 and abs(tips[1][2]-tips[0][2]-stats['spacing']) < .001
        assert all(len(v['frames']) == 2 for v in report['shots'].values())
        sheet.row(code, [f"横杆   {stats['span']:g} mm", f"前探针间距   {stats['spacing']:g}",
                         f"镜窗   {stats['windows']} 处", '基座   3 处'])
        with Image.open(path) as plate:
            assert list(plate.size) == report['dimensions']
            for key in ('PrimaryPhoto','Primary1','AlternatePhoto','Alternate1'):
                x, y, w, h = report['cells'][key]
                assert w*2 == h*3 and x+w <= plate.width and y+h <= plate.height
                tile = plate.crop((x, y, x+w, y+h)).convert('RGB')
                sheet.tile(tile.resize((sheet.w, sheet.h), Image.Resampling.LANCZOS))
        sheet.notes[code] = dict(study=sha(src), file=path.name, sha256=report['sha256'],
                                profile=stats, photos=list(b['photos']), current=b['current'])
    return sheet.save('横杆跨度、前排探针横向间距均为车模尺寸，单位为毫米。镜窗统计可见光学开口。实拍与车模的赛站、轮胎姿态、曝光和驾驶员装备可能有差异。')


if __name__ == '__main__':
    tag, folder, output = sys.argv[1:]
    assert __debug__ and tag in ('arc','roof')
    root, work = Path(folder).resolve(), Path(output).resolve()
    assert work.name == 'latest' and root.name == 'Forebody'
    if tag == 'arc':
        arc_report(work)
    else:
        roof_report(root, work)
