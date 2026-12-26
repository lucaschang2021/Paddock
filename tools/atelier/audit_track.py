"""Build Track/Alignment.html offline from measurements and archived projections.

    python audit_track.py path/to/Track

Ordinary builds use only the Python standard library. --capture is optional and
requires the survey author's private TrackStudy directory plus the CAD stack.
--capture STUDY --final-stage Pass62 reuses verified historical drawings and
projects only new meshes. --preview reads reports and masks without CAD work,
allows absent contact checks and clearly labels incomplete drawings.
The archive contains measured coordinates and greyscale technical projections
of *our meshes* only. Never copy or trace pixels from reference photographs.
"""
from argparse import ArgumentParser
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
from statistics import mean
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
HISTORY = HERE/'alignment_history.json'
HISTORY_STAGES = ('Base', 'Pass1', 'Pass2', 'Pass4', 'Pass8', 'Pass10',
                  'Pass11', 'Pass12', 'Pass13')
DEFAULT_RELEASE = 'Pass62'
PRE_KEEL = '01eeedeb73231758c793af7400968fa9300efc6b6ebda6f6c4b5c8206e1506e9'
PRE_ROOT = '306c4b282d905dc782be39c98057075758edfdf19e995deae43b02a758f049f6'
PRE_NOSE = '34e2e90bff320bdda1445b097fdeacc53dcafda0565b3b338d8c4d464bf20001'
CALIBRATION = 'calibration_axles.json'
PLATES = ('https://livedoor.blogimg.jp/f1newsjp/imgs/9/e/9e6a5aee.jpg',
          'https://livedoor.blogimg.jp/f1newsjp/imgs/c/a/cace3b64.jpg')
SIDE = {
    'nose': '鼻锥前端', 'plane': '前翼前缘', 'slope': '鼻梁上段', 'hood': '鼻梁中段',
    'tip': '鼻梁下段', 'tub': '单体壳上沿', 'haloFoot': 'Halo 支座', 'haloCrown': 'Halo 顶部',
    'mirror': '后视镜', 'air': '进气口', 'camera': '车载摄像头', 'roof': '引擎盖前段',
    'spine': '引擎盖中段', 'spineTail': '引擎盖后段', 'fin': '背鳍', 'rear': '尾翼后缘',
    'plate': '尾翼端板', 'rearCut': '尾翼下缘',
}
ANGLE = {'wing': '前翼', 'nose': '鼻锥', 'mirrors': '后视镜',
         'intake': '进气口', 'halo': 'Halo', 'rear': '尾翼'}
SLUGS = {'redbull': 'red-bull-racing', 'aston_martin': 'aston-martin', 'rb': 'racing-bulls'}
EVENTS = {
    'F1_Grand_Prix_Of_Japan___Practice': '日本站 · 练习赛',
    'F1_Grand_Prix_Of_Japan___Qualifying': '日本站 · 排位赛',
    'F1_Grand_Prix_Of_Japan': '日本站',
    'F1_Grand_Prix_Of_Australia': '澳大利亚站',
    'F1_Grand_Prix_Of_China___Sprint__Qualifying': '中国站 · 冲刺排位赛',
    'F1_Grand_Prix_of_Brazil___Qualifying': '巴西站 · 排位赛',
    'Formula_1_Testing_in_Bahrain___Day_1': '巴林季前测试 · 第一天',
    'Formula_1_Testing_in_Bahrain___Day_3': '巴林季前测试 · 第三天',
}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def digest(data):
    return sha256(data).hexdigest()


def check(ok, label):
    if not ok:
        raise ValueError(f'Alignment data mismatch: {label}')


def by_id(items, field='id'):
    out = {row[field]: row for row in items}
    check(len(out) == len(items) == 11, field)
    return out


def observations(item):
    values = []
    for field, label in ANGLE.items():
        entries = item[field]
        check(len(entries) in (2, 4), (item['id'], field))
        for i in range(0, len(entries), 2):
            pair = entries[i:i+2]
            if None not in pair:
                # Use measurement index, not an inferred driver's left/right.
                suffix = (' A', ' B')[i//2] if len(entries) == 4 else ''
                values.append((field, pair, label + suffix))
    return values


def surveys():
    side = read(HERE/'bahrain.json')
    angles = by_id(read(HERE/'oblique.json'))
    sides = by_id(side['studies'])
    check(list(SIDE) == side['fields'] and angles.keys() == sides.keys(), 'surveys')
    check(urlsplit(side['source']).netloc == 'f1newsjp.com' and
          urlsplit(side['second']).netloc == 'www.formula1.com', 'references')
    rig = read(HERE/CALIBRATION)
    check(rig['unit'] == '1/8 mm' and (rig['frontX'], rig['rearX']) == (-1645, 1745)
          and len(rig['positiveZ']) == 2, 'fixed camera fixture')
    used = set()
    for key, item in sides.items():
        p, r = item['plate'], item['row']
        check(p in (1, 2) and item['frame'] == [1200, 300 if p == 1 else 250] and
              1 <= r <= 4+p and len(item['points']) == 18, key)
        used.add((p, r))
        photo = angles[key]
        check(len(photo['lens']) == 7 and len(photo['tyres']) == 4 and
              all(len(box) == 4 for box in photo['tyres']) and
              any(v is not None for box in photo['tyres'] for v in box), (key, 'pose'))
        url = urlsplit(photo['url'])
        check(url.scheme == 'https' and url.netloc == 'media.formula1.com' and
              '/trackside-images/2026/' in url.path and url.path.endswith('.webp') and
              '/c_fit,w_3200,h_1800/' in url.path, key)
    check(len(used) == 11 and sum(len(observations(a)) for a in angles.values()) == 97, 'landmarks')
    return side, sides, angles


def match(row, survey, angle):
    if angle:
        names = [(key, xy) for key, xy, _ in observations(survey)]
        check(names == [(p['name'], p['observed']) for p in row['points']], row['id'])
        fit = [p['matched'] for p in row['points']]
    else:
        fit = row['matched']
    result = dict(fit=fit, mean=row['meanPixels'], peak=row['maxPixels'])
    if angle:
        if 'mountedTyrePixels' in row:
            wheel = row['mountedTyrePixels']
            check(isinstance(wheel, (float, int)) and math.isfinite(wheel) and wheel >= 0,
                  (row['id'], 'tyre bounds'))
            result['mountedTyrePixels'] = wheel
    else:
        rows = row['rows']
        width, height = survey['frame']
        check(len(rows) == height and any(rows) and
              all(len(line) % 2 == 0 and line == sorted(set(line))
                  and all(isinstance(x, int) and 0 <= x <= width for x in line)
                  for line in rows), (row['id'], 'silhouette'))
        result.update(percent=row['meanPercent'], mask=digest(compact(rows).encode()))
    measure(result, survey, angle)
    return result


def measure(result, survey, angle):
    ref = [xy for _, xy, _ in observations(survey)] if angle else survey['points']
    w, h = (768, 432) if angle else survey['frame']
    check(all(0 <= x <= w and 0 <= y <= h for x, y in ref), survey['id'])
    residuals = [math.dist(p, q) for p, q in zip(result['fit'], ref, strict=True)]
    check(abs(mean(residuals)-result['mean']) <= .000501 and
          abs(max(residuals)-result['peak']) <= .000501, (survey['id'], angle, 'pixels'))
    if not angle:
        projected = math.dist(survey['front'], survey['rear'])
        check(abs(100*mean(residuals)/projected-result['percent']) <= .0000501, survey['id'])


def survey_hashes(filename):
    # Reports can travel between a Windows checkout (CRLF) and the LF package.
    raw = (HERE/filename).read_bytes().replace(b'\r\n', b'\n')
    # The first studies had LF internally and a PowerShell CRLF terminator.
    return (digest(raw), digest(raw.replace(b'\n', b'\r\n')),
            digest(raw.removesuffix(b'\n')+b'\r\n'))


def survey_ids():
    return [survey_hashes(filename)[0] for filename in ('bahrain.json', 'oblique.json')]


def reports(side, angle, sides, angles):
    check(side['mesh'] == angle['mesh'] and re.fullmatch(r'[a-f0-9]{64}', side['mesh']), 'mesh')
    for report, filename in ((side, 'bahrain.json'), (angle, 'oblique.json')):
        check(report['survey'] in survey_hashes(filename), filename)
    check(side['landmarks'] == 198 and angle['landmarks'] == 97 and
          side['unit'] == 'source px' and angle['size'] == [768, 432], 'units')
    s, a = by_id(side['cars']), by_id(angle['cars'])
    check(s.keys() == a.keys() == sides.keys(), 'report roster')
    results = {}
    for key in s:
        check(s[key]['code'] == a[key]['code'], key)
        results[key] = (match(s[key], sides[key], False), match(a[key], angles[key], True))
    calibrated = 'calibration' in angle
    if calibrated:
        check(angle['calibration'] in survey_hashes(CALIBRATION), 'camera calibration')
    check(all(('mountedTyrePixels' in row) == calibrated for row in a.values()),
          'mounted tyre observations')
    return results


def drawing(raw, car, side, angle, rows):
    """Project at pixel centres with the exact cameras in the score calculations.

    Shade the mesh's vertex normals only. Two masks share one triangle list,
    excluding the translucent layer just as in registration.measure.
    """
    import numpy as np
    from PIL import Image
    from embreex.mesh_construction import TriangleMesh
    from embreex.rtcore_scene import EmbreeScene
    import oblique
    import registration
    from grid import GRID
    from ray_tree import read_block

    xyz, triangles, regions = registration.parts(raw, car)
    faces = triangles[regions['car']]
    vertices = np.vstack([read_block(raw, idx)[0] for idx in (0, 1+GRID.index(car))])

    def render(width, height, origins, rays, scale, mask=None):
        scene = EmbreeScene()
        mesh = TriangleMesh(scene, xyz/scale, faces)
        result = scene.run((origins/scale).astype('f'), (rays/scale).astype('f'), output=1)
        del mesh, scene
        ids = result['primID']
        hit = ids >= 0
        if mask is not None:
            for line, expected in zip(hit.reshape(height, width), mask, strict=True):
                runs = np.flatnonzero(np.diff(np.r_[False, line, False].astype('i1')))
                check(runs.tolist() == expected, (car.id, 'side silhouette'))
        face = faces[ids[hit]]
        u, v = (result[k][hit, None] for k in ('u', 'v'))
        indices = vertices[face]
        # Interpolate packed normals to keep smooth surfaces and sharp part seams.
        n0, n1, n2 = (indices[:, i, 3:6].astype('f') for i in range(3))
        n = n0*(1-u-v) + n1*u + n2*v
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1.e-6)
        eye = -rays[hit].astype('f')
        eye /= np.linalg.norm(eye, axis=1, keepdims=True)
        dot = np.sum(n*eye, axis=1)
        sky = (2*n[:, 1]*dot-eye[:, 1]).clip(-1, 1)
        lift = (n[:, 1]*np.sign(dot)+1)*.5
        rim = (1-np.abs(dot))**3
        mat = indices[:, 0, 6] % 32
        alloy = np.where(np.isin(mat, [1, 2, 3, 18]), 1., .54)
        alloy[mat == 5] = .24
        alloy[mat == 4] = .79
        bright = 32 + alloy*(61+91*lift+59*np.exp(-((sky-.43)/.16)**2)
                              +26*np.exp(-((sky+.62)/.09)**2)) + 30*rim
        # Contact and silhouette detail from differences in the visible depth map.
        depth = result['tfar'].reshape(height, width).copy()
        depth[~hit.reshape(height, width)] = 1.e6
        if scale != 1:
            depth *= np.linalg.norm(rays[len(rays)//2])
        for dy, dx in ((1, 0), (0, 1), (0, -1), (-1, 0)):
            delta = (depth - np.roll(depth, (dy, dx), axis=(0, 1))).ravel()[hit]
            bright *= 1-.19*np.clip((delta-9)/58, 0, 1)
        pixels = np.zeros((width*height, 4), np.uint8)
        pixels[hit, :3] = bright.clip(0, 255).astype('u1')[:, None]
        pixels[hit, 3] = 255
        data = BytesIO()
        Image.fromarray(pixels.reshape(height, width, 4)).save(data, 'WEBP', quality=90, method=4)
        return b64encode(data.getvalue()).decode('ascii')

    def grid(w, h):
        y, x = np.mgrid[:h, :w]
        return np.column_stack((x.ravel(), y.ravel())) + .5

    uv, origin, back, k = registration.lens(car, side)
    rays = (grid(*side['frame']) - origin) @ (uv/k**2) + back*4000
    side_img = render(*side['frame'], rays, np.broadcast_to(-back, rays.shape), 1, rows)
    centre, frame, back, d, zoom, c = oblique.lens(angle['lens'])
    rays = (grid(768, 432) - c) @ frame/zoom - back*d
    angle_img = render(768, 432, np.broadcast_to(centre + back*d, rays.shape), rays, 1000.)
    return side_img, angle_img


def refs(study, angles):
    # Only read the dimensions and file names. Never include a reference image.
    from PIL import Image
    refs = {r['url']: r for fname in ('technical', 'gp', 'sources')
            for r in read(study/(fname+'.json'))}
    sizes = {}
    for i, url in enumerate(PLATES, 1):
        record = refs[url]
        with Image.open(study/record['file']) as photo:
            check(record['id'] == f'jp{i}' and photo.size == (1200, 1500), url)
    for key, item in angles.items():
        record = refs[item['url']]
        with Image.open(study/record['file']) as photo:
            check(record['id'] == key and photo.size in ((3200, 1800), (3199, 1800)), key)
            sizes[key] = list(photo.size)
    return sizes


def revision(key):
    check(isinstance(key, str) and re.fullmatch(r'Pass[1-9]\d*', key), 'revision')
    return int(key[4:])


def candidates(last):
    # 4/7 repeated the measured points. 15, 18 and 19 scored identically.
    # 16/17 temporarily counted the mirror vane as part of the mirror housing.
    check(revision(last) >= 18, 'release revision')
    if revision(last)>61:
        return (*HISTORY_STAGES,'Pass19','Pass58','Pass59','Pass60','Pass61',last)
    if revision(last)>60:
        return (*HISTORY_STAGES,'Pass19','Pass58','Pass59','Pass60',last)
    if revision(last)>59:
        return (*HISTORY_STAGES,'Pass19','Pass58','Pass59',last)
    if revision(last)>58:
        # The last pre-bridge study is a fixed comparator. Preserve the
        # actual masks and measurements alongside the delivered edition.
        return (*HISTORY_STAGES,'Pass19','Pass58',last)
    if revision(last)>19:
        # The previous delivered set contains all 22 hashed drawings.
        # Pass18 was an intermediate render of the same measured stations.
        return (*HISTORY_STAGES,'Pass19',last)
    return (*HISTORY_STAGES, *(() if last == 'Pass18' else ('Pass18',)), last)


def portrait(record, key):
    graphic = record['image']
    pic = b64decode(graphic, validate=True)
    check(pic[:4] == b'RIFF' and pic[8:12] == b'WEBP' and
          digest(graphic.encode()) == record['sha'], (key, 'drawing'))
    return graphic


def capture(study, resources, final, sides, angles, last, archive, preview):
    """Archive selected measurements. The final row comes from release Checks."""
    cached = read(archive) if archive.exists() else {}
    reusable = cached.get('surveys') == survey_ids()
    previous = {entry['key']: (i, entry) for i, entry in
                enumerate(cached.get('stages', []))} if reusable else {}
    old = by_id(cached['cars']) if previous else {}
    if preview:
        check(old, 'preview needs the existing archive for vehicle labels')
        fleet = {k: {name: c[name] for name in ('id', 'team', 'code', 'size')}
                 for k, c in old.items()}
    else:
        os.environ['ATELIER_SERIES'] = 'track'
        os.environ['OPENBLAS_NUM_THREADS'] = '1'
        from grid import GRID
        sizes = refs(study, angles)
        vehicles = {car.id: car for car in GRID}
        fleet = {key: dict(id=key, team=c.team, code=c.code, size=sizes[key])
                 for key, c in vehicles.items()}
    for car in fleet.values():
        car.update(side=[], angle=[])
    history = dict(schema=2, mesh=final[0]['mesh'], surveys=survey_ids(),
                   calibration=survey_hashes(CALIBRATION)[0], stages=[], cars=list(fleet.values()))
    released = reports(*final, sides, angles)
    check(last!='Pass61' or final[0]['mesh']==PRE_KEEL, 'Pass61 holds the pre-keel study')
    check(last!='Pass60' or final[0]['mesh']==PRE_ROOT, 'Pass60 holds the pre-root study')
    check(last!='Pass59' or final[0]['mesh']==PRE_NOSE,
          'Pass59 is the protected pre-nose study. Capture the new mesh as Pass62.')
    for stage in candidates(last):
        if stage in ('Pass19','Pass58','Pass59','Pass60','Pass61') and stage!=last:
            check(stage in previous and cached['schema']==2,f'missing archived {stage} drawings')
            index,snapshot=previous[stage]
            if stage=='Pass61':
                check(snapshot['mesh']==PRE_KEEL, 'lost prior lower rail and halo reference')
            if stage=='Pass60':
                check(snapshot['mesh']==PRE_ROOT, 'lost prior nose and cockpit study')
            if stage=='Pass59':
                check(snapshot['mesh']==PRE_NOSE, 'lost pre-nose reference')
            # A previous release is immutable. Its source is the archived
            # drawing set and saved measurements, not a fresh mesh export.
            # validate() rechecks the points, hashes and grid means below.
            history['stages'].append(dict(snapshot))
            for key,car in fleet.items():
                for kind in ('side','angle'):
                    record=old[key][kind][index]
                    portrait(record,(stage,key,kind))
                    car[kind].append(dict(record))
            print(stage,'archived release',flush=True)
            continue
        if stage == last:
            side, angle = final
            scores = released
        else:
            side, angle = (read(study/f'{stage}{suffix}.json') for suffix in ('', '-angles'))
            scores = reports(side, angle, sides, angles)
            if stage == 'Pass18' and all(
                    past[0]['fit'] == released[key][0]['fit'] and past[1] == released[key][1]
                    for key, past in scores.items()):
                continue
        mounted = stage != 'Base' and revision(stage) >= 13
        check(mounted == ('calibration' in angle), (stage, 'fixture'))
        desc = dict(key=stage, side=side['meanPercent'], angle=angle['meanPixels'], mesh=side['mesh'])
        if mounted:
            desc['mountedTyrePixels'] = round(mean(row['mountedTyrePixels'] for row in angle['cars']), 3)
        history['stages'].append(desc)
        rows = by_id(side['cars'])
        index, saved = previous.get(stage, (None, {}))
        reuse = saved.get('mesh') == desc['mesh']
        # The v1 archive illustrated P8 with its finished mesh. Its reported
        # landmarks and silhouette agree. Preserve the drawing's true origin.
        if reuse and 'drawingMesh' in saved:
            desc['drawingMesh'] = saved['drawingMesh']
        elif reuse and cached['schema'] == 1 and stage == 'Pass8':
            desc['drawingMesh'] = cached['mesh']
        raw = None
        for key, car in fleet.items():
            check(car['code'] == rows[key]['code'], key)
            images = []
            if reuse:
                for kind, result in zip(('side', 'angle'), scores[key], strict=True):
                    old_record = old[key][kind][index]
                    check(all(old_record[k] == value for k, value in result.items()), (stage, key, kind))
                    if 'image' in old_record:
                        images.append(portrait(old_record, (stage, key, kind)))
            if len(images) != 2:
                if preview:
                    scores[key][0]['outline'] = rows[key]['rows']
                    images = [None, None]
                else:
                    if raw is None:
                        path = (resources/'Track/Atelier.mesh' if stage == last else
                                resources/'Atelier.mesh' if stage == 'Base' else study/f'{stage}.mesh')
                        raw = path.read_bytes()
                        check(digest(raw) == side['mesh'], path)
                    images = drawing(raw, vehicles[key], sides[key], angles[key], rows[key]['rows'])
            for kind, result, image in zip(('side', 'angle'), scores[key], images, strict=True):
                if image is not None:
                    result.update(image=image, sha=digest(image.encode()))
                car[kind].append(result)
        print(f'{stage}: {desc["side"]:.4f}% / {desc["angle"]:.3f} px', flush=True)
    return history


def validate(data, release, sides, angles, contacts, preview):
    keys = [s['key'] for s in data['stages']]
    check(data['schema'] == 2 and keys and
          (tuple(keys) == candidates(keys[-1]) or
           (revision(keys[-1]) > 18 and tuple(keys) == (*HISTORY_STAGES, keys[-1]))), 'schema')
    check(data['surveys'] == survey_ids() and
          data['calibration'] == survey_hashes(CALIBRATION)[0], 'archived observations')
    check(data['stages'][-1]['mesh'] == data['mesh'], 'archived release')
    parts = {}
    if contacts is not None:
        check(contacts['mesh'] == data['mesh'] and contacts['extensionMM'] == .12, 'contacts')
        parts = by_id(contacts['cars'], 'code')
        check(sum(d['parts'] for d in parts.values()) == contacts['parts'], 'part count')
    else:
        check(preview, 'missing contact report')
    cars = by_id(data['cars'])
    check(cars.keys() == release.keys(), 'team names')
    for key, car in cars.items():
        if parts:
            part = parts[car['code']]
            check(part['componentCount'] == 1 and part['parts'] == part['connected'] and
                  not part['unlinked'], car['code'])
        for index, (kind, ref) in enumerate((('side', sides[key]), ('angle', angles[key]))):
            stages = car[kind]
            check(len(stages) == len(keys), (key, kind))
            for stage, score in zip(keys, stages, strict=True):
                measure(score, ref, index == 1)
                if kind == 'angle':
                    check(('mountedTyrePixels' in score) == (stage != 'Base' and revision(stage) >= 13),
                          (key, stage, 'mounted tyres'))
                if 'image' in score:
                    portrait(score, (stage, key, kind))
                else:
                    check(preview, (stage, key, 'missing CAD projection, run --capture'))
                    if kind == 'side':
                        check(digest(compact(score['outline']).encode()) == score['mask'],
                              (stage, key, 'outline'))
            actual = release[key][index]
            check(actual == {k: stages[-1].get(k) for k in actual}, (key, kind, keys[-1]))
            # Always display the final coordinates from the supplied release.
            stages[-1].update(actual)
    for i, desc in enumerate(data['stages']):
        for kind, stat, tol in [('side', 'percent', .0000501), ('angle', 'mean', .000501)]:
            avg = mean(car[kind][i][stat] for car in cars.values())
            check(abs(desc[kind]-avg) <= tol, (desc['key'], kind, 'grid mean'))
        if 'mountedTyrePixels' in data['cars'][0]['angle'][i]:
            avg = mean(car['angle'][i]['mountedTyrePixels'] for car in cars.values())
            check(abs(desc['mountedTyrePixels']-avg) <= .000501, (desc['key'], 'tyre mean'))
    return parts


def build(folder, study=None, resources=HERE.parents[1]/'Paddock/Resources',
          history=HISTORY, final_stage=None, preview=False):
    meta, sides, angles = surveys()
    checks = folder/'Checks'
    side, angle = [read(checks/f'{key}.json') for key in ('Side', 'Angles')]
    contact_path = checks/'Contacts.json'
    contacts = read(contact_path) if contact_path.exists() else None
    release = reports(side, angle, sides, angles)
    check('calibration' in angle, 'final camera fixture')
    if study:
        # An explicitly selected output can be bootstrapped from the distributed history.
        cached = history if history.exists() else HISTORY
        data = capture(study, resources, (side, angle), sides, angles,
                       final_stage or DEFAULT_RELEASE, cached, preview)
    else:
        data = read(history)
    check(data['mesh'] == side['mesh'], 'released mesh, refresh archive with --capture')
    check(final_stage is None or data['stages'][-1]['key'] == final_stage, 'release name')
    check({c['id']: c['code'] for c in data['cars']} ==
          {c['id']: c['code'] for c in side['cars']}, 'codes')
    parts = validate(data, release, sides, angles, contacts, preview)
    check(data['stages'][-1]['side'] == side['meanPercent'] and
          data['stages'][-1]['angle'] == angle['meanPixels'], 'final means')
    if study:
        history.write_text(json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False)+'\n',
                           encoding='utf-8', newline='\n')
    for car in data['cars']:
        key = car['id']
        s, a = sides[key], angles[key]
        fields = observations(a)
        code = car['code'].replace(' ', '-')
        check(re.fullmatch(r'[A-Za-z0-9-]+', code), 'studio filename')
        car.update(official='https://www.formula1.com/en/teams/'+SLUGS.get(key, key),
                   parts=parts[car['code']]['parts'] if parts else None,
                   studio={kind: f'Studio/{code}-{kind}.png' for kind in ('side', 'angle')},
                   base=dict(side=dict(page=PLATES[s['plate']-1], frame=s['frame'], row=s['row'],
                                       plate=s['plate'], rear=s['rear'], front=s['front'],
                                       points=s['points'], names=list(SIDE.values())),
                             angle=dict(page=a['url'], frame=[768, 432],
                                        event=EVENTS[a['url'].split('/')[-2]],
                                        boundaries=sum(v is not None for tyre in a['tyres'] for v in tyre),
                                        points=[p for _, p, _ in fields],
                                        names=[n for _, _, n in fields])))
    data.update(source=meta['source'], gallery=meta['second'], preview=preview,
                tolerance=contacts['extensionMM'] if parts else None)
    template = (HERE/'audit_track.html').read_text(encoding='utf-8')
    token = '__ALIGNMENT_DATA__'
    check(template.count(token) == 1, 'template')
    output = folder/'Alignment.html'
    output.write_text(template.replace(token, compact(data).replace('<', r'\u003c')),
                      encoding='utf-8', newline='\n')
    views = sum('image' in row for car in data['cars'] for k in ('side', 'angle') for row in car[k])
    print(f'{output.name}: {output.stat().st_size:,} bytes, 11 cars, {len(data["stages"])} stages, '
          f'198 + 97 observations, {views} CAD views'+(' (preview)' if preview else ''))
    return output


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('directory', type=Path, help='Track directory containing Checks/')
    cli.add_argument('--capture', type=Path, help='refresh history from TrackStudy and release Checks')
    cli.add_argument('--history', type=Path, default=HISTORY, help='alternate history file')
    cli.add_argument('--final-stage', help=f'release revision name when capturing, default {DEFAULT_RELEASE}')
    cli.add_argument('--preview', action='store_true', help='allow pending CAD projections and contacts')
    cli.add_argument('--resources', type=Path, default=HERE.parents[1]/'Paddock/Resources')
    args = cli.parse_args()
    build(args.directory, args.capture, args.resources, args.history, args.final_stage, args.preview)
