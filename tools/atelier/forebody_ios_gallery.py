"""Audit unmodified iPhone 17 Pro simulator screenshots exported by testAtelier.

Plate coordinates are for the Chinese UI at 1206 x 2622. Leave the picker
outside the measurement window. T-cam probes must miss both the Gold airbox
on RB22 and the bright dorsal paint on AMR26. Re-register after layout changes.
"""
from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
import json
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from forebody_camera_identity import CHASSIS, digest, read


CENTRES = {
    'W17': (686, 755), 'SF-26': (680, 756), 'MCL40': (680, 771),
    'RB22': (671, 713), 'AMR26': (661, 711), 'A526': (679, 757),
    'FW48': (669, 758), 'VCARB-03': (675, 774), 'VF-26': (672, 741),
    'R26': (670, 710), 'MAC-26': (685, 773),
}
KITS = {'RB22': 'Cockpit', 'AMR26': 'Cockpit', 'VF-26': 'Cockpit', 'R26': 'Side'}
PAPER = (244, 244, 242)
INK = (25, 25, 25)


def index(screens):
    entries = {}
    for case in read(screens / 'manifest.json'):
        assert case['testIdentifier'] == 'DiscoverFlowTests/testAtelier()'
        for shot in case['attachments']:
            assert shot['deviceName'] == 'iPhone 17 Pro' and not shot['isAssociatedWithFailure']
            key = shot['suggestedHumanReadableName'].split('_', 1)[0]
            if not key.startswith('Atelier-Track-'):
                continue
            path = screens / shot['exportedFileName']
            assert path.resolve().parent == screens.resolve() and not path.is_symlink()
            assert key not in entries and path.suffix.lower() == '.png' and path.is_file()
            entries[key] = path
    return entries


def get(entries, code):
    file = entries['Atelier-Track-' + code]
    with Image.open(file) as picture:
        assert picture.size == (1206, 2622), (code, picture.size)
        assert picture.format == 'PNG'
        return picture.convert('RGB'), digest(file)


def camera_centre(entries, code):
    # Register the housing, not the centre of the entire stage. The two cars
    # with a new picker have different roof heights in the camera framing.
    # Keep the pre-picker points when replaying an older simulator export.
    if code not in ('A526', 'MAC-26') or 'Atelier-Track-' + code + '-Show-Nose' not in entries:
        return CENTRES[code]
    # The first 16 rows of the isolated cap silhouette span x651..704
    # from y703 (A526) and x655..702 from y726 (MAC-26) at 1206 x 2622.
    # Centre the same 54 x 16 test on the housing below the mounting pins.
    return {'A526': (678, 712), 'MAC-26': (679, 735)}[code]


def identify(pic, code, expected, centre=None):
    x, y = centre if centre is not None else CENTRES[code]
    box = (x-27, y-8, x+27, y+8)
    pixels = np.asarray(pic.crop(box), dtype=float)
    r, g, b = np.moveaxis(pixels, -1, 0)
    yellow = int(((r > 80) & (g > 80) & (g > b*1.55) & (r > b*1.5) &
                  (r < 1.4*g) & (g < 1.3*r)).sum())
    dark = int((pixels.max(axis=2) < 95).sum())
    if expected:
        assert yellow >= 90, (code, yellow, dark)
    else:
        assert yellow <= 8 and dark >= 135, (code, yellow, dark)
    return dict(box=box, yellow=yellow, dark=dark, expected='yellow' if expected else 'black')


def swap(original, fitted, code):
    # Compare the same preset twice. A newly drawn button or an
    # accidentally shifted camera must never count as a module change.
    def delta(box):
        a, b = (np.asarray(p.crop(box), dtype=np.int16) for p in (original, fitted))
        mask = abs(a - b).max(axis=2) > 36
        return int(mask.sum())

    control = delta((60, 700, 390, 1140))
    assert control < 64, (code, 'viewpoint or lighting changed', control)
    if code == 'R26':
        zones = [(453, 815, 897, 935)]
    else:
        zones = [(402, 590, 980, 844), (402, 947, 980, 1154)]
    counts = [delta(box) for box in zones]
    assert min(counts) > 92, (code, 'unchanged insert', counts)
    return dict(zones=zones, changed=counts, control=control, threshold=36)


def title(pic, label, x, y, size=28, muted=False):
    font = 'segoeui.ttf' if muted else 'segoeuib.ttf'
    try:
        face = ImageFont.truetype(font, size)
    except OSError:
        face = ImageFont.load_default(size=size)
    ImageDraw.Draw(pic).text((x, y), label, fill=(90, 90, 90) if muted else INK, font=face)


def put(target, data):
    assert target.parent.is_dir() and not target.is_symlink()
    temp = target.with_suffix('.pending')
    with temp.open('xb') as handle:
        handle.write(data)
    temp.replace(target)


def save(page, filename):
    data = BytesIO()
    page.save(data, format='WEBP', lossless=True, method=3)
    put(filename, data.getvalue())
    return digest(filename)


def page_data(latest, records, desk):
    """Reuse the signed shot rectangles from the local review, without running its JS."""
    sources = latest / 'checks'
    audit = latest / 'audit'
    info = read(sources / 'Eleven.json')
    assert info['file'] == 'Eleven.webp' and digest(audit/info['file']) == info['sha256']
    for name, h in records['sheets'].items():
        assert name in ('Native.webp', 'NativeKits.webp') and digest(audit/name) == h
    data = json.JSONDecoder().raw_decode(desk.read_text('utf8').split('<script>const D=', 1)[1])[0]
    sections = read(sources / 'InstalledSections.json')
    result = dict(run=records['run'], commit=records['commit'], desk=desk.resolve().as_uri(), cars={})
    for code, number, *_ in CHASSIS:
        native = records['cars'][code]
        x0, y0, w0, h0 = native['rect']
        cx, cy = native['centre']
        fit = records['kits'].get(code)
        row, source = info['rows'][code], data[code]
        side = row['cells']
        assert side == source['overview'] and len(side) == 2
        w, h = side[0][2:]
        views = source['edition']['views']
        base_x, base_y, raw_w, raw_h = views['Track']['crops'][0]
        table = sections[code]['profile']['new']['sections']
        heights = [round(table[f'N{station}']['h'], 1) for station in [5, 70, 160, 300]]
        detail = dict(team=source['name'], tint=source['tint'], number=number,
                      colour=native['probe']['expected'], note=row['comment'], nose=heights,
                      parts={}, fit=fit and fit['rects'])
        for part, box in [('Track', [0, 0, w0, h0]), ('NoseLip', [53, cy+115, 412, 260]),
                          ('NoseRoot', [190, cy+18, 414, 240]), ('Hoop', [cx-275, cy-5, 308, 196]),
                          ('Camera', [cx-106, cy-43, 200, 142])]:
            if part == 'Camera':
                px, py, pw, ph = round(w*.27), 0, 246, 120
            else:
                vx, vy, vw, vh = views[part]['crops'][0]
                px, py = (vx-base_x)*w/raw_w, (vy-base_y)*h/raw_h
                pw, ph = vw*w/raw_w, vh*h/raw_h
            bx, by, bw, bh = box
            assert 0 <= bx < bx+bw <= w0 and 0 <= by < by+bh <= h0, (code, part, box)
            assert 0 <= px < px+pw <= w+.01 and 0 <= py < py+ph <= h+.01, (code, part)
            detail['parts'][part] = dict(native=[x0+bx, y0+by, bw, bh],
                                         side=[[x+px, y+py, pw, ph] for x, y, *_ in side])
        result['cars'][code] = detail
    return result


def make_page(latest, desk, target, persist):
    assert desk.is_file() and desk.name in ('Detail.html', 'Forebody.html')
    assert target.name == 'Mobile.html' and target.parent.name == 'Forebody'
    assert target.parent.parent.name == 'Grid' and target.resolve() == target
    assert desk.resolve() != target and not target.is_symlink()
    if target.exists():
        assert b'<meta name="generator" content="Paddock Metal review">' in target.read_bytes()[:260]
    records = read(latest / 'checks/Native.json')
    data = page_data(latest, records, desk)
    template = Path(__file__).with_name('forebody-ios.html.in').read_text('utf8')
    encoded = json.dumps(data, separators=(',', ':'), ensure_ascii=False).replace('<', '\\u003c')
    assert template.count('@@NATIVE@@') == 1
    template = template.replace('@@AUDIT@@', (latest/'audit').resolve().as_uri() + '/')
    html = template.replace('@@NATIVE@@', encoded).encode('utf8')
    if persist:
        put(target, html)
    else:
        assert target.read_bytes() == html, target
    print(len(data['cars']), 'teams and', len(records['kits']), 'kits,', len(html), 'bytes')


def run(latest, build, commit, quick):
    screens = latest / 'preview/Metal/screens'
    entries = index(screens)
    result = dict(run=build, commit=commit, manifest=digest(screens/'manifest.json'),
                  device='iPhone 17 Pro simulator', pixels=[1206, 2622], cars={}, kits={})
    sheet = Image.new('RGB', (2484, 3944), PAPER)
    title(sheet, 'PADDOCK    /    ATELIER      +      METAL', 24, 15, 42)
    title(sheet, f'iPhone 17 Pro simulator   /   {commit[:9]}   /   run {build}', 1660, 27, 27, True)
    title(sheet, '11 TEAMS     /     2026', 1280, 3528, 42)
    title(sheet, 'Real-time frames from the in-app Track collection', 1280, 3614, 32, True)
    title(sheet, '1 : 1 crops    /    Selected driver camera colours', 1280, 3668, 32, True)
    for i, (code, number, yellow, *_) in enumerate(CHASSIS):
        pic, sha = get(entries, code)
        x, y = camera_centre(entries, code)
        state = identify(pic, code, yellow, (x, y))
        print(code, state['yellow'], state['dark'])
        x0, y0 = 24 + 1230*(i % 2), 151 + 630*(i // 2)
        title(sheet, f'{code}    /    #{number:02d}', x0, y0-47, 28)
        title(sheet, state['expected'].upper() + '   T-CAM', x0+986, y0-41, 23, True)
        sheet.paste(pic.crop((0, 625, 1206, 1185)), (x0, y0))
        result['cars'][code] = dict(png=sha, number=number, probe=state,
                                    rect=[x0, y0, 1206, 560], centre=[x, y-625])
    assert len({r['png'] for r in result['cars'].values()}) == len(CHASSIS)
    fits = Image.new('RGB', (2484, 2876), PAPER)
    title(fits, 'ORIGINAL', 24, 15, 42)
    title(fits, 'BAHRAIN', 1254, 15, 42)
    title(fits, f'Metal   /   simulator   /   {commit[:9]}', 1936, 24, 27, True)
    for i, (code, preset) in enumerate(KITS.items()):
        if quick and 'Atelier-Track-' + code + '-Original-' + preset not in entries:
            continue
        a, source = get(entries, code + '-Original-' + preset)
        b, changed = get(entries, code + '-Bahrain-' + preset)
        _, photo = get(entries, code + '-Bahrain-Print')
        assert len({source, changed, photo}) == 3
        diff = swap(a, b, code)
        print(code, diff['changed'], diff['control'])
        row = 140 + 696*i
        title(fits, code + '     /     ' + preset.upper(), 24, row-44, 25, True)
        for x, pic in [(24, a), (1254, b)]:
            fits.paste(pic.crop((0, 564, 1206, 1182)), (x, row))
        result['kits'][code] = dict(original=source, bahrain=changed, album=photo, difference=diff,
                                    rects=[[x, row, 1206, 618] for x in (24, 1254)])
    if not quick:
        assert set(result['kits']) == set(KITS)
        result['sheets'] = {key: save(img, latest/'audit'/key) for key, img in
                            [('Native.webp', sheet), ('NativeKits.webp', fits)]}
        put(latest/'checks/Native.json', json.dumps(result, indent=1).encode('utf-8'))


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('latest', type=Path)
    parser.add_argument('run', type=int)
    parser.add_argument('commit')
    parser.add_argument('--probe', action='store_true', help='read only, allow incomplete kit coverage')
    parser.add_argument('--review-input', type=Path, help='existing inspection sheet, read only')
    parser.add_argument('--output-file', type=Path, help='write only Grid/Forebody/Mobile.html')
    parser.add_argument('--check', action='store_true', help='verify the comparison page without writing')
    args = parser.parse_args()
    assert __debug__ and re.fullmatch('[0-9a-f]{40}', args.commit) and args.run > 0
    if args.review_input and args.output_file:
        assert not args.probe
        receipt = read(args.latest / 'checks/Native.json')
        assert (args.run, args.commit) == (receipt['run'], receipt['commit'])
        make_page(args.latest, args.review_input, args.output_file, not args.check)
    else:
        assert not (args.review_input or args.output_file or args.check)
        run(args.latest, args.run, args.commit, args.probe)
