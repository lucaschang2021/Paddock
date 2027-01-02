"""Build a light, offline sponsor inspection book using the existing verified files."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
from urllib.parse import quote

from PIL import Image
from forebody_w17_compare import align, reference, track_frames

HERE = Path(__file__).resolve().parent
ART = HERE.parents[1]/'Paddock/Resources/Track/Stills'
KEY = '<meta name="generator" content="Paddock / Registration">'
VIEWS = ('cockpit', 'side', 'feature')
TITLES = {
    'RB22': ('红牛', 'ORACLE', '侧箱外壁只保留一行 ORACLE。斜俯视时检查两侧蓝色菱纹，以及靠近座舱的 ROKT。'),
    'W17': ('梅赛德斯', 'PETRONAS', '对照巴林测试实拍，检查进气口旁的 Microsoft、青绿线下方的 PETRONAS 和两端翼板小字。保留 63 号车的比赛标识。'),
    'MCL40': ('迈凯伦', 'Gemini · allwyn', '两侧的彩星都放在 G 前。检查进气肩部的 Cisco，以及前胎后方 DP WORLD 的末字母。'),
    'FW48': ('威廉姆斯', 'ATLASSIAN · Gulf', '接顺引擎盖上的字母和图形。圆标避开侧箱上沿，从斜上方看不再分成两段。'),
    'A526': ('阿尔派', 'BWT · eni', 'BWT 向车头移 58 毫米、上移 25 毫米，保留蓝色肩部的收边。eni 沿着引擎盖上方弧面展开。'),
    'VCARB-03': ('小红牛', 'Ford Racing · Cash App', '让 Ford 标志和下方的 RACING 落在一块连续的曲面上。检查肩部的绿色残印。'),
    'VF-26': ('哈斯', 'HAAS · GR', '背鳍上的 G 与 R 在红黑交界处相接。检查黑色斜体 HAAS 和驾驶舱两侧的白漆。'),
    'R26': ('奥迪', 'Revolut', '保留外壁的 Revolut 和红银交界，检查肩部凹槽上多出来的黑色笔画。'),
    'SF-26': ('法拉利', 'ZYN · IBM', 'IBM 和 ZYN 分列车身接缝两侧。检查 IBM 的横纹，以及下方留出的意大利三色线。'),
    'MAC-26': ('凯迪拉克', 'TWG', '分别检查黑白两侧的字标、钛灰色带和高光里残留的轮廓。'),
    'AMR26': ('阿斯顿·马丁', 'ASTON MARTIN · aramco', '检查背鳍字标末端、侧箱肩部和两根底板支架之间的 Cognizant。'),
}


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    with p.open('rb') as f:
        return sha256(f.read()).hexdigest()


def pane_x(frame, rect, shadow=False):
    """Locate the centre of the four colour panes on the 1200 px photo grid."""
    left, top, right, bottom = rect
    runs = []
    for x in range(left, right):
        marked = 0
        for y in range(top, bottom):
            pixel = frame.getpixel((x, y))[:3]
            # Reject silver reflections and isolated dark JPEG specks.
            marked += max(pixel) > (41 if shadow else 74) and max(pixel)-min(pixel) > (23 if shadow else 36)
        if marked >= 3:
            if not runs or x-runs[-1][-1] > 2:
                runs.append([])
            runs[-1].append(x)
    panes = max(runs, key=len)
    assert 10 <= len(panes) <= 25
    return (panes[0]+panes[-1]+1)*.5


def pane_readings(atlas, shot, prior, final):
    with Image.open(atlas) as sheet, Image.open(prior) as old, Image.open(final) as car:
        frames = (sheet.crop((0, shot['top'], 1200, shot['top']+shot['height'])).convert('RGB'),
                  align(old.convert('RGB')), align(car.convert('RGB')))
    values = []
    for area in ((379, 66, 448, 92), (1005, 221, 1050, 250)):
        values.append([pane_x(f, area) for f in frames])
    return values


def circuit_panes(work, plate, shot):
    with Image.open(plate) as sheet:
        real = sheet.crop((0, shot['top'], 1200, shot['top']+shot['height'])).convert('RGB')
    frames = track_frames(work, real)
    # In the initial wrap both green and yellow face away from the sun.
    # Restrict that one sample to the shadow beside the M, to avoid sky
    # and specular streaks. All six readings include every coloured pane.
    cover = [pane_x(im, (410,66,436,81), True) if i == 1
             else pane_x(im, (408,66,449,86)) for i, im in enumerate(frames)]
    wing = [pane_x(im, (1004,219,1058,245)) for im in frames]
    return [cover, wing]


# Calibration sources are independent of all renders and geometry.
TARGETS = {
    'test-1.jpg': ('5263f2d7c12a2e7e911727f67e7069e113230b958c24fb91105915cfaee2ef09',
                   {0: 'RB22', 600: 'MCL40', 900: 'VF-26', 1200: 'SF-26'}),
    'test-2.jpg': ('177938c739288adfb9824caffacf376b45332df2e0db9e02b68be0fef0f2528d',
                   {0: 'MAC-26', 250: 'VCARB-03', 500: 'AMR26', 750: 'FW48',
                    1000: 'R26', 1250: 'A526'}),
}

# Read the visible ends and vertical extent of each transfer on the
# 1200px photo grid. These are visual estimates, not world coordinates.
# A shared pair of identical estimated bounds still requires two distinct
# exposures. e.g. deleting an inboard fragment leaves the outside intact.
# Use the word alone for ATLASSIAN, the complete lock-up for Gemini.
BORDER = {
    'RB22': [
        ('ORACLE', 387, (414,143,621,214), (414,143,619,214)),
        ('Red Bull', 278, (311,132,439,168), (311,133,438,169)),
    ],
    'MCL40': [
        ('Gemini', 261, (312,93,443,121), (308,94,446,121), (314,94,443,121)),
        ('allwyn', 194, (460,53,529,71), (469,56,535,71), (462,55,530,70)),
        ('DP WORLD', 228, (752,152,844,166), (751,152,844,167), (745,150,830,164)),
    ],
    'VF-26': [
        ('HAAS', 406, (372,135,615,225), (382,132,607,224)),
        ('GR', 333, (242,57,437,141), (253,55,441,132), (243,58,437,131)),
    ],
    'SF-26': [
        ('IBM', 185, (476,115,519,131), (476,114,509,125), (475,116,513,131)),
        ('ZYN', 185, (541,117,574,128), (550,118,577,127), (544,118,575,127)),
        ('Shell', 195, (509,146,569,195), (509,147,569,196)),
    ],
    'MAC-26': [
        ('TWG', 331, (438,118,585,195), (442,119,586,197)),
        ('Cadillac', 227, (717,103,810,122), (717,103,810,122)),
    ],
    'VCARB-03': [
        ('Ford Racing', 185, (347,128,406,161), (353,134,406,166), (349,126,403,155)),
        ('Cash App', 226, (531,92,610,109), (530,92,608,109)),
        ('VISA', 326, (437,135,585,201), (441,138,582,197)),
    ],
    'AMR26': [
        ('ASTON MARTIN', 223, (245,75,338,84), (257,78,343,87), (255,77,335,86)),
        ('aramco', 315, (408,126,571,181), (410,123,574,181)),
        ('Cognizant', 205, (655,182,727,197), (656,183,729,195), (674,184,733,194)),
    ],
    'FW48': [
        ('ATLASSIAN', 310, (306,87,465,107), (296,87,461,106), (307,88,464,106)),
        ('Gulf', 181, (318,130,358,168), (317,130,354,165), (314,124,350,158)),
        ('KOMATSU', 287, (372,163,517,188), (372,167,519,188)),
    ],
    'R26': [
        ('Revolut', 268, (453,129,575,157), (451,129,574,157)),
        ('Audi', 187, (389,58,444,78), (387,61,442,78)),
    ],
    'A526': [
        ('BWT', 296, (380,145,536,197), (374,147,527,197), (387,148,540,194)),
        ('eni', 238, (340,52,440,88), (334,58,431,90), (340,55,439,88)),
    ],
}

# Bind estimates to both calibrated exposures and the original test sheet.
# A replacement image requires another reading.
PAIR_STAMPS = {
    'RB22': '85e84ffef3920f0bd64c407f02244d7f8868caffc454a66364e035c30d111527',
    'MCL40': 'af0a9250d22a6f458d3d66f96e866a0d99fdf2ee3ee5e6066f9055c4cf5f0b80',
    'FW48': '382d193f796d49d2cfdd84c532a45ae82c7c97094ea10b6b773702730bd99d9a',
    'A526': '6bc03b10daf7566a864ace6692518c264fd0c8cb32e6c1a2e8a8d69ee71d5b04',
    'VCARB-03': '2ac71d8f479c88e4a3fbc7e99eea69ae5ce1db20152c88e06ec854d04403eb33',
    'VF-26': 'ad19b00608d4c595647fdb6740aa1fda422d9026e6ad07ccfb5c67dd24ab3d5c',
    'R26': '6a17e732c3e7dc5df2e023cf0c8acd70649ae3fcff9179d9f904c9e0ca835c17',
    'SF-26': 'ae7be26d52cde6c27f55217fd3d6268f68f776198747d2dbc7e97e804f763725',
    'MAC-26': '68065c091e7420f581146768845cfa7706ed9ba77f3cc47abd2f8b67a0fa347a',
    'AMR26': '2ac874db862469923b98d0c52fbe7a3db9c5236e413f28fc73e1c974c92b6fbc',
}


def reference_marks(plate, shot, code):
    source, rows = TARGETS[plate.name]
    assert sha(plate) == source
    assert code == rows[shot['top']]
    return [[name, (y0+y1)/2, span, [(x0+x1)/2]]
            for name,span,(x0,y0,x1,y1),*_ in BORDER[code]]


def calibrated_marks(code, pose, plate):
    fingerprint = sha256((sha(plate)+pose['pair']).encode('ascii')).hexdigest()
    assert fingerprint == PAIR_STAMPS[code], 'Recheck the matching photographs for '+code
    entries = []
    for name,span,a,b,*rest in BORDER[code]:
        frames = [a,b,rest[0] if rest else b]
        assert all(0 <= x < u < 1200 and 0 <= y < v < 300
                   for x,y,u,v in frames)
        across = [(x+u)/2 for x,_,u,_ in frames]
        vertical = [(y+v)/2 for _,y,_,v in frames]
        entries.append([name, vertical[0], span, across, vertical])
    return entries


def w17_centres(plate, prior, final, panes, old_ticket, new_ticket, track_panes):
    """These extents are tied to three exposures at each of two angles.

    For white type read both ends, including symbols, on the 1200 px photo
    grid. Do not derive locations from the logo placement parameters. A
    fresh camera, retouch or render invalidates the hand readings.
    """
    assert [sha(p) for p in (plate, prior, final, old_ticket, new_ticket)] == [
        '5263f2d7c12a2e7e911727f67e7069e113230b958c24fb91105915cfaee2ef09',
        'd664c1f7ae1f183f83d8d9aa68b69f329bbf6d7103c1ebf128515c3daea43316',
        '67772b866cb326886ecda20ef1c5f001764ce28386c6c0cdb9c5f1253c90edd6',
        '76fcc6796faafac789189e5bcb55f7673e37fc9fbaa61e835a35fd30b9310c1a',
        '53ed36cd63aa93f668b754f51ba5a5124c64118829c83c4c28bf32ba4fc2f31c']
    # Centre of crop (y), width, real, circuit before / after, studio before / after.
    rows = [
        ('Snapdragon', 95, 196, (33,122), (37,124), (33,122), (26,113), (22,111)),
        ('CrowdStrike · 尾翼', 119, 196, (33,118), (36,124), (34,119), (25,112), (23,107)),
        ('SOLERA', 103, 196, (380,456), (389,464), (382,457), (362,439), (357,434)),
        ('TeamViewer', 131, 236, (405,506), (449,560), (407,506), (430,538), (386,487)),
        ('PETRONAS', 194, 263, (381,533), (383,532), (383,533), (369,524), (369,524)),
        ('AMD', 106, 176, (563,596), (564,598), (564,596), (544,577), (544,575)),
        ('nu · Halo', 116, 179, (723,742), (725,743), (724,743), (694,712), (693,712)),
        ('Signify', 210, 192, (640,708), (640,705), (642,707), (635,701), (636,704)),
        ('AMG', 150, 196, (734,806), (734,806), (733,806), (710,782), (710,781)),
        ('IWC', 209, 183, (1017,1069), (1018,1070), (1017,1068), (1008,1060), (1007,1058)),
        ('Einhell', 203, 175, (1082,1134), (1085,1130), (1082,1133), (1058,1102), (1053,1103)),
        ('CrowdStrike · Halo', 91, 165, (627,672), (646,678), (626,672), (624,651), (605,647)),
    ]
    def read_marks(indices, tiles):
        marks = [[name, y, span, [sum(boxes[i])/2 for i in indices]]
                 for name,y,span,*boxes in rows]
        marks.insert(2, ['Microsoft · 引擎盖', 76, 212, tiles[0]])
        marks.insert(11, ['Microsoft · 前翼', 234, 177, tiles[1]])
        return marks
    # Vertical extents on the track exposures only. Do not treat the
    # orthographic studio underside as an observation of track height.
    heights = [
        [86,103,87,104,86,102],  # Snapdragon
        [114,125,115,122,114,124],  # CrowdStrike, rear
        [65,82,70,76,65,82],  # Microsoft, cowl
        [98,107,80,93,98,107],  # SOLERA
        [124,138,111,132,123,137],  # TeamViewer
        [182,206,181,206,183,205],  # PETRONAS
        [96,109,98,111,97,109],  # AMD
        [110,121,108,118,110,120],  # nu
        [202,220,203,220,203,219],  # Signify
        [146,154,148,155,146,154],  # AMG
        [198,217,200,219,198,216],  # IWC
        [226,241,227,240,226,241],  # Microsoft, wing
        [192,215,192,210,187,210],  # Einhell
        [84,98,85,97,85,99],  # CrowdStrike, Halo
    ]
    track = read_marks((0,1,2), track_panes)
    for item, edges in zip(track, heights, strict=True):
        item.append([sum(edges[i:i+2])/2 for i in (0,2,4)])
    return read_marks((0,3,4), panes), track


def track_pair(work, code, layer, href):
    """Re-use the registered baseline without extracting or duplicating a sheet."""
    log = work/'checks'
    roll = work/'audit'
    receipt = log/f'Matched-{code}.json'
    if not receipt.is_file():
        return None
    row = read(receipt)
    stamp = row['sources']
    ticket = log/f'{code}-Elevation.json'
    source = read(ticket)
    assert stamp['elevation'] == sha(ticket)
    assert stamp['tool'] == sha(HERE/'forebody_marks_camera.py')
    assert stamp['current'] == layer['sha256'] and code == row['code']
    assert stamp['baseline'] == layer['sideMarks']['parent'] == source['sources']['current']
    assert row['rig'] == source['rig']
    a = roll/source['file']
    b = roll/row['file']
    assert row['sha256'] == sha(b) and source['sha256'] == sha(a)
    x, y, w, h = source['cells'][2]
    assert [w, h] == [row['rig']['width'], row['rig']['height']]
    assert w == 3600 and h in (750, 900)
    with Image.open(a) as sheet, Image.open(b) as car:
        assert car.size == (w, h) and list(sheet.size) == source['dimensions']
        assert 0 <= x <= sheet.width-w and 0 <= y <= sheet.height-h
        car.load()
        before = sheet.crop((x, y, x+w, y+h)).convert('RGB')
        assert before.tobytes() != car.convert('RGB').tobytes()
        width = sheet.width
    trace = log/'WheelTrace.json'
    assert source['sources']['trace'] == sha(trace)
    from math import degrees
    azimuth = degrees(read(trace)['cars'][code]['azimuth'])
    # All placement offsets use the original 1200px film coordinates.
    return dict(plates=[[href(a), x, y, width], [href(b), 0, 0, w]], yaw=round(azimuth, 1),
                pair=source['sha256']+row['sha256'])


def prepare(fore, work, first, available=False):
    from forebody_media import assembly

    prior = work/'shared/v1_baseline/SideMarks'
    ref = work/'shared/reference'
    current = work/'latest'
    original = read(prior/'snapshot.json')
    grid = {r['code'].replace(' ', '-'): r for r in read(ART.parent/'Atelier.json')}
    assert set(grid) == set(TITLES)

    def href(path):
        assert path.is_file() and not path.is_symlink(), path
        return quote(Path(os.path.relpath(path, fore)).as_posix())

    rows = []
    used = set()
    for code, (name, focus, note) in TITLES.items():
        if first and len(rows) == 2:
            break
        layer = read(fore/'Checks'/(code+'-Surface.json'))
        assert layer['sideMarks']['parent'] == original[code+'-Surface.blend']['sha256']
        kit, verified = assembly(fore, code)
        assert verified['sha256'] == layer['sha256'] == sha(fore/layer['file'])
        ledger = read(current/'checks'/(code+'-portable.json'))
        old = read(prior/(code+'-portable.json'))
        side, hero, clip = (code+s for s in ('-side.jpg', '-hero.jpg', '-light.mp4'))
        display = ledger[side]['display']
        assert display == kit['installed'] != old[side]['display'], code
        assert sha(ART/side) == ledger[side]['mobile']
        if not first and not available:
            assert len(ledger) == 11 and all(r['display'] == display for r in ledger.values()), code
            assert all(sha(ART/k) == v['mobile'] for k,v in ledger.items()), code
        views = ('survey',) if code == 'RB22' else ('side','cockpit','feature') if code == 'W17' else VIEWS
        if code in ('MCL40','FW48','A526'):
            views = ('feature','side','cockpit')
        pairs = {}
        for view in views:
            filename = code+'-'+view+'.jpg'
            if available and ledger[filename]['display'] != display:
                continue
            assert ledger[filename]['display'] == display, filename
            x, y = prior/filename, ART/filename
            assert sha(x) == old[filename]['mobile'] == original[filename]['sha256']
            assert sha(y) == ledger[filename]['mobile'] != sha(x)
            assert ledger[filename]['display'] != old[filename]['display']
            with Image.open(x) as a, Image.open(y) as b:
                assert a.size == b.size and a.width == 1920
                dims = a.size
            pairs[view] = [href(x), href(y), *dims]
        team = grid[code]['id']
        plate, shot = reference(work, code)
        shot['src'] = href(plate)
        row = (plate.name, shot['top'])
        assert row not in used
        used.add(row)
        assert pairs and ('side' in pairs or code == 'RB22')
        thumb = hero if ledger[hero]['display'] == display else side
        assert sha(ART/thumb) == ledger[thumb]['mobile']
        data = dict(code=code, title=name, focus=focus, note=note, views=pairs, shot=shot,
                    photo=href(ART/(code+'-side.jpg')), art=href(ref/('side-'+team+'.webp')),
                    model=href(fore/layer['file']), thumb=href(ART/thumb))
        pose = track_pair(current, code, layer, href)
        if pose:
            data['pose'] = pose
        elif not (available or first):
            raise ValueError('Missing calibrated camera for '+code)
        if not first:
            data['banks'] = href(current/'audit'/('Banks-'+code+'.webp'))
            if not available:
                data['clip'] = href(ART/clip)
        if code == 'W17':
            canopy = ref/'W17-cockpit.png'
            assert sha(canopy) == '8fad3b72f3e07694775bbb43937f5db85f412d4e19ce1421e24f8e66e4d4df72'
            with Image.open(canopy) as intake:
                assert intake.size == (1200, 750)
                intake.verify()
            if 'cockpit' in pairs:
                data['overhead'] = href(canopy)
                data['saddle'] = href(current/'audit'/'Saddle-W17.webp')
            data['register'] = href(current/'audit'/'W17-Register.jpg')
            data['panes'] = pane_readings(plate, shot, prior/side, ART/side)
            data['matched'] = href(current/'audit'/'W17-Track.jpg')
            assert pose, 'A calibrated view is required for the W17 centre readings'
            pose['panes'] = circuit_panes(work, plate, shot)
            data['marks'], pose['marks'] = w17_centres(
                plate, prior/side, ART/side, data['panes'],
                current/'checks/W17-Elevation.json', current/'checks/Matched-W17.json', pose['panes'])
        else:
            data['marks'] = reference_marks(plate, shot, code)
            if pose:
                pose['marks'] = calibrated_marks(code, pose, plate)
        if pose:
            del pose['pair']
        if not first:
            data['profile'] = href(current/'audit'/('Profile-'+code+'.webp'))
        rows.append(data)
    assert first or len(used) == len(TITLES)
    tpl = (HERE/'forebody-marks.html').read_text(encoding='utf8')
    assert tpl.count('__CARS__') == 1 and KEY in tpl
    return tpl.replace('__CARS__', json.dumps(rows, ensure_ascii=False)).encode('utf8')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('forebody', type=Path)
    parser.add_argument('work', type=Path)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--first', action='store_true')
    scope.add_argument('--available', action='store_true',
                       help='Expose only the commissioned cameras already using the current side print.')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    out = args.forebody.resolve(strict=True)
    root = args.work.resolve(strict=True)
    assert __debug__ and out.name == 'Forebody' and root.name == 'paddock_atelier'
    result = prepare(out, root, args.first, args.available)
    dst = out/'SideMarks.html'
    if not args.check:
        assert not dst.is_symlink() and (not dst.exists() or KEY.encode('utf8') in dst.read_bytes())
        tmp = dst.with_suffix('.pending')
        assert not tmp.exists() and not tmp.is_symlink()
        try:
            with tmp.open('xb') as f:
                f.write(result)
            assert tmp.read_bytes() == result
            tmp.replace(dst)
        finally:
            if tmp.is_file() and not tmp.is_symlink():
                tmp.unlink()
    assert dst.read_bytes() == result
    print('Verified inspection book', dst.name, len(result))
