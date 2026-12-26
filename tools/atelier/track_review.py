"""Create the side-by-side reassessment in Track/Review.html, without a server.

    python tools/atelier/track_review.py path/to/Track --strict
    python tools/atelier/track_review.py path/to/Track --private path/to/TrackStudy --out path/to/local/Review.html

Private copies point to verified local photographs. They must stay outside
Track. Neither variant includes photograph pixels or downloads anything.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import struct
from urllib.parse import quote, urlsplit

from grid import GRID
from track_setup import LIVERIES


HERE = Path(__file__).resolve().parent
SHEETS = (
    ('https://livedoor.blogimg.jp/f1newsjp/imgs/9/e/9e6a5aee.jpg',
     '5263f2d7c12a2e7e911727f67e7069e113230b958c24fb91105915cfaee2ef09'),
    ('https://livedoor.blogimg.jp/f1newsjp/imgs/c/a/cace3b64.jpg',
     '177938c739288adfb9824caffacf376b45332df2e0db9e02b68be0fef0f2528d'),
)
# Drivers and numbers describe the frame in oblique.json. The Bahrain
# montage has no consistent driver captions. Only report legible numbers.
OBSERVATIONS = {
    'mercedes': ('梅赛德斯', 'George Russell', '63', '',
                 '0e63edcbaa90a03975be9dbd43a05bdf83cb90b66c075f653b1267e08a790d07'),
    'ferrari': ('法拉利', 'Lewis Hamilton', '44', '44',
                'b5a99e88828a49f215f654d7921c6312ed9b40e8ea67ea5bd2dfe5f436312357'),
    'mclaren': ('迈凯伦', 'Oscar Piastri', '81', '',
                '92d93d91cfa3db4ee43fed3126ad800043288a2fcda5dc54d3d8a97d16ecb962'),
    'redbull': ('红牛', 'Max Verstappen', '3', '3',
                '30e2e3ea6e3147d7f7b787077f43fc5b86e72041be8538e7b4259d1ed7607d7f'),
    'aston_martin': ('阿斯顿·马丁', 'Fernando Alonso', '14', '',
                     '91595ae1468e0a6e8da01bb577f029e1f5b0f81844c53ab4984a0b322a9e56a0'),
    'alpine': ('阿尔派', 'Pierre Gasly', '10', '43',
               '8ecce41835fbd81ad8e5cd6ee0b3c606806b9b1705864df4167af874f3f1a849'),
    'williams': ('威廉姆斯', 'Carlos Sainz', '55', '',
                 '7264b77f575bc589a3e227b8ec244d7b6b9b2cc9d6432c96b40c73665e7498fe'),
    'rb': ('小红牛', 'Liam Lawson', '30', '41',
           '1c961d10bea3415a0ea11dae398240f9bcb4b5054a5693ce487ad07f52485c0c'),
    'haas': ('哈斯', 'Rafael Camara', '51', '',
             '888cba0e3ecde7d16bee6afac37992c3608d52caad4d15ac9ca67000081f7da1'),
    'audi': ('奥迪', 'Gabriel Bortoleto', '5', '',
             '02acc20aa71ac5bb5e8fec9c4f91f444f34d085071a2c5f03921309f5749bc0e'),
    'cadillac': ('凯迪拉克', 'Sergio Perez', '11', '',
                 'ef64eda655a0d270dc2635b25cd879aa147e9ae55446b03cf3b59316770fd168'),
}
EVENTS = {
    'F1_Grand_Prix_Of_Japan___Practice': '日本站练习',
    'F1_Grand_Prix_Of_Japan___Qualifying': '日本站排位',
    'F1_Grand_Prix_Of_Japan': '日本站正赛',
    'F1_Grand_Prix_Of_Australia': '澳大利亚站正赛',
    'F1_Grand_Prix_Of_China___Sprint__Qualifying': '中国站冲刺排位',
    'F1_Grand_Prix_of_Brazil___Qualifying': '巴西站排位',
    'Formula_1_Testing_in_Bahrain___Day_1': '巴林测试首日',
    'Formula_1_Testing_in_Bahrain___Day_3': '巴林测试第三日',
}
SLUGS = {'redbull': 'red-bull-racing', 'aston_martin': 'aston-martin', 'rb': 'racing-bulls'}
# A verified obstructed frame. Its provenance matters, even when a second
# proof is present. Avoid applying this note to unrelated replacements.
OBSTRUCTED = '26f9cfcf8ef2bdf5fd10ce26749f3edd7bcc4c757d7860300e3bfa40ab3989a9'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    h = sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 512), b''):
            h.update(block)
    return h.hexdigest()


def source(url, host):
    check = urlsplit(url)
    if check.scheme != 'https' or check.netloc != host or re.search(r'[\x00-\x20\\]', url):
        raise ValueError(f'Unexpected source {url}')
    return url


def notes(entry, frame, survey_frame, *, strict):
    def written(text):
        return isinstance(text, str) and bool(text.strip())

    if not all(written(entry[k]) for k in ('observation', 'angleObservation', 'surveyObservation', 'remaining')):
        raise ValueError('Missing review or remaining limitation')
    edits = entry['changes']
    if not isinstance(edits, list) or not all(map(written, edits)) or strict and not edits:
        raise ValueError('Expected a list of actual changes')
    for k, (w, h) in [('points', frame), ('anglePoints', (768, 432)), ('surveyPoints', survey_frame)]:
        pts = entry[k]
        if not isinstance(pts, list) or not pts:
            raise ValueError('Missing review points')
        for label, x, y in pts:
            if not (written(label) and type(x) is int and type(y) is int and 0 <= x < w and 0 <= y < h):
                raise ValueError(f'Invalid point {label!r} ({x}, {y}) in {w} × {h}')
    return {k: entry[k] for k in ('observation', 'angleObservation', 'surveyObservation', 'remaining', 'changes',
                                  'points', 'anglePoints', 'surveyPoints', 'surveySHA256')}


def diagnostic_plates(folder, fleet, *, strict):
    """Map contact sheets to individual rows without copying any images."""
    root = Path(folder).resolve(strict=True)
    if not (root/'Review.html').is_file():
        raise ValueError('Missing private white model viewer')
    bridges = [r['code'] for r in read(HERE/'bridge_targets.json')['entries']]
    if set(bridges) != set(fleet):
        raise ValueError('Unknown nose sequence')
    rows = []
    def plate(file, title, top=0, height=0, order=fleet):
        image = root / file
        if not image.is_file():
            if strict:raise ValueError('Missing diagnostic plate '+file)
            return
        if image.resolve().parent != root or not set(order) <= set(fleet):
            raise ValueError('Unexpected audit path or model')
        # The section title and column key occur once at the top.
        rows.append(dict(label=title, src=image.as_uri(), head=top, step=height, cars=order))
    plate('NoseVolume.webp', '鼻锥与支架', 252, 408)
    plate('BridgeReview.jpg', '鼻翼支脚', 242, 387, bridges)
    plate('FrontPrint.jpg', '鼻面印刷', 227, 477, ['VCARB-03','RB22','R26','SF-26'])
    plate('AccessReview.jpg', '偏心检修盖', order=['RB22'])
    plate('CameraIdentity.jpg', '顶置相机', 249, 342)
    plate('CameraSurfaces.webp', '相机座反射线', 172, 1048)
    plate('MirrorReview.jpg', '镜壳与灯窗', 249, 409)
    plate('MirrorSurfaces.webp', '镜组曲面', 249, 757)
    plate('EndplateStudy.webp', '前翼端板', 249, 460)
    plate('RearReview.webp', '尾翼端板', 249, 642)
    plate('GridMatch.webp', '全车侧照', 249, 402)
    plate('W17-Flare.jpg', '端板外翻', order=['W17'])
    plate('W17-Visible.webp', '可见端板轮廓', order=['W17'])
    plate('SilverFinish.webp', '奥迪银漆', order=['R26'])
    plate('Spindles.webp', '制动与轮轴', 249, 625)
    plate('Rims.jpg', '轮组跟拍', 249, 654)
    plate('ExposureReview.jpg', '环境反射', 249, 480)
    plate('W17-Bench.webp', '银漆与回光', order=['W17'])
    plate('W17-Review.jpg', '银鼻与外肩', order=['W17'])
    plate('W17-Seat.jpg', '座舱与束带', order=['W17'])
    plate('W17-Crown.webp', '光环与头枕', order=['W17'])
    plate('W17-Mast.webp', '相机盖板', order=['W17'])
    result = dict(white=(root/'Review.html').as_uri(), sheets=rows)
    front = root/'FrontStudy.html'
    if front.is_file() and front.resolve().parent == root:
        result['front'] = front.as_uri()
    return result


def projected_bands(item, reference, bow_x, study):
    """Pixel coordinates in the uncropped, wheel-fitted side camera."""
    from itertools import zip_longest
    old, new = item['prior'], item['current']
    x0, y0 = study['points'][7]
    edges = []
    for xs, ys in zip(bow_x, reference['edge'], strict=True):
        edges.extend([x0+x, y0+y] for x,y in zip(xs,ys,strict=True) if y is not None)
    head, *heights = reference['nose']
    upper = [[head+i*20, y] for i,y in enumerate(heights) if y is not None]
    signal = reference['signal']
    heads = [signal[3:5]] + ([] if signal[5] is None else [signal[6:8]])

    def series(values, field):
        before, after = old[field], new[field]
        result = []
        for (x,y),a,b in zip(values,before['deltaPx'],after['deltaPx'],strict=True):
            result.append([[x,round(y+a,4)],[x,round(y+b,4)],[x,y]])
        return dict(points=result, means=[before['meanPx'],after['meanPx']])

    return dict(upper=series(upper,'upper'), halo=series(edges,'halo'),
                pitot=dict(points=list(zip_longest(old['probes'],new['probes'],heads)),
                           means=[old['tipErrorPx'], new['tipErrorPx']]),
                depths=[round(v['depth'][4],2) for v in (old,new)])


def attached_bands(folder, mesh):
    inputs = read(HERE/'forebody_points.json')
    cases = {t['id']:t for t in read(HERE/'bahrain.json')['studies']}
    data = read(folder/'Checks'/'Forebody.json')
    if (data['mesh']!=mesh or data['previousMesh']!=inputs['mesh'] or
            set(inputs['cars'])!=set(data['cars']) or data['sections'][4]!=-292):
        raise ValueError('The profile views and the forebody survey are from different models')
    for name in ('forebody_points.json', 'bahrain.json', 'track_root_check.py'):
        if digest(HERE/name)!=data['sources'][name]:
            raise ValueError('Stale forebody input '+name)
    bands = {}
    for code, reference in inputs['cars'].items():
        row = data['cars'][code]
        if row['priorHash']!=reference['full']:
            raise ValueError('Stale reference '+code)
        key = reference['id']
        bands[key] = projected_bands(row,reference,inputs['bowX'],cases[key])
    return bands


def include_sections(template):
    """Keep the review and private close-up desk on one local drawing implementation."""
    widget = (HERE/'track_keel_slice.html').read_text(encoding='utf8')
    head, body = widget.split('</style>')
    if template.count('__KEEL_SLICE__')!=1 or not head.startswith('<style>'):
        raise ValueError('Missing section desk')
    return template.replace('</style>', head[7:]+'\n</style>',1).replace('__KEEL_SLICE__',body)


def installed_outlines(folder, fleet):
    """Pair geometry, fixed cameras and survey numbers. Never ingest photos."""
    path=folder/'Checks'/'Outlines.json'
    outlines=read(path)
    from pack_track import check_sightlines
    inputs={'oblique.json','bahrain.json','support_views.json','track_projection.py','track_outlines.py',
            'nose_points.json','track_nose_check.py','nose_registration.py','track_root_check.py',
            'track_root.py','track_halo.py'}
    records={'Side.json','Angles.json','NoseVolume.json'}
    if (outlines.get('scale')!=3 or set(outlines['inputs'])!=inputs or
            set(outlines['records'])!=records or set(outlines['cars'])!={r['id'] for r in fleet}):
        raise ValueError('Incomplete outline archive')
    for file in inputs:
        if digest(HERE/file)!=outlines['inputs'][file]:
            raise ValueError('Repeat the outline projection for '+file)
    for file in records:
        check=folder/'Checks'/file
        if digest(check)!=outlines['records'][file] or read(check)['mesh']!=outlines['mesh']:
            raise ValueError('Stale outline metrics for '+file)
    for car in fleet:
        for view in ('side','angle','survey'):
            trace=outlines['cars'][car['id']][view]
            if trace['frame']!=car[view]['frame'] or not trace['outside'] or not trace['inside']:
                raise ValueError('Outline frame differs for '+car['id']+' '+view)
            for key in ('tip','hoop'):
                shell=trace[key]
                if (not shell['clear'] or not shell['prior'] or shell['visible']<=0 or
                        shell['occluded']<0 or ((key=='hoop' or view=='survey')
                        and set(shell)!={'prior','clear','behind','visible','occluded'})):
                    raise ValueError('Invalid '+key+' projection on '+car['id']+' '+view)
            if view!='survey':
                tip=trace['tip']
                if not tip['seated'] or len(tip['points'])<5 or len(tip['errors'])!=2:
                    raise ValueError('Nose survey missing on '+car['id']+' '+view)
                if view=='angle':
                    check_sightlines(tip,car['id'])
    return outlines


def lit_surface(levels,study,team,code):
    frame=levels['cars'][team]['survey']
    view={k:frame[k] for k in ('levels','order','counts','reference','observed')}
    view['local']={}
    if study and code in study['surfaces']['after']:
        a,b=[study['surfaces'][j][code] for j in ('before','after')]
        if b['render']!=frame['png'] or b['reference']!=frame['photo']:
            raise ValueError('Different lighting pass for '+code)
        view['local']={key:[a['mae'][key],value] for key,value in b['mae'].items()}
    return view


def build(folder, *, private=None, out=None, strict=False, proofs=None, audit=None):
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise ValueError(f'Missing Track folder {folder}')
    if audit and not private:
        raise ValueError('Diagnostic plates contain reference photos. Supply --private and --out.')
    if private and not out:
        raise ValueError('Private copies require an explicit --out outside Track')
    if proofs:
        if strict or not private:
            raise ValueError('Trial photographs require a private, non-release review')
        proofs=Path(proofs).resolve(strict=True)
    target = Path(out).resolve() if out else folder / 'Review.html'
    if target.suffix.lower() != '.html':
        raise ValueError('Output must be an HTML file')
    if private and target.is_relative_to(folder):
        raise ValueError('Private copies must be outside Track')
    if private:
        private = Path(private).resolve()
        # The Ferrari view is a Bahrain testing photo, not an arbitrary
        # substitute from the team page. Find every image by its exact URL.
        rows = read(private / 'gp.json') + read(private / 'sources.json')
        photos = {(r['id'], r['url']): r['file'] for r in rows if r.get('url') and r.get('id')}

    def cache(filename, expected):
        if not private:
            return None
        path = (private / filename).resolve()
        if path.parent not in (private,private / 'MoreViews') or path.suffix.lower() not in ('.jpg', '.webp'):
            raise ValueError(f'Invalid reference path {filename}')
        if digest(path) != expected:
            raise ValueError(f'Private image checksum failed for {filename}')
        return path.as_uri()

    def link(name):
        local = folder / name
        if private:
            return local.as_uri()
        return quote(Path(os.path.relpath(local, target.parent)).as_posix(), safe='/.-_')

    missing = []

    def png(filename, frame, *, exact=False, optional=False):
        path = folder / filename
        # Drafts follow the single rolling output in place. An absent
        # photograph must not silently fall back to a different revision.
        if proofs and (filename.startswith('Profiles/') or filename.startswith('Studio/')):
            section='profile' if filename.startswith('Profiles/') else (
                    'survey' if filename.endswith('-survey.png') else 'road')
            path=proofs / section / path.name
        if not path.is_file() or not path.stat().st_size:
            if not optional:
                missing.append(filename)
            return None
        with path.open('rb') as stream:
            header = stream.read(24)
        if len(header) != 24 or header[:8] != b'\x89PNG\r\n\x1a\n' or header[12:16] != b'IHDR':
            raise ValueError(f'Invalid PNG {filename}')
        w, h = struct.unpack('>II', header[16:])
        if (not w or not h or abs(w / h - frame[0] / frame[1]) > .005
                or exact and [w, h] != frame):
            raise ValueError(f'Unexpected size {w} × {h} for {filename}')
        return dict(url=path.as_uri() if private else link(filename), size=[w, h])

    survey = read(HERE / 'bahrain.json')
    support = {r['id']: r for r in read(HERE / 'support_views.json')}
    angles = read(HERE / 'oblique.json')
    plates = {r['id']: r for r in survey['studies']}
    oblique = {r['id']: r for r in angles}
    comments = read(HERE / 'side_review.json')
    lightfile=folder/'Checks'/'LightLevels.json'
    fieldfile=folder/'Checks'/'SurveyMarks.json'
    levels=read(lightfile) if strict or lightfile.is_file() else None
    fields=read(fieldfile) if strict or fieldfile.is_file() else None
    roster = {car.id for car in GRID}
    if (len(GRID) != 11 or len(survey['studies']) != 11 or len(angles) != 11
            or any(set(d) != roster for d in (OBSERVATIONS, plates, oblique, comments, support))):
        raise ValueError('Unexpected review roster')
    sheets = [dict(url=url, sha256=sha, photo=cache(f'test-{i}.jpg', sha))
              for i, (url, sha) in enumerate(SHEETS, 1)]
    journal = source(survey['source'], 'f1newsjp.com')
    bahrain = source(survey['second'], 'www.formula1.com')
    used, cars = set(), []
    for car in GRID:
        key, stem = car.id, car.code.replace(' ', '-')
        title, driver, number, side_number, sha = OBSERVATIONS[key]
        study = plates[key]
        plate, row, frame = (study[k] for k in ('plate', 'row', 'frame'))
        if (plate not in (1, 2) or frame != [1200, 300 if plate == 1 else 250]
                or not 1 <= row <= 1500 // frame[1] or (plate, row) in used):
            raise ValueError(f'Wrong plate or row for {key}')
        used.add((plate, row))
        url = source(oblique[key]['url'], 'media.formula1.com')
        event = EVENTS[url.split('/')[-2]]
        team = 'https://www.formula1.com/en/teams/' + SLUGS.get(key, key)
        if private and (key, url) not in photos:
            raise ValueError(f'The registered photograph for {key} is missing from the local index')
        angle_path = cache(photos[(key, url)], sha) if private else None
        try:
            other = support[key]
            extent = other['frame']
            comment = notes(comments[key], frame, extent, strict=strict)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'{key} review data: {exc}') from exc
        side = dict(frame=frame, plate=plate, row=row, number=side_number, source=journal,
                    first=png(f'Checks/Proofs/{stem}-profile-01.png', frame, exact=True),
                    final=png(f'Profiles/{stem}.png', frame))
        proof = f'Checks/Proofs/{stem}-angle-01.png'
        first = png(proof, [768, 432])
        blocked = bool(first and key == 'rb' and digest(folder / proof) == OBSTRUCTED)
        angle = dict(frame=[768, 432], url=url, event=event, number=number, driver=driver,
                     source=bahrain if key == 'ferrari' else team, sha256=sha, photo=angle_path,
                     first=first, obstructed=blocked,
                     second=png(f'Checks/Proofs/{stem}-angle-02.png', [768, 432], optional=True)
                     if blocked else None,
                     final=png(f'Studio/{stem}-angle.png', [768, 432]))
        extra = source(other['url'], 'media.formula1.com')
        event_name = EVENTS[extra.split('/')[-2]]
        photo_hash = comments[key]['surveySHA256']
        if len(photo_hash) != 64 or any(c not in '0123456789abcdef' for c in photo_hash):
            raise ValueError(f'Invalid survey hash for {stem}')
        alternate = dict(frame=extent, url=extra, event=event_name,
                         source=bahrain if event_name.startswith('巴林') else team,
                         sha256=photo_hash, photo=cache(other['file'], photo_hash),
                         first=png(f'Structure/{stem}-survey.png', extent),
                         final=png(f'Studio/{stem}-survey.png', extent))
        if levels and alternate['final']:
            light=levels['cars'][key]['survey']
            if light['photo']==photo_hash and digest(folder/f'Studio/{stem}-survey.png')==light['png']:
                alternate['light']=lit_surface(levels,fields,key,stem)
            elif strict:
                raise ValueError('Stale survey lighting '+stem)
        if strict:
            if side['final'] and side['final']['size'] != [v * 3 for v in frame]:
                raise ValueError(f'Wrong final profile resolution for {stem}')
            for old, new in ((f'Checks/Proofs/{stem}-profile-01.png', f'Profiles/{stem}.png'),
                             (proof, f'Studio/{stem}-angle.png')):
                a, b = folder / old, folder / new
                if (a.is_file() and b.is_file() and a.stat().st_size == b.stat().st_size
                        and digest(a) == digest(b)):
                    raise ValueError(f'Final render is identical to trial for {stem}: {new}')
        cars.append(dict(id=key, code=car.code, number=LIVERIES[key][0], title=title,
                         side=side, angle=angle, survey=alternate, notes=comment))
    if strict and missing:
        raise ValueError('Missing stills: ' + ', '.join(missing))
    data = dict(private=bool(private), draft=not strict, cars=cars, sheets=sheets, gallery=link('Track.html'),
                alignment=link('Alignment.html'), structure=link('Structure.html'))
    if (folder/'R26-Bahrain.html').is_file():
        data['bahrain']=link('R26-Bahrain.html')
    elif strict:
        raise ValueError('Complete the R26 sidebox comparison first')
    if (folder/'AMR26-Vents.html').is_file():
        data['vents']=link('AMR26-Vents.html')
    elif strict:
        raise ValueError('Complete the AMR26 vent comparison first')
    if (folder/'Longitudinal.html').is_file():
        data['longitudinal']=link('Longitudinal.html')
    elif strict:
        raise ValueError('Build the longitudinal STEP sections first')
    if strict or (folder/'Checks'/'Outlines.json').is_file():
        data['outlines'] = installed_outlines(folder, cars)
        if strict or (folder/'Checks'/'Forebody.json').is_file():
            data['bands'] = attached_bands(folder,data['outlines']['mesh'])
        volume=read(folder/'Checks'/'NoseVolume.json')
        if strict or all('sections' in r['underside'] for r in volume['cars'].values()):
            rows={code:r['underside'] for code,r in volume['cars'].items()}
            if (volume['mesh']!=data['outlines']['mesh'] or len(rows)!=11 or
                    any(r['sections']['basis']!='periodic cubic ZY mm' for r in rows.values())):
                raise ValueError('Mismatched section measurements')
            data['sections']=rows
    if audit:
        data['inspection'] = diagnostic_plates(audit, [c.code.replace(' ','-') for c in GRID], strict=strict)
    template = include_sections((HERE / 'track_review.html').read_text(encoding='utf-8'))
    if template.count('__REVIEW_DATA__') != 1:
        raise ValueError('Missing review data slot')
    raw = json.dumps(data, separators=(',', ':'), ensure_ascii=False).replace('<', r'\u003c')
    page = template.replace('__REVIEW_DATA__', raw)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page, encoding='utf-8')
    return target, missing


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('track', type=Path)
    parser.add_argument('--strict', action='store_true', help='Require all 66 stills and all change notes')
    parser.add_argument('--private', type=Path, metavar='TRACK_STUDY')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--audit', type=Path, help='Private diagnostic sheets and white model viewer')
    parser.add_argument('--proofs',type=Path, help='Private draft only. Read the rolling profile, road and survey folders in place')
    args = parser.parse_args()
    output, missing = build(args.track, private=args.private, out=args.out, strict=args.strict, proofs=args.proofs, audit=args.audit)
    print('Private local copy, do not distribute.' if args.private else 'Public offline review.', output)
    if missing:
        print('Unavailable frames:', len(missing))
