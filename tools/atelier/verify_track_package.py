"""Verify a moved Grid, an installed Source tree, or a sealed ZIP offline.

Uses only the standard library. The ZIP path never extracts files. Read each
member to EOF to check CRC and SHA-256 without retaining every render in RAM.
"""
from argparse import ArgumentParser
from base64 import b64decode
from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import gzip
import json
import re
import stat
import struct

import pack_track as plan
import road_assets
from pack_track import ASSETS, BASE, ROAD, STILLS, TOOLS, VIEWS, require


class Files:
    def __init__(self, paths=None, archive=None, sums=None):
        self.paths = paths
        self.archive = archive
        self.hashes = {} if sums is None else sums.copy()
        self.names = set(self.hashes if archive else paths)
        require(len(self.names) == len({n.casefold() for n in self.names}), 'Colliding filenames')
        for name in self.names:
            plan.check_name(name)
            if not archive:
                path = paths[name]
                require(path.is_file() and not path.is_symlink() and path.stat().st_size > 0, 'Missing '+name)

    def read(self, name, length=-1):
        with self.open(name) as stream:
            return stream.read(length)

    def open(self, name):
        return self.archive.open(name) if self.archive else self.paths[name].open('rb')

    def data(self, name):
        return json.loads(self.read(name))

    def size(self, name):
        if self.archive:
            return self.archive.getinfo(name).file_size
        return self.paths[name].stat().st_size

    def digest(self, name):
        if name not in self.hashes:
            with self.open(name) as stream:
                self.hashes[name] = road_assets.digest(stream)
        return self.hashes[name]

    def match(self, name, value):
        require(self.digest(name) == value, 'Digest mismatch '+name)


# Allow portable Windows system-font references, but reject local build paths
# and file URLs in reports, HTML, rebuild scripts and model metadata.
PRIVATE = re.compile(rb'(?i)(?<![\w])(?:[a-z]:[\\/]+(?!windows[\\/]+fonts)(?=[\w.])|file:[\\/]{2,}|'
                     rb'/(?:users|home|tmp|private/var)/|[\\/](?:\.codex|\.worktrees)[\\/])')


def check_text(name, data):
    require(not PRIVATE.search(data), 'Local workstation path in '+name)


def livery_references(files, cars, helmet):
    references = files.data(TOOLS+'same_number.json')
    require(set(references) == {car['id'] for car in cars.values()}, 'Incomplete same-number references')
    for stem, car in cars.items():
        row = references[car['id']]
        driver = helmet['vehicles'][stem]
        require(row['id'] == car['id'] and row['code'] == car['code'] and
                row['number'] == car['number'] == driver['number'] and row['driverUrl'] == driver['officialDriver'],
                'Incorrect car or driver reference '+stem)
        require(date.fromisoformat(row['date']).year == 2026 and
                all(row[key].strip() for key in ('driver', 'driverZh', 'credit', 'event')) and
                row['image'].startswith('https://media.formula1.com/image/upload/') and
                '/trackside-images/2026/' in row['image'] and
                row['numberUrl'].startswith('https://www.formula1.com/en/results/2026/races/') and
                row['source'].startswith('https://www.formula1.com/en/latest/article/'),
                'Incomplete or invalid photo credit '+stem)
    return references


def check_sources(files, cars, helmet, movies):
    refs = files.data('Source/assets_ref/index.json')
    files.match('Source/specs/fia_2026_11teams_spec.json', refs['specSHA256'])
    require({r['model'] for r in refs['teams'].values()} == set(cars), 'Reference or chassis mismatch')
    rows = road_assets.catalogue(files.read(TOOLS+'road_assets.json'))
    road_assets.catalogue(files.read(ROAD+'surfaces.json'))
    for row in rows:
        files.match(ROAD+row['file'], row['sha256'])
    for name, value in plan.helmet_files(helmet, cars).items():
        files.match(name, value)
    files.match('Source/studio_small_03_1k.hdr', '30933d55e45f0795daf49f3cbefbe0e5ebcb821ee04fb0a2818c02ffc3938817')
    base = BASE+'AtelierStills/'
    for name in (base+'front-stage.jpg', base+'hero-stage.jpg'):
        require(files.read(name, 3) == b'\xff\xd8\xff', name)
    require(len(files.read(ASSETS+'Atelier.coat')) == 64*516*5*8, 'Expected Track coating')
    mesh = bytes.fromhex(files.digest(ASSETS+'Atelier.mesh'))
    for ext in ('field', 'wet', 'shade', 'light', 'rays'):
        name = ASSETS+'Atelier.'+ext
        head = files.read(name, 52)
        at = 16 if ext in ('light', 'rays') else 20
        require(head[at:at+32] == mesh, 'Stale assembly data '+name)
        if ext == 'field':
            require(struct.unpack_from('<5I', head) == (0x31464450, 11, 240, 48, 88), name)
    seen = set()
    for stem in cars:
        plate = ASSETS+stem+'.png'
        require(files.read(plate, 26)[16:] == struct.pack('>2I2B', 4096, 3072, 8, 6), plate)
        for view in plan.MOBILE_VIEWS:
            name = STILLS+stem+'-'+view+'.jpg'
            data = files.read(name)
            require(data.startswith(b'\xff\xd8\xff') and data.endswith(b'\xff\xd9'), name)
            seen.add(sha256(data).digest())
        if movies:
            name = STILLS+stem+'-light.mp4'
            require(files.read(name, 8)[4:] == b'ftyp', name)
    require(len(seen) == 110, 'Expected 110 distinct mobile stills')


def embedded(html, key):
    start = html.index(b'id="'+key+b'"')
    pos = html.index(b'>', start)+1
    return html[pos:html.index(b'</script>', pos)]


class HelmetBooklet(HTMLParser):
    """A local-only image page may credit external sources through ordinary links."""
    def __init__(self):
        super().__init__()
        self.local = False
        self.images = set()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == 'meta' and attrs.get('name') == 'paddock-proof':
            self.local = attrs.get('content') == 'helmet-fits-local-v1'
        if tag == 'img':
            self.images.add(attrs.get('src'))
        else:
            require('src' not in attrs, 'Unexpected embedded helmet media')
        require('srcset' not in attrs and 'poster' not in attrs, 'Unexpected helmet thumbnails')
        if tag != 'a':
            require('href' not in attrs, 'Unexpected helmet media link')


def check_helmets(files, cars, helmet):
    """Validate the optional helmet library and the separate review booklet."""
    root = 'Track/Checks/Proofs/Helmets/'
    included = {name.removeprefix(root) for name in files.names if name.startswith(root)}
    library = {'Verified.json', 'HelmetLibrary.blend'}
    if included & library:
        require(library <= included, 'Incomplete helmet library')
        record = files.data(root+'Verified.json')
        files.match(root+'HelmetLibrary.blend', record['archiveSHA256'])
        require(record['sha256'] == helmet['transfers'] and set(record['collections']) == set(cars)
                and record['previews'] == 11 and record['checkedAfterOpening'] is True and
                record['checkedAfterAppending'] is True, 'Stale helmet library')
    if not (included-library):
        return
    shots = {f'Cycles/{stem}-{view}-h.png' for stem in cars for view in ('front', 'side', 'detail')}
    shots.update(('Cycles/W17-front-silver-h.png', 'Cycles/W17-detail-silver-h.png'))
    booklet = {'index.html', 'helmets.jpg', 'cockpits.jpg', 'sources.json', 'Ink2.json', 'Ink4-W17.json'}
    require(included-library == booklet | shots, 'Incomplete helmet booklet')
    page = files.read(root+'index.html')
    proof = HelmetBooklet()
    proof.feed(page.decode('utf-8'))
    proof.close()
    require(proof.local and proof.images == shots and b'data:' not in page.lower()
            and b'references.jpg' not in page and b'overview.jpg' not in page, 'Private comparison booklet')
    # The working comparison and the public all-Cycles proof have two identical
    # filenames. Bind the public edition explicitly to prevent mixing copies.
    files.match(root+'index.html', '30b3b95625b136ccb81d7a78c9b00e8fa68411db5ad1c78f59e7ffe04fc2b3bd')
    files.match(root+'cockpits.jpg', 'a950aaecc0c7adbe6fb747339d82f2a8b4ecac9b71fa39350028b28cb1afc131')
    require(files.data(root+'sources.json') == helmet, 'Stale helmet source credits')
    vehicles = files.data(root+'Ink2.json')['vehicles']
    require(set(vehicles) == set(cars), 'Incomplete cockpit fit report')
    for stem, row in [*vehicles.items(), ('W17', files.data(root+'Ink4-W17.json'))]:
        variants = (stem, 'W17-Silver') if stem == 'W17' else (stem,)
        require(row['intersections'] == 0 and set(row['transfers'].values()) ==
                {helmet['transfers'][key] for key in variants}, 'Incorrect helmet fit '+stem)


def check_alignment(files, cars):
    """The alignment page embeds the measurement history plus links to the final frames."""
    history = files.data(TOOLS+'alignment_history.json')
    page = json.loads(embedded(files.read('Track/Alignment.html'), b'data'))
    files.match(ASSETS+'Atelier.mesh', history['mesh'])
    require(page['preview'] is False and all(history[key] == page[key]
            for key in ('schema', 'mesh', 'surveys', 'calibration', 'stages')), 'Stale alignment page')
    rows = {row['id']: row for row in page['cars']}
    require(len(rows) == len(page['cars']) == len(history['cars']) == 11, 'Alignment roster')
    for entry in history['cars']:
        row = rows[entry['id']]
        stem = entry['code'].replace(' ', '-')
        require(cars[stem]['id'] == row['id'] and all(row[key] == value for key, value in entry.items()),
                'Incorrect alignment history '+stem)
        for view in ('side', 'angle'):
            require(row['studio'][view] == f'Studio/{stem}-{view}.png', 'Incorrect alignment link '+stem)


def check_outlines(files, data):
    archive = files.data('Track/Checks/Outlines.json')
    require(data['outlines']==archive and archive['scale']==3, 'Stale outline projection')
    files.match(ASSETS+'Atelier.mesh',archive['mesh'])
    require(set(archive['inputs'])=={'oblique.json','bahrain.json','support_views.json',
                                     'track_projection.py','track_outlines.py','track_nose_check.py',
                                     'nose_points.json','nose_registration.py','track_root_check.py',
                                     'track_root.py','track_halo.py'},'Missing pose files')
    require(set(archive['records'])=={'Side.json','Angles.json','NoseVolume.json'},'Missing outline checks')
    for name, expected in archive['inputs'].items():
        files.match(TOOLS+name,expected)
    metrics={}
    for name, expected in archive['records'].items():
        key='Track/Checks/'+name
        files.match(key,expected)
        current=files.data(key)
        require(current['mesh']==archive['mesh'],'Outline and pose use different cars')
        if name=='NoseVolume.json':
            noses=current['cars']
        else:
            metrics['side' if name=='Side.json' else 'angle']={c['id']:c for c in current['cars']}
    side={d['id']:[d['points'][i] for i in (0,2,3,4,5)]
          for d in files.data(TOOLS+'bahrain.json')['studies']}
    slant={d['id']:d['uv'] for d in files.data(TOOLS+'nose_points.json')}
    rows={r['id']:r for r in data['cars']}
    require(set(archive['cars'])==set(rows),'Incomplete outline set')
    for team, shots in archive['cars'].items():
        require(set(shots)=={'side','angle','survey'},'Missing outline view')
        for view, frame in shots.items():
            w,h=rows[team][view]['frame']
            require(frame['frame']==[w,h] and .018<frame['hits']/(w*h*9)<.92,
                    'Invalid projected coverage '+team)
            def path_check(path,minimum):
                require(minimum<len(path)<250000 and path.startswith('M') and
                        re.fullmatch('[M0-9, ]+',path),'Invalid outline path')
                for piece in path[1:].split('M'):
                    points=[tuple(map(int,xy.split(','))) for xy in piece.split(' ')]
                    require(len(points)>1 and all(0<=x<=3*w and 0<=y<=3*h for x,y in points),
                            'Out-of-frame contour '+team+' '+view)
            for key in ('outside','inside'):
                path_check(frame[key],1000)
            def check_curve(path):
                require(set(path)=={'prior','clear','behind','visible','occluded'} and
                        25<path['visible']<w*h and 0<=path['occluded']<w*h,
                        'Invalid qualitative outline '+team+' '+view)
                for kind in ('prior','clear','behind'):
                    if kind!='behind' or path[kind]:
                        path_check(path[kind],8)
                require(not path['behind'] or path['occluded']>=2,'False obstruction '+team)
            check_curve(frame['hoop'])
            n,avg=frame['reading']
            if view in metrics:
                path_check(frame['tip']['seated'],8)
                tip=frame['tip']
                measured=noses[metrics['side'][team]['code'].replace(' ','-')]['observed']
                field='sidePx' if view=='side' else 'obliquePx'
                require(tip['errors']==[measured[k][field] for k in ('prior','current')]
                        and tip['points']==(side if view=='side' else slant)[team]
                        and len(tip['points'])==(5 if view=='side' else measured['points'])
                        and 25<tip['visible']<w*h and 0<=tip['occluded']<w*h,
                        'Mismatched nose observation '+team)
                if view=='angle':
                    plan.check_sightlines(tip,team)
                else:
                    require('sights' not in tip,'Oblique samples on a side view')
                path_check(tip['prior'],8)
                path_check(tip['clear'],8)
                if tip['behind']:
                    path_check(tip['behind'],8)
                    require(tip['occluded']>=2,'Spurious obstruction '+team)
                elif view=='side':
                    raise ValueError('Missing endplate occlusion '+team)
                result=metrics[view][team]
                anchors=result['matched' if view=='side' else 'points']
                require([len(anchors),result['meanPixels']]==[n,avg],'Incorrect registration readout')
            else:
                check_curve(frame['tip'])
                require(8<=n<=16 and 0<=avg<30,'Invalid wheel reading')


def check_review(files, cars):
    """Reject local URLs, stale revisions and orphaned side or angle stills."""
    from track_review import lit_surface
    levels=files.data('Track/Checks/LightLevels.json')
    fields=files.data('Track/Checks/SurveyMarks.json')
    data = json.loads(embedded(files.read('Track/Review.html'), b'data'))
    check_outlines(files,data)
    notes = files.data(TOOLS+'side_review.json')
    require(data['private'] is False and data['gallery'] == 'Track.html'
            and data['alignment'] == 'Alignment.html' and data['longitudinal']=='Longitudinal.html', 'Non-portable review page')
    by_id = {row['id']: row for row in data['cars']}
    require(len(data['cars']) == len(by_id) == 11, 'Incomplete review roster')
    skins=files.data('Track/Checks/NoseVolume.json')['cars']
    require(data['sections']=={tag:r['underside'] for tag,r in skins.items()},
            'Cross-section display does not match the mounted shell')
    for stem, car in cars.items():
        row = by_id[car['id']]
        require(row['notes']['changes'] and row['notes']['changes'] == notes[car['id']]['changes'],
                'Unrecorded revisions '+stem)
        require(not row['angle'].get('photo') and not row['survey'].get('photo'),
                'Private photo in public review')
        require(data['structure']=='Structure.html' and
                row['survey']['sha256']==notes[car['id']]['surveySHA256'], 'Stale survey '+stem)
        expected_light=lit_surface(levels,fields,car['id'],stem)
        require(row['survey']['light']==expected_light, 'Stale brightness panel '+stem)
        for view, stage, path in (
                ('side', 'first', f'Checks/Proofs/{stem}-profile-01.png'),
                ('side', 'final', f'Profiles/{stem}.png'),
                ('angle', 'first', f'Checks/Proofs/{stem}-angle-01.png'),
                ('angle', 'final', f'Studio/{stem}-angle.png'),
                ('survey', 'first', f'Structure/{stem}-survey.png'),
                ('survey', 'final', f'Studio/{stem}-survey.png')):
            still = row[view][stage]
            require(still and still['url'] == path and
                    list(png_size(files, 'Track/'+path)) == still['size'], 'Stale review image '+path)


def check_gallery(files, cars, movies, references):
    """Check actual relative links, catching partial books made before the final studio pass."""
    html = files.read('Track/Track.html')
    data = json.loads(embedded(html, b'data'))
    for key, path in {'alignment': 'Alignment.html', 'gallery': '../Index.html',
                      'viewer': '../Paddock-Track.html', 'launcher': '../Paddock-Track.cmd'}.items():
        require(data[key] == path, 'Non-portable Track link '+key)
    require(set(data['views']) == set(VIEWS) and len(data['cars']) == 11, 'Incomplete gallery')
    profiles = check_profiles(files, cars)
    if profiles:
        require(data.get('review') == 'Review.html', 'Missing review link')
        check_review(files, cars)
        require(data.get('structure')=='Structure.html' and data.get('sections')=='Sections.html','Structure links')
        check_structures(files,cars)
        require(data.get('longitudinal')=='Longitudinal.html','Missing longitudinal link')
        check_longitudinal(files,cars)
        require(data.get('bahrain')=='R26-Bahrain.html' and
                json.loads(embedded(files.read('Track/Review.html'),b'data')).get('bahrain')==data['bahrain'],
                'R26 option links')
        check_bahrain(files)
        check_drive_variant(files)
        require(data.get('vents')=='AMR26-Vents.html' and
                json.loads(embedded(files.read('Track/Review.html'),b'data')).get('vents')==data['vents'],
                'AMR26 option links')
        check_vents(files)
        check_drive_variant(files,4)
    require(data['profiles'] == ('Checks/Profiles.json' if profiles else None), 'Stale gallery profile index')
    by_id = {entry['id']: entry for entry in data['cars']}
    proofs = {path.casefold(): path.removeprefix('Track/') for path in files.names
              if path.startswith('Track/Checks/Proofs/')}
    for stem, car in cars.items():
        item = by_id[car['id']]
        ref = item['sameNumber']
        require(item['number'] == car['number'] and ref['detail'].strip() and
                ref == dict(references[car['id']], detail=ref['detail']), 'Stale gallery photo credit '+stem)
        require(item['profile'] == profiles.get(car['id']), 'Stale gallery profile links '+stem)
        trial = proofs.get(f'Track/Checks/Proofs/{stem}-side-02.png'.casefold())
        require(item['sideProof'] == trial, 'Incorrect studio side proof '+stem)
        if trial:
            require(png_size(files, 'Track/'+trial) == [1056, 660], 'Incorrect studio side proof size '+stem)
        require(item['code'] == car['code'] and item['glb'] == f'GLB/{stem}.glb' and
                item['step'] == f'STEP/{stem}.step', 'Incorrect gallery model '+stem)
        require(item['video'] == (f'Sweeps/{stem}.mp4' if movies else None) and
                item['sweep'] == (f'Sweeps/{stem}.blend' if movies else None), 'Stale gallery light pass '+stem)
        require([row['name'] for row in item['paints'][1:]] == [mix['name'] for mix in car['mixes']],
                'Stale gallery mixes '+stem)
        require(set(item['scenes']) == set(VIEWS), 'Incomplete gallery views '+stem)
        for view, shot in item['scenes'].items():
            key = f'{stem}-{view}'
            mix = int(view[-1]) if view.startswith('mix') else 0
            require(shot['png'] == f'Studio/{key}.png' and shot['blend'] == f'Studio/{key}.blend' and
                    shot['mix'] == mix, 'Incorrect gallery links '+key)
            if view == 'angle' or stem == 'W17' and view in ('front', 'cockpit'):
                require(shot['proof'] == f'Checks/Proofs/{key}-01.png', 'Missing gallery proof '+key)
                extras = []
                for run in ((2, 3) if view == 'angle' else (7, 8, 9, 10)):
                    path = proofs.get(f'Track/Checks/Proofs/{key}-{run:02d}.png'.casefold())
                    if path:
                        extras.append(dict(run=run, png=path))
                require(shot.get('extras', []) == extras, 'Incorrect additional proof links '+key)


def check_examples(files, cars):
    """Only Studio examples deliberately enumerated in the capture report are transferable."""
    actual = {n for n in files.names if n.startswith('Renders/')}
    expected = set()
    if 'Checks/Cameras.json' in files.names:
        for capture in files.data('Checks/Cameras.json')['captures']:
            stem = capture['stem']
            folder = capture['folder']
            require(stem in cars and '/' not in folder and '\\' not in folder, 'Invalid Studio example')
            base = 'Renders/'+folder+'/'
            expected.add(base+'camera.json')
            expected.update(base+stem+suffix for suffix in ('.glb', '-custom.png', '-custom.blend'))
    require(actual == expected, 'Unlisted or missing Studio example')
    # The legacy stills folder also has manually generated files in development.
    stage = BASE+'AtelierStills/'
    approved = {'front-stage.jpg', 'hero-stage.jpg', 'W17-motion.mp4'}
    approved.update('Finish-'+label+'.jpg' for label in ('enamel', 'satin', 'metal', 'pearl', 'flip', 'chrome'))
    for stem in cars:
        approved.add(stem+'-light.mp4')
        approved.update(stem+'-'+key+'.jpg' for key in VIEWS if key not in ('side', 'angle'))
    for name in files.names:
        if name.startswith(stage):
            require(name.removeprefix(stage) in approved, 'Unlisted Studio still '+name)


def check_viewer(files, cars):
    name = 'Paddock-Track.html'
    html = files.read(name)
    require(b'#define IS_TRACK true' in html and b'#define FILM_ROWS 516.0' in html, name)
    check_text(name, html)
    prints = json.loads(embedded(html, b'printData'))
    require(set(prints) == {car['id'] for car in cars.values()}, 'Gallery roster mismatch')
    for stem, car in cars.items():
        plate = embedded(html, ('plate-'+str(car['row'])).encode())
        files.match(ASSETS+stem+'.png', sha256(b64decode(plate, validate=True)).hexdigest())
        frames = prints[car['id']]
        require(isinstance(frames, list) and len(frames) == len(plan.MOBILE_VIEWS), 'Incomplete viewer gallery '+stem)
        for view, data in zip(plan.MOBILE_VIEWS, frames, strict=True):
            files.match(STILLS+stem+'-'+view+'.jpg', sha256(b64decode(data, validate=True)).hexdigest())
    del prints
    first = html.index(b'const grid=')+len(b'const grid=')
    require(json.loads(html[first:html.index(b",studioMap='", first)]) == list(cars.values()),
            'Stale viewer model and paint catalogue')

    # Hash the original GPU buffers. Python versions may change the gzip header.
    # Keep only one compressed payload in RAM while streaming the uncompressed bytes.
    def compare(marker, ext, start=0, stem='Atelier'):
        a = html.index(marker, start)+len(marker)
        b = html.index(b"'", a)
        block = b64decode(html[a:b], validate=True)
        if ext in ('look', 'coat'):
            digest = sha256(block).hexdigest()
        else:
            with gzip.GzipFile(fileobj=BytesIO(block)) as stream:
                digest = road_assets.digest(stream)
        files.match((BASE if ext in ('ibl', 'look') else ASSETS)+stem+'.'+ext, digest)
        return b+1

    compare(b",studioMap='", 'ibl', first)
    compare(b",mesh='", 'mesh', first)
    compare(b"const cube='", 'look')
    compare(b"const optical='", 'coat')
    pos = compare(b"[mesh,'", 'light')
    for ext in ('field', 'wet', 'shade'):
        pos = compare(b",'", ext, pos)
    compare(b"pathProgram?'", 'rays', pos)
    compare(b"const fitBytes='", 'fit')
    compare(b"const ventBytes='", 'fit', stem='AMR26')


def duration(files, name):
    """Read the ISO BMFF movie time scale, including 64-bit mvhd durations."""
    def atoms(start, stop):
        while start < stop:
            stream.seek(start)
            length, kind = struct.unpack('>I4s', stream.read(8))
            offset = 8
            if length == 1:
                length, = struct.unpack('>Q', stream.read(8))
                offset = 16
            elif length == 0:
                length = stop-start
            require(offset <= length <= stop-start, 'Invalid MP4 box '+name)
            yield kind, (start+offset, start+length)
            start += length

    with files.open(name) as stream:
        movie = dict(atoms(0, files.size(name)))
        require({b'ftyp', b'mdat', b'moov'} <= movie.keys(), 'Incomplete MP4 '+name)
        header = dict(atoms(*movie[b'moov']))[b'mvhd']
        stream.seek(header[0])
        raw = stream.read(min(32, header[1]-header[0]))
        require(raw[0] in (0, 1), 'Unsupported mvhd '+name)
        rate, ticks = struct.unpack_from('>IQ', raw, 20) if raw[0] else struct.unpack_from('>II', raw, 12)
        require(rate and ticks, 'Missing MP4 duration '+name)
        return ticks/rate


def mobile_print_size(files,name):
    """Read the actual JPEG frame header without relying on Pillow or the manifest."""
    data=files.read(name,65536)
    require(data.startswith(b'\xff\xd8'), 'Expected JPEG '+name)
    pos=2
    while pos+4<len(data) and data[pos]==255:
        while pos<len(data) and data[pos]==255:pos+=1
        require(pos+3<=len(data),'Truncated JPEG '+name)
        marker=data[pos]
        pos+=1
        if marker in (0xd9,0xda):break
        length=int.from_bytes(data[pos:pos+2],'big')
        require(length>=2,'JPEG segment size '+name)
        if marker in (0xc0,0xc1,0xc2):
            require(pos+8<=len(data) and length>=8 and data[pos+2]==8 and data[pos+7]==3,
                    'Unexpected mobile colour data '+name)
            h,w=struct.unpack_from('>HH',data,pos+3)
            return [w,h]
        pos+=length
    raise ValueError('No JPEG frame '+name)


def png_size(files, name):
    head = files.read(name, 24)
    require(head.startswith(b'\x89PNG\r\n\x1a\n') and head[12:16] == b'IHDR', name)
    return list(struct.unpack_from('>II', head, 16))


def check_render(files, key, model, record):
    files.match(model, record['glb'])
    files.match(key+'.png', record['png'])
    files.match(key+'.blend', record['blend'])
    library = record.get('library')
    code = record['code'].replace(' ', '-')
    if record['scene'] == 'hero':
        require(library == {}, 'Hero must be standalone '+key)
    else:
        master = code+'-hero.blend'
        base = '//../Studio/' if record['scene']=='profile' else '//'
        require(library and library['master']==master and library['relative']==base+master and
                0 < library['meshes'] <= library['objects'] and
                0 < library['totalPolygons']*.5 <= library['polygons'] <= library['totalPolygons'],
                'Invalid vehicle library '+key)
        files.match('Track/Studio/'+master,library['sha256'])
    size = png_size(files, key+'.png')
    require(size == record['resolution'] and min(size) > 0, 'Incorrect frame '+key)
    require(files.read(key+'.blend', 7).startswith((b'BLENDER', b'\x28\xb5\x2f\xfd', b'\x1f\x8b')), key)
    return size


def check_profiles(files, cars):
    """The optional Bahrain comparison uses the source plate's exact crop, not the Studio side view."""
    if plan.PROFILE_REPORT not in files.names:
        return {}
    records = files.data(plan.PROFILE_REPORT)['profiles']
    studies = files.data(TOOLS+'bahrain.json')['studies']
    plates = {row['id']: row for row in studies}
    require(len(plates) == len(studies) == len(records) == 11 and
            set(plates) == {car['id'] for car in cars.values()}, 'Incomplete Bahrain profiles')
    fields = ('code', 'team', 'scene', 'glb', 'png', 'blend', 'resolution')
    profiles = {}
    for (stem, car), entry in zip(cars.items(), records, strict=True):
        prefix = 'Profiles/'+stem
        key = 'Track/'+prefix
        record = files.data(key+'.json')
        require(record['code'].replace(' ', '-') == stem and record['team'] == car['id'] and
                record['scene'] == 'profile' and all(entry[k] == record[k] for k in fields),
                'Incorrect or out-of-order profile record '+stem)
        width, height = check_render(files, key, 'Track/GLB/'+stem+'.glb', record)
        plate = plates[car['id']]
        expected = [3*n for n in plate['frame']]
        require([width, height] == expected and plate['plate'] in (1, 2) and
                expected == [3600, 900 if plate['plate'] == 1 else 750], 'Wrong Bahrain crop '+stem)
        profiles[car['id']] = dict(png=prefix+'.png', blend=prefix+'.blend', json=prefix+'.json',
                                   width=width, height=height)
    return profiles


def check_circuit_finish(model, team, glb):
    # The percentages here flag empty or swapped atlas layers. They do not
    # estimate the surface area of the car, the weight of paint, or optics.
    report=glb['circuit']
    n=report['uvTexels']
    require(len(n)==20 and all(type(k) is int and k>=0 for k in n)
            and glb['edge']**2*.5<sum(n)<=glb['edge']**2,model)
    for index in {
        'mercedes':(6,10,16,19), 'ferrari':(11,18), 'mclaren':(1,17),
        'redbull':(0,6,8,17,18), 'aston_martin':(12,18), 'alpine':(0,14),
        'williams':(7,13,14), 'rb':(3,6,18), 'haas':(0,3,6),
        'audi':(6,9,10,11,18), 'cadillac':(3,6,19),
    }[team]:
        require(n[index]>500,model+' missing finish '+str(index))
    windows=report['windows']
    expected={
        'redbull':{'sun':{0},'chin':{17},'shoulder':{6}},
        'audi':{'accent':{11},'silver':{10},'lettering':{9,10}},
        'rb':{'stamp':None}
    }.get(team,{})
    require(set(windows)==set(expected),model+' wrong finish windows')
    for label,allowed in expected.items():
        data=windows[label]
        cells=data['coatings']
        tag=model+' / '+label
        require(len(cells)==20 and sum(cells)==data['samples'] and min(cells)>=0
                and data['samples']>100 and 0<=data['white']<=data['samples'],tag)
        if allowed is not None:
            require({j for j,count in enumerate(cells) if count}==allowed,tag)
    if team=='redbull':
        require(n[13]==0 and n[6]>sum(n)*.25 and n[8]+n[17]>sum(n)*.15,model)
        require(windows['shoulder']['maxRGB'][0]<42 and windows['shoulder']['white']==0
                and windows['sun']['minRGB'][1]>=194 and windows['chin']['maxRGB'][2]<23,model)
    if team=='audi':
        letters=windows['lettering']
        require(min(letters['coatings'][9:11])>.15*letters['samples']
                and windows['silver']['minRGB'][0]>150 and windows['accent']['minRGB'][0]>126,model)
    if team=='rb':
        badge=windows['stamp']
        require(badge['white']>10 and badge['coatings'][17]>50,model+' nose stamp')


def check_studio(files, cars, receipts, movies):
    for stem, car in cars.items():
        model = 'Track/GLB/'+stem+'.glb'
        step = 'Track/STEP/'+stem+'.step'
        entry = receipts['exports'][car['code']]
        files.match(model, entry['glb']['sha256'])
        files.match(step, entry['step']['sha256'])
        files.match(ASSETS+car['plate'], receipts['printing']['plates'][car['id']]['sha256'])
        require(entry['glb']['variants'] == 5 and entry['glb']['edge'] in (6144, 8192), model)
        check_circuit_finish(model,car['id'],entry['glb'])
        with files.open(model) as stream:
            head = stream.read(20)
            require(head[:4] == b'glTF' and head[16:] == b'JSON', model)
            count = struct.unpack_from('<I', head, 12)[0]
            require(0 < count < 4*1024*1024, model)
            raw = stream.read(count)
            check_text(model, raw)
            doc = json.loads(raw)
        require(doc['asset']['extras'] == dict(atelierSeries='track', code=car['code']), model)
        variants = doc['extensions']['KHR_materials_variants']['variants']
        require([r['name'] for r in variants] == [car['special'], 'Season', *(m['name'] for m in car['mixes'])], model)
        header = files.read(step, 4096)
        require(header.startswith(b'ISO-10303-21;'), step)
        check_text(step, header)
        for view in VIEWS:
            key = 'Track/Studio/'+stem+'-'+view
            record = files.data(key+'.json')
            require(record['code'].replace(' ', '-') == stem and record['team'] == car['id'] and
                    record['scene'] == view and record['samples'] > 0, 'Incorrect render metadata '+key)
            if stem=='W17' and view in ('front','cockpit'):
                files.match(TOOLS+'track_bench.py',record['bench'])
                instruments=record['softboxes']
                if view=='front':
                    returns={
                        'Rocker lip':(-1.386,-0.71,1.457,10.212,0.63,0.31,0.42),
                    }
                    for name,(x,y,z,power,u,v,spread) in returns.items():
                        for suffix,sign in (('',1),('.001',-1)):
                            lamp=instruments.get(name+suffix,[])
                            want=[x,y*sign,z,1.,.969,.923,power,u,v,spread]
                            require(len(lamp)==13 and all(abs(d-e)<2.e-6 for d,e in
                                    zip(lamp[:3]+lamp[6:],want)), 'Nose reflection drift in '+key)
                expected={'Bonnet return','Flap return','Track bounce',
                          'Rocker lip','Rocker lip.001','Shoulder blade'} if view=='front' else {
                    'Pearl shoulder','Front fold','Cowling ribbon','Airbox edge','Camera silk',
                    'Mirror rim','Mirror cap','Mirror cap.001','Rear fold','Tub return',
                    'Flank silk','Flank silk.001','Star return','Hip return','Mast edge',
                    'Floor rake','Brow return','Cap flag','Cap flag.001'}
                require(set(instruments)==expected and len(instruments)<record['lamps'] and
                        all(len(r)==13 and all(-10.<z<10. for z in r[:6]) and
                            all(0.<z<=1. for z in r[6:9]) and 0.<r[9]<25. and
                            all(.005<z<3. for z in r[10:]) for r in instruments.values()),
                        'Invalid W17 softbox in '+key)
                # Keep the commissioned under-wing and floor returns traceable
                # to the accepted whole-lamp settings of each fixed camera.
                power=({'Shoulder blade':21.43,'Flap return':24.57576,'Track bounce':16.70189}
                       if view=='front' else {'Floor rake':.086,'Brow return':3.16,
                                              'Cap flag':.43,'Cap flag.001':.43})
                require(all(abs(instruments[name][9]-watts)<.00001 for name,watts in power.items()),
                        'W17 lamp strength changed in '+key)
            if stem=='W17' and view=='cockpit':
                files.match(TOOLS+'track_seat.py',record['seat'])
                require(record['seatFaces']==4724,'Mismatched W17 cockpit insert')
            width, height = check_render(files, key, model, record)
            require(abs(width/height-(16/9 if view == 'angle' else 1.6)) < .005, 'Incorrect frame '+key)
    if movies:
        check_sweeps(files, cars)


def check_sweeps(files, cars):
    report = files.data('Track/Checks/Sweeps.json')
    count, fps = report['frameCount'], report['fps']
    rows = report['movies']
    require(count > 1 and fps > 0 and report['totalFrames'] == count*11 and
            abs(report['endMetres']-report['startMetres']-(count-1)*report['stepMetres']) < 1e-5,
            'Incorrect Track light pass timing or travel')
    require(len(rows) == 11 and len({tuple(row['size']) for row in rows}) == 1 and
            all(len({row[key] for row in rows}) == 11 for key in ('source', 'video', 'project')),
            'Duplicate or incomplete Track light passes')
    for stem, row in zip(cars, rows, strict=True):
        require(row['name'] == row['vehicle'] == stem and 0 <= row['maxPositionErrorMetres'] < 1e-5 and
                row['samples'] > 0 and row['triangles'] > 200000, 'Invalid light pass '+stem)
        if 'minRGBPSNR' in row:
            require(row['minRGBPSNR'] >= 32, 'Unexpected encoding error '+stem)
        key = 'Track/Sweeps/'+stem
        files.match('Track/Studio/'+stem+'-hero.blend', row['source'])
        files.match(key+'.mp4', row['video'])
        files.match(key+'.blend', row['project'])
        require(files.read(key+'.blend', 7).startswith((b'BLENDER', b'\x28\xb5\x2f\xfd', b'\x1f\x8b')), key)
        desktop = duration(files, key+'.mp4')
        mobile = duration(files, STILLS+stem+'-light.mp4')
        require(abs(desktop-count/fps) <= 1/fps, 'Incorrect desktop duration '+stem)
        # Video size, bitrate and encoding may differ on mobile.
        require(abs(desktop-mobile) <= 1/24, 'Light pass durations differ '+stem)


def check_drive_variant(files,slot=9):
    """Rebuild the six one-car buffers from the files a recipient has."""
    from track_fit import FORMATS,records,extract
    code,title,recipe,archive={
        4:('AMR26','AMR26-Vents','track_amr_kit.py','AMR26.fit'),
        9:('R26','R26-Bahrain','track_r26_kit.py','Atelier.fit')
    }[slot]
    report=files.data('Track/Checks/'+code+'-Drive.json')
    require((report['schema'],report['slot'],report['model'])==(1,slot,code),'Drive configuration')
    files.match('Track/Checks/'+title+'.json',report['kit'])
    for name,digest in report['sources'].items():
        files.match(TOOLS+name,digest)
    require({recipe,'track_r26_mobile.py','track_fit.py','ray_tree.py','irradiance.py',
             'floor_light.py','distance_field.py','sculpt.py','wet_floor.py','compact_faces.py'}==set(report['sources']),
            'Missing drive source')
    fit=files.read(ASSETS+archive)
    require(len(fit)==report['size'] and sha256(fit).hexdigest()==report['sha256'],'Incorrect fit')
    index=records(fit,slot)
    require(report['pieces']==66 and report['affectedVertices']>=report['changedVertices']>15000
            and report['coordinateErrorMM']<=.062501 and report['normalError']<.0000154,
            code+' kit quantisation')
    hashes={}
    def expand(ext):
        parent=files.read(ASSETS+'Atelier.'+ext)
        row=report['archives'][ext]
        _,n,old,new,a,b=index[ext]
        require((old,new,n,a.hex(),b.hex())==(row['old'],row['new'],row['instructions'],row['source'],row['target']),
                'Incorrect drive recipe '+ext)
        hashes[ext]=b.hex()
        return parent,extract(fit,ext,parent,slot)

    def layout(raw,count):
        tag,version,blocks,stride=struct.unpack_from('<4I',raw)
        require((tag,version,blocks,stride)==(0x50444631,2,count,16),code+' mesh header')
        previous=16*(1+count)
        parts=[]
        for i in range(count):
            off,n,faces,width=struct.unpack_from('<4I',raw,16*(i+1))
            require(off==previous and n>0 and faces>0 and faces%3==0 and width in (2,4),'Variant draw')
            previous=(off+n*16+faces*width+15)//16*16
            parts.append((off,n,faces,width))
        require(previous==len(raw),'Drive buffer length')
        return parts

    old,mesh=expand('mesh')
    base=layout(old,12)
    common,car=layout(mesh,2)
    require(base[0][1:]==common[1:] and base[slot+1][1]==car[1] and
            old[base[0][0]:base[1][0]]==mesh[common[0]:car[0]],'Changed common or driver geometry')
    require(report['triangles']*3==car[2] and report['originalTriangles']*3==base[slot+1][2],'Drive triangles')
    i0,n,_,_=base[slot+1]
    i1=car[0]
    before=memoryview(old)
    after=memoryview(mesh)
    moved=occluded=0
    for i in range(n):
        a=i0+i*16
        b=i1+i*16
        require(before[a+12:a+14]==after[b+12:b+14],code+' paint changed on switch')
        if before[a:a+12]!=after[b:b+12]:
            group=struct.unpack_from('<H',mesh,b+12)[0]//32
            require(group in (3,4),'Off-kit vertex moved')
            moved+=1
        occluded+=before[a+14:a+16]!=after[b+14:b+16]
    require((moved,occluded)==(report['changedVertices'],report['changedAO']),'Drive vertex counts')
    for p in (common,car):
        off,n,f,k=p
        start=off+16*n
        ids=struct.iter_unpack('<H' if k==2 else '<I',after[start:start+f*k])
        require(max(ids)[0]<n,code+' draw index')
    del old,before,after
    total=common[1]+car[1]
    sig=bytes.fromhex(hashes['mesh'])
    _,light=expand('light')
    require(len(light)==48+total*4 and light[16:48]==sig and
            struct.unpack_from('<4I',light)==(0x314C5441,1,len(mesh),1),'Drive light')
    for key in ('wet','field','shade'):
        src,block=expand(key)
        size=len(block)-52
        require(len(src)==11*size+52 and src[:4]==block[:4] and src[8:20]==block[8:20]
                and struct.unpack_from('<I',block,4)[0]==1 and block[20:52]==sig,'Drive field '+key)
        change=sum(a!=b for a,b in zip(src[52+slot*size:52+(slot+1)*size],block[52:]))
        require(change==report[key+'ChangedBytes'] and 0<change<size,'Stale drive field '+key)
    src,rays=expand('rays')
    require(rays[16:48]==sig and struct.unpack_from('<4I',rays)==(0x31525642,1,3,2048),'Drive BVH')
    cursor=96
    texels=faces=0
    for k in range(3):
        pos,size,t,n=struct.unpack_from('<4I',rays,48+16*k)
        require(pos==cursor and 0<3*n<t<=7*n and size==(t-3*n)*8+4*n,'Drive tree span')
        if k<2:
            start,length,_,_=struct.unpack_from('<4I',src,48+16*k)
            require(src[start:start+length]==rays[pos:pos+size],'Shared tree drift')
        require((t,n)==(report['trees'][k]['texels'],report['trees'][k]['triangles']),'Drive tree metadata')
        cursor+=size
        texels+=t
        faces+=n
    rows=sum((x+2047)//2048 for x in [texels,faces,2*total])
    require(cursor==len(rays) and rows==report['rows']<=2048,'Drive tree capacity')
    proof=files.data('Track/Checks/'+code+'-Returns.json')
    for key,name in [('geometry','mesh'),('trees','rays'),('light','light')]:
        require(proof[key]==hashes[name],code+' probes on wrong assembly')
    for key,src in (('assembly','ray.js'),('shader','ray.glsl'),('shading','secondary.glsl')):
        files.match(TOOLS+src,proof[key])
    hit,=proof['results']
    require(hit['code']==code and proof['reference']=='Embree' and proof['cameraViews']==[0,4,5,11,12]
            and hit['count']==proof['occupied']>10000 and hit['hit']==proof['secondaryHits']>4000
            and all(hit[k]==0 for k in ('extra','missing','wrong','tag','overflow')) and hit['maxErrorMM']<1,
            'Invalid fitted reflections')


def check_bahrain(files):
    """Cross-check option identities, remounting, photo statistics and paired plates."""
    from track_r26_review import frame_sources,statistics,VIEWS as PAIRS
    kit='Track/Checks/R26-Bahrain.json'
    rear='Track/Checks/R26-Rear.json'
    check=files.data('Track/Checks/R26-Interface.json')
    k=files.data(kit)
    r=files.data(rear)
    files.match('Track/GLB/R26.glb',k['modelGLB'])
    files.match('Track/STEP/R26.step',k['master'])
    files.match('Track/STEP/R26-Bahrain.step',k['step'])
    files.match(TOOLS+'track_r26_witness.py',r['check'])
    files.match(TOOLS+'track_r26_interface.py',check['source'])
    files.match('Track/Studio/R26-angle.blend',check['blend'])
    edge=check['kerb']
    files.match(TOOLS+'track_road.py',edge['road'])
    files.match(TOOLS+'oblique.json',edge['pose'])
    require(edge['width']==3200 and len(edge['marks'])==len(edge['projected'])==11
            and edge['display']==files.data('Track/Studio/R26-angle.json')['viewTransform'],
            'R26 kerb in wrong frame')
    for i,(a,b) in enumerate(zip(edge['marks'],edge['projected'])):
        require(len(a)==len(b)==2 and max(abs(x-y) for x,y in zip(a,b))<(6 if i<8 else 29),
                'R26 kerb fitting '+str(i))
    files.match(kit,r['kit'])
    require(k['unit']=='mm' and k['model']=='R26' and len(k['parts'])==66,'R26 option parts')
    for side,group in (('L',3),('R',4)):
        bucket=[p for p in k['parts'].values() if p['group']==group]
        require(len(bucket)==33 and min(p['volume'] for p in bucket)>0,'R26 solid count '+side)
        mount=k['mounts'][side]
        a,b=mount['before'],mount['after']
        require(len(a)==len(b)==32 and all((x>1e-5)==(y>1e-5) for x,y in zip(a,b)) and
                b[15]==0 and min(b[16:19])>=min(a[16:19]) and max(b[16:19])<.65,'R26 upper latch '+side)
    for side in ('-1','1'):
        q=check['fixings'][side]
        require(q['original']==q['revised']>0 and q['lost']==q['gained']==[] and
                all(a and b for _,_,a,b in check['neighbours'][side]),'R26 neighbours '+side)
    for name in ('angle','survey'):
        row=files.data('Track/Studio/R26-'+name+'.json')
        require(row['sidebox']==k['configuration']==check['configuration'] and
                row['fitted']==check['switch'] and row['fitted']['pieces']==66,'R26 mounting '+name)
    for key,p in k['outline'].items():
        camera='oblique.json' if key.startswith('angle') else 'support_views.json'
        files.match(TOOLS+camera,p['camera'])
        require(len(p['before'])==len(p['after'])==len(p['marks']) and
                len(p['marks'])==(10 if key.startswith('angle') else 9),'R26 contour '+key)
        for index,stage in enumerate(('before','after')):
            errors=[abs(x-point[0])*768/p['size'][0] for (x,y),point in zip(p['marks'],p[stage])]
            require(abs(sum(errors)/len(errors)-p['mae768'][index])<.00001 and
                    abs(max(errors)-p['max768'][index])<.00001,'R26 outer fit '+key)
        require(p['mae768'][1]<p['mae768'][0],'R26 fitting regression '+key)
    require(len(r['poses'])==7 and len(r['rows'])==len(r['pixels'])==13,'R26 independent readback')
    for pose in r['poses']:
        for index,stage in enumerate(('before','after')):
            error=[abs(x-y)*768/3200 for x,y in zip(pose[stage],r['pixels'])]
            require(len(error)==13 and abs(sum(error[4:])/9-pose['sideMAE'][index])<.0001 and
                    abs(sum(error)/13-pose['mae768'][index])<.0001,'R26 rear pose')
        require(pose['sideMAE'][1]<pose['sideMAE'][0],'R26 independent fit')
    text=files.read('Track/R26-Bahrain.html')
    raw=embedded(text,b'data')
    template=files.read(TOOLS+'track_r26_review.html').replace(b'\r\n',b'\n')
    require(text==template.replace(b'@@DATA@@',raw),'R26 comparison template')
    page=json.loads(raw)
    proof=page['proof']
    files.match(kit,proof['kit'])
    files.match(rear,proof['station'])
    require(k['step']==proof['step'] and k['modelGLB']==proof['glb'] and proof['fit']==check['switch'],
            'R26 evidence and CAD disagree')
    for entry in (k['source'],proof['sources']):
        for name,value in entry.items():files.match(TOOLS+name,value)
    files.match(TOOLS+'track_r26_kit.py',k['configuration']['source'])
    require(page['frames']==frame_sources(files.data('Source/assets_ref/index.json'),r),'R26 photo records')
    require(all(page[key]==v for key,v in statistics(k,r).items()) and len(page['cuts'])==14,'R26 cross sections')
    check_cooling_plates('R26',page,proof,PAIRS)


def check_vents(files):
    from track_amr_review import frame_sources,statistics,VIEWS as PAIRS
    kit='Track/Checks/AMR26-Vents.json'
    k=files.data(kit)
    check=files.data('Track/Checks/AMR26-Interface.json')
    files.match('Track/GLB/AMR26.glb',k['modelGLB'])
    files.match('Track/STEP/AMR26.step',k['master'])
    files.match('Track/STEP/AMR26-Vents.step',k['step'])
    files.match(TOOLS+'track_amr_interface.py',check['source'])
    files.match('Track/Studio/AMR26-survey.blend',check['blend'])
    files.match(TOOLS+'track_amr_kit.py',k['configuration']['source'])
    require(k['unit']=='mm' and k['model']=='AMR26' and len(k['parts'])==66,'AMR26 kit inventory')
    row=files.data('Track/Studio/AMR26-survey.json')
    check_render(files,'Track/Studio/AMR26-survey','Track/GLB/AMR26.glb',row)
    require(row['vents']==k['configuration']==check['configuration']
            and row['installedVents']==check['switch'] and check['switch']['meshes']==10
            and check['switch']['pieces']==66 and check['switch']['vertices']>20000,'AMR26 blend switch')
    for sign,key,group in (('-1','left',3),('1','right',4)):
        bucket=[p for p in k['parts'].values() if p['group']==group]
        require(len(bucket)==33 and min(p['volume'] for p in bucket)>0,'AMR26 solids '+key)
        fix=k['mounts'][key]
        require(max(fix['shell']+fix['tray'])<1e-4 and len(fix['bladeGaps'])==7
                and min(fix['bladeGaps'])>=8 and fix['returnGap']>1 and
                all((a>1e-5)==(b>1e-5) for a,b in zip(fix['originalPosts'],fix['returnPosts'],strict=True)),
                'AMR26 seat drift')
        touch=check['contacts'][sign]
        prior,current=({tuple(p) for p in touch[name]} for name in ('prior','active'))
        require(len(touch['parts'])==33 and len(touch['neighbours'])==44 and len(current)==44
                and current==prior-{(0,22)} and (18,22) in current and (22,23) in current,
                'AMR26 contacts '+key)
    high,side=k['survey'],k['opposite']
    require(len(high['marks'])==8 and len(high['limit'])==9 and len(side['anchors'])==10
            and high['width']==1200 and high['frame']==[2700,1800] and side['frame']==[3200,1800]
            and high['after']['mae']<high['before']['mae']<2 and high['after']['crest']==0
            and side['after']['maePx']<side['before']['maePx'] and side['after']['lowerBoundPx']==0,
            'AMR26 camera checks')
    photos=files.data('Source/assets_ref/index.json')['teams']['aston_martin']['photographs']
    require(any((p['url'],p['sha256'])==(high['url'],high['sha256'])for p in photos),
            'AMR26 high camera not registered')
    # The opposite side is an auxiliary view outside the two camera catalogue.
    witness=files.read(TOOLS+'amr_witness.py')
    require(("PHOTO_ID = "+repr(side['sha256'])).encode() in witness
            and ("PHOTO = "+repr(side['photo'])).encode() in witness
            and ("OTHER="+repr(side['url'])).encode() in files.read(TOOLS+'track_amr_check.py'),
            'AMR26 opposite camera not registered')
    text=files.read('Track/AMR26-Vents.html')
    raw=embedded(text,b'data')
    template=files.read(TOOLS+'track_amr_review.html').replace(b'\r\n',b'\n')
    require(text==template.replace(b'@@DATA@@',raw),'AMR26 comparison template')
    page=json.loads(raw)
    proof=page['proof']
    files.match(kit,proof['kit'])
    require(k['step']==proof['step'] and k['modelGLB']==proof['glb'] and proof['fit']==check['switch'],
            'AMR26 evidence and CAD disagree')
    for bundle in (k['source'],proof['sources']):
        for name,value in bundle.items():files.match(TOOLS+name,value)
    require(page['frames']==frame_sources(k),'AMR26 camera records')
    for key,meta in page['frames'].items():
        camera=proof['views'][key]['calibration']
        require(camera['lens']==k[key]['lens'] and camera['crop']==meta['box']
                and camera['frame']==meta['width'],'AMR26 camera drift')
    require(all(page[key]==v for key,v in statistics(k).items()) and len(page['cuts'])==14,'AMR26 sections')
    check_cooling_plates('AMR26',page,proof,PAIRS)


def check_cooling_plates(code,page,proof,PAIRS):
    require(set(page['images'])==set(proof['views'])==set(PAIRS),code+' pairs')
    require(page['width']==proof['width']>=1280 and page['height']==proof['height']==round(page['width']*.625),
            code+' plate dimensions')
    seen=set()
    for mode in PAIRS:
        pair=proof['views'][mode]
        require(pair['meanChange']>.08 and pair['shift']<.1 and pair['samples']>=20 and
                pair['images']['before']!=pair['images']['after'],code+' exposure '+mode)
        for state in ('before','after'):
            url=page['images'][mode][state]
            prefix='data:image/webp;base64,'
            require(url.startswith(prefix),code+' comparison plate')
            image=b64decode(url[len(prefix):],validate=True)
            require(image.startswith(b'RIFF') and image[8:16]==b'WEBPVP8 ' and
                    len(image)==int.from_bytes(image[4:8],'little')+8 and
                    struct.unpack_from('<HH',image,26)==(page['width'],page['height']),code+' embedded image')
            seen.add(sha256(image).digest())
    require(len(seen)==12,'Repeated plates '+code)


def check_longitudinal(files,cars):
    """Recompute all projected distances in the portable XYZ payload."""
    from longitudinal_review import verify_rows
    page=files.read('Track/Longitudinal.html')
    data=embedded(page,b'data')
    src=files.read(TOOLS+'longitudinal_review.html').replace(b'\r\n',b'\n')
    require(src.count(b'@@DATA@@')==1 and page==src.replace(b'@@DATA@@',data),
            'Unexpected external code or stale longitudinal template')
    blob=json.loads(data)
    require(set(blob['source'])=={'longitudinal.py','track_cuts.py','step.py','track_foreplane.py',
            'track_nose_check.py','track_body.py','track_root.py'},'Longitudinal dependencies')
    for name,sha in blob['source'].items():
        files.match(TOOLS+name,sha)
    volume=files.data('Track/Checks/NoseVolume.json')
    files.match('Track/Checks/NoseVolume.json',blob['volume'])
    counts=verify_rows(blob,volume,cars)
    require(counts==blob['stats'] and counts['planes']==66 and counts['crossings']==176 and
            set(blob['index'])==set(cars),'Incomplete nose cuts')
    for stem,car in cars.items():
        r=blob['cars'][stem]
        require(blob['index'][stem]['id']==r['team']==car['id'] and
                r['prior']==volume['cars'][stem]['underside']['previous'],stem+' prior nose station')
        files.match('Track/STEP/'+stem+'.step',r['step'])
        files.match('Track/DXF/'+stem+'-nose.dxf',r['dxf'])


def check_structures(files,cars):
    """Verify the local station scripts as data, without untrusted JS execution."""
    book=files.data('Track/Checks/Structure.json')
    checks=files.data('Track/Checks/StructureViews.json')
    sections=files.data('Track/Checks/Sections.json')
    page='Track/Structure.html'
    files.match(page,book['viewer'])
    manifest=json.loads(embedded(files.read(page),b'inventory'))
    require(set(manifest['views'])==set(plan.STRUCTURE_VIEWS),'Structure view list')
    panels={r['stem']:r for r in manifest['cars']}
    dxf={r['code']:r for r in sections['models']}
    require(set(book['cars'])==set(cars)==set(panels) and book['pitch']==50 and
            checks['viewer']==book['viewer'] and checks['cars']==len(cars) and
            checks['stations']==sum(r['stations'] for r in panels.values()) and
            checks['photos']==len(cars)*(len(manifest['views'])+3),'Structure browser coverage')
    files.match('Track/Checks/Structure.json',checks['report'])
    for stem,car in cars.items():
        row=book['cars'][stem]
        panel=panels[stem]
        cut=dxf[car['code']]
        require(panel['code']==car['code']==cut['code'] and
                panel['step']==row['step']==cut['sha256'] and cut['dxfError']<1.e-5,stem+' STEP linkage')
        files.match('Track/STEP/'+stem+'.step',row['step'])
        files.match('Track/DXF/'+stem+'-left.dxf',cut['dxfHash'])
        table='Track/Structure/'+stem+'.js'
        files.match(table,row['table'])
        content=files.read(table).strip()
        prefix=b'window.PaddockSections('
        require(content.startswith(prefix) and content.endswith(b');'),table)
        raw=json.loads(content[len(prefix):-2])
        require(raw['stats']==row['stats'] and not raw['stats']['unresolved'] and
                raw['stepSHA256']==row['step'] and panel['parts']==len(raw['parts']) and
                raw['id']==car['id'] and raw['code']==car['code'] and
                raw['unit']=='mm' and raw['axis']=='X' and raw['pitch']==50 and
                len(raw['sections'])==panel['stations']==raw['stats']['stations'],table)
        files.match(TOOLS+'track_cuts.py',raw['toolSHA256'])
        require(set(row['images'])==set(plan.STRUCTURE_VIEWS)|{'paint-angle','paint-side','paint-survey'},stem)
        for view,info in row['images'].items():
            if view=='paint-side':path='Track/Profiles/'+stem+'.png'
            elif view.startswith('paint-'):path='Track/Studio/'+stem+'-'+view[6:]+'.png'
            else:path='Track/Structure/'+stem+'-'+view+'.png'
            files.match(path,info['sha256'])
            require(png_size(files,path)==info['size'],path)
        record=files.data('Track/Studio/'+stem+'-survey.json')
        files.match('Track/GLB/'+stem+'.glb',record['glb'])
        require(record['png']==row['images']['paint-survey']['sha256'] and
                record['resolution']==row['images']['paint-survey']['size'],stem+' survey view')
    files.match(ASSETS+'Atelier.mesh',files.data('Track/Checks/CameraSensitivity.json')['mesh'])


def check_steering(files, cars):
    registry=files.data('Track/Checks/Steering.json')
    rows=registry['vehicles']
    require(registry['checkedStudio'] and [r['stem'] for r in rows]==list(cars),'Steering coverage')
    n=sum(r['samples'] for r in rows)
    require(n==registry['edges'] and registry['afterPx']<registry['beforePx'],'Front edge fit')
    for key in ('beforePx','afterPx'):
        require(abs(sum(r[key]*r['samples'] for r in rows)/n-registry[key])<.0001,key)
    for r in rows:
        name=r['stem']
        entry=files.data('Track/Studio/'+name+'-angle.json')
        require(r['team']==cars[name]['id'] and r['glb']==entry['glb'] and
                0<r['samples']<=8 and min(r['beforePx'],r['afterPx'])>=0 and
                abs(entry['steeringDeg']-r['steeringDeg'])<.0001 and
                abs(entry['frontRestPx']-r['beforePx'])<.001 and
                abs(entry['frontPosedPx']-r['afterPx'])<.001,name+' steering record')


def check_race_gear(files,team,kind,receipt):
    """Validate session-specific wheels and survey equipment without Blender."""
    survey={'mercedes':'black','ferrari':'yellow','mclaren':'yellow','redbull':'yellow',
            'aston_martin':'white','alpine':'black','williams':'red','rb':'yellow',
            'haas':'yellow','audi':'black','cadillac':'black'}
    angle={'alpine':'white','williams':'white','rb':'red','audi':'white','cadillac':'black'}
    rigs={'mercedes':(1027,14,128,128,10),'haas':(856,8,40,40,8),'audi':(1131,13,103,102,8)}
    wheel_marks={'aston_martin':'CELSIUS','williams':'betway scores','cadillac':'Graphite wheel annulus'}
    if kind=='angle':wheel_marks['alpine']='Magenta wheel lip'
    mark=wheel_marks.get(team)
    tag=team+' '+kind+' running gear'
    scheme={'angle':angle,'survey':survey}.get(kind,{})
    session={'redbull':[2,3,4,5],'mclaren':[0,2,3,4,5],'haas':[1,2],'rb':[0,1,2,5,8,9,10,11]}
    from track_test_lacquer import spec as treatment
    code=receipt['code'].replace(' ','-')
    require(receipt.get('laminate')==treatment(code,kind) and
            ('vents' in receipt)==(code=='AMR26' and kind=='survey'),tag+' invalid material or vent study')
    if receipt.get('laminate'):files.match(TOOLS+'track_test_lacquer.py',receipt['laminate']['source'])
    from track_test_surface import spec as course
    if code=='W17' and kind=='survey':
        files.match(TOOLS+'track_studio.py',receipt['noseTransfer'])
    else:
        require('noseTransfer' not in receipt,tag+' unexpected nose film')
    stamp=course(code,kind)
    require(receipt.get('course')==stamp,tag+' stale course plan')
    if stamp:
        for name,dig in stamp['sources'].items():files.match(TOOLS+name,dig)
        if 'tiles' in stamp:
            require(len(stamp['anchors'])>=4 and stamp['junctionMAEm']<.04,tag+' kerb tile phasing')
        if 'travelMM' in stamp:
            p=receipt['surveyPose']
            require(p['speedMPS']==stamp['speedMPS'] and p['seconds']==1./stamp['reciprocal']
                    and round(1000*p['speedMPS']*p['seconds'],5)==stamp['travelMM']
                    and p['steps']==5 and p['tyres']==4 and p['fixed']==28204
                    and max(p['stationaryMM'],p['roadMM'],p['rotationMM'])<.005
                    and p['patchMM']<.001 and p['belowMM']<.001,tag+' invalid tracking exposure')
    film=receipt.get('finish')
    if team=='audi' and kind in ('angle','survey'):
        require(film and film.get('groups')==[3,4] and film.get('keylineMM')==2.7
                and film['display'] is None and film['plate'] is None,tag+' missing sidebox transfer')
        files.match(TOOLS+'track_session_print.py',film['source'])
    elif kind=='survey' and team in session:
        require(film and film.get('groups')==session[team],tag+' incorrect painted groups')
        files.match(TOOLS+'track_session_print.py',film['source'])
        if team=='redbull':
            files.match(TOOLS+'EventCover.png',film['plate'])
            require(tuple(png_size(files,TOOLS+'EventCover.png'))==(1536,1472)
                    and 'EventCover.png' in receipt['images'],tag+' missing cover plate')
        elif team=='haas':
            files.match(TOOLS+'EventWing.png',film['plate'])
            require(tuple(png_size(files,TOOLS+'EventWing.png'))==(1536,1152)
                    and 'EventWing.png' in receipt['images'],tag+' missing wing plate')
        else:require(film['plate'] is None,tag+' unrelated cover artwork')
    else:require(film is None,tag+' unexpected session-specific paint')
    gear=receipt.get('equipment')
    if team not in scheme:
        require(gear is None,tag+' unexpected test setup')
        return
    plan=gear['plan']
    require(plan['ink']==scheme[team] and .01<=plan['density']<=1. and
            0.<plan['dust']<.06 and 0.<plan['reflection']<.64 and
            plan['hub']==mark and gear['rims']==(4 if mark else 0),tag)
    if mark in ('CELSIUS','betway scores'):
        files.match(TOOLS+'EventRims.png',plan['transfer'])
        require(tuple(png_size(files,TOOLS+'EventRims.png'))==(2048,512),tag+' sector sheet')
    else:
        require(plan['transfer'] is None,tag+' unrelated artwork')
    controls={'track_weather.py','track_compounds.py'}
    if kind=='survey':controls.add('track_daylight.py')
    rig=rigs.get(team) if kind=='survey' else None
    require(plan['rack']==bool(rig),tag+' rack')
    probes=gear['probes']
    if rig:
        controls.add('test_frames.py')
        require((probes['x'],probes['rows'],probes['left'],probes['right'],len(probes['mounts']))==rig,
                tag+' mount count')
        for stop in probes['mounts']:
            u,v,w=stop['point']
            require(0.<u<1840. and abs(v)<950. and 0.<w<1000. and
                    19.<stop['span']<970. and stop['panel'],tag+' attachment')
    else:require(probes is None,tag+' unexpected probe')
    if kind=='survey' and team=='cadillac':
        surfaces=gear['tracer']
        require(len(set(surfaces))==4 and sum('Floor' in k for k in surfaces)==2 and
                sum('Sidepod' in k for k in surfaces)==2,tag+' flow visualisation')
    else:require('tracer' not in gear,tag+' spurious flow paint')
    require(set(plan['source'])==controls,tag+' control files')
    for file,sha in plan['source'].items():files.match(TOOLS+file,sha)


def check_survey_marks(files,cars):
    q=files.data('Track/Checks/SurveyMarks.json')
    expect={'A526','W17','VCARB-03','MAC-26','VF-26'}
    require(q['schema']==2 and set(q['before'])==set(q['after'])==expect,'Incomplete line study')
    require(set(q['source'])=={'survey_marks.py','grid.py','track_projection.py','support_views.json',
                              'track_test_surface.py'},'Missing line study sources')
    for name,signature in q['source'].items():files.match(TOOLS+name,signature)
    refs=files.data('Source/assets_ref/index.json')['teams']
    for code in expect:
        a,b=q['before'][code],q['after'][code]
        files.match('Track/Studio/'+code+'-survey.png',b['render'])
        original,=[p for p in refs[cars[code]['id']]['photographs'] if p['usage']=='support']
        require(a['reference']==b['reference']==original['sha256'] and a['render']!=b['render'] and
                a['samples']==b['samples']>150,'Inconsistent line sample '+code)
        if code=='A526':
            require(0<b['greyMAE']<a['greyMAE'] and -1<=a['correlation']<b['correlation']<=1,
                    'Unregistered timing grid')
        else:
            require(0<a['red']==b['red'] and 0<a['white']==b['white'] and a['red']+a['white']==a['samples']
                    and 0<=a['percent']<b['percent']<=100 and
                    all(abs(100*r['matched']/r['samples']-r['percent'])<=.005001 for r in (a,b)),
                    'Unregistered exit marking '+code)
    # Validate the full before/after measurements without depending on local
    # reference photographs. No single combined score hides individual losses.
    scope=q['surfaces']
    places={'W17':dict(silver=12),'MCL40':dict(airbox=8),'MAC-26':dict(tracer=1)}
    for code in ('A526','FW48','VCARB-03','VF-26'):
        places[code]=dict(hub=4,rim=4,rubber=4)
        if code in ('VCARB-03','VF-26'):places[code]['yellow']=2
    require(set(scope['before'])==set(scope['after'])==set(places),'Incomplete wheel/light study')
    for code,fields in places.items():
        a,b=scope['before'][code],scope['after'][code]
        original,=[p for p in refs[cars[code]['id']]['photographs'] if p['usage']=='support']
        require(a['reference']==b['reference']==original['sha256'] and a['render']!=b['render']
                and a['photo']==b['photo'],'Changed local comparison '+code)
        files.match('Track/Studio/'+code+'-survey.png',b['render'])
        if code in expect:
            require(a['render']==q['before'][code]['render'] and b['render']==q['after'][code]['render'],
                    'Different surface and pavement passes '+code)
        for row in (a,b):
            require(set(row['mae'])==set(row['photo'])==set(row['model'])==set(fields),'Surface fields '+code)
            for key,n in fields.items():
                left,right=row['photo'][key],row['model'][key]
                count=key in ('yellow','tracer')
                bound=960*641 if count else 255.
                require(len(left)==len(right)==n and all(0<=x<=bound and (not count or type(x)is int)
                        for x in left+right) and abs(sum(abs(u-v)for u,v in zip(left,right))/n-row['mae'][key])
                        <=.000051,'Surface readout '+code+' '+key)


def check_light_levels(files, cars):
    check_survey_marks(files,cars)
    mesh=files.digest(ASSETS+'Atelier.mesh')
    levels=files.data('Track/Checks/LightLevels.json')
    index='Source/assets_ref/index.json'
    files.match(index,levels['references'])
    refs=files.data(index)['teams']
    require(set(refs)==set(levels['cars'])=={c['id'] for c in cars.values()},'Light measurements')
    for code,car in cars.items():
        row=levels['cars'][car['id']]
        ref=refs[car['id']]
        require(code==row['code']==ref['model'],code)
        front,=[q for q in ref['photographs'] if q['usage']=='oblique']
        aux,=[q for q in ref['photographs'] if q['usage']=='support']
        for kind,src,path,field in (('profile',ref['profile'],'Profiles/'+code,'daylight'),
                                    ('angle',front,'Studio/'+code+'-angle','outdoor'),
                                    ('survey',aux,'Studio/'+code+'-survey','illumination')):
            r=row[kind]
            m=files.data('Track/'+path+'.json')
            check_race_gear(files,car['id'],kind,m)
            require(m['glb']==row['glb'] and m['png']==r['png'] and r['photo']==src['sha256']
                    and r['lights']==m[field] and bool(r['lights']),path+' measurement input')
            a,b=r['reference'],r['observed']
            if kind in ('profile','angle'):
                motion=m['motion']
                require(motion['revision']=='upright/1' and motion['tyres']==4 and
                        motion['mixed']==12 and motion['steps']==5 and
                        motion['fixed']==28204 and motion['turning']>100000 and
                        all(0.<=motion[k]<=.005 for k in ('rotationMM','stationaryMM','roadMM')) and
                        0.<=motion['belowMM']<=motion['patchMM']<=.001 and
                        0.<motion['speedMPS']<100 and 0.<motion['seconds']<.01,code+' spindle rig')
                if kind=='profile':
                    check_exposure_surfaces(r['surfaces'],mesh,code)
                    require(motion['seconds']==m['exposureSeconds'] and
                            motion['speedMPS']==m['speedMetresPerSecond'],code+' panning')
            if kind=='angle':
                light=m['outdoor']
                looks={'AgX':'AgX - Medium High Contrast','Khronos PBR Neutral':'None'}
                require(light['view']==m['viewTransform'] and looks.get(light['view'])==m['look']
                        and len(m['fixtures']['source'])==m['lamps']
                        and all(q['energy']>=0. for q in m['fixtures']['source'].values())
                        and all(v>=0. for v in light['power'].values())
                        and {'World','Canopy opening','Canopy edge','Near rail','Far rail'}<=set(light['power'])
                        and len(light['axis'])==len(light['target'])==3
                        and abs(sum(x*x for x in light['axis'])-1.)<.001,
                        code+' outdoor lights')
                require(len(a)==len(b)==11 and len(r['weight'])==10 and
                        r['order']==['mark-tyres','mark-nose','mark-wing','mark-asphalt','mark-behind',
                                     'nose','plane','tread','paint','structure','rearLettering']
                        and -40<=r['rearShiftPx']<=0
                        and all(len(line)==8 for line in a+b+r['weight'])
                        and all(0<=q<=255 for line in a+b for q in line)
                        and r['levels']==[.10,.50,.90,.98] and r['openRays']>=r['contributors']>=32
                        and min(r['counts'])>=32 and r['size']==[960,540],path+' angular samples')
                d=[[abs(x-y) for x,y in zip(ra,rb)] for ra,rb in zip(a,b)]
                pairs=[(e,w) for line,weights in zip(d[:10],r['weight'],strict=True) for e,w in zip(line,weights)]
                values=dict(combined=sum(e*w for e,w in pairs)/sum(w for _,w in pairs),
                            rear=sum(d[10])/8,surface=sum(map(sum,d[5:10]))/40,chroma=sum(d[i][7] for i in (1,5,8))/3,
                            markers=sum(sum(s[:4]) for s in d[:3])/12,
                            rgb=sum(sum(s[4:7]) for s in d[:3])/9)
                require(all(w>0 for e,w in pairs) and
                        all(abs(r['error'][k]-v)<.003 for k,v in values.items()),
                        code+' angular values')
                continue
            n=6 if kind=='profile' else 5
            require(len(a)==len(b)==len(r['order'])==n and
                    all(len(v)==(9 if n==6 else 5) and all(0<=x<=255 for x in v[:(7 if n==6 else 5)]) for v in a+b),path)
            d=[[y-x for x,y in zip(xr,yr)] for xr,yr in zip(a,b)]
            if kind=='profile':
                require(r['weight']==[1,1,1,2,1,1] and r['levels']==[.12,.5,.85,.96],path)
                def avg(fn):return sum(w*fn(v) for w,v in zip(r['weight'],d))/7
                check=dict(luma=avg(lambda v:sum(map(abs,v[:4]))/4),
                           rgb=avg(lambda v:sum(map(abs,v[4:7]))/3),
                           colourBalance=avg(lambda v:sum(map(abs,v[7:]))/2),
                           lumaRange=avg(lambda v:abs(v[3]-v[0])))
                require(all(abs(r['error'][k]-x)<.003 for k,x in check.items()),code+' profile levels')
            else:
                require(r['order']==['paint','wings','tyres','structure','road'] and min(r['counts'])>=80
                        and r['levels']==[.12,.42,.69,.88,.97],code+' visible surfaces')
                pairs=[(abs(x),w) for line,f in zip(d,r['weight'],strict=True)
                       for x,w in zip(line,f,strict=True)]
                require(all(w>0 for x,w in pairs) and
                        abs(sum(x*w for x,w in pairs)/sum(w for x,w in pairs)-r['error']['weighted'])<.007,
                        code+' daylight levels')


def check_exposure_surfaces(obs,mesh,team):
    key=team+' mounted exposure'
    labels=['noseTip','shoulder','endplate','flank','cover','finPlate']
    require(obs.get('mesh')==mesh and obs.get('order')==labels,key+' source')
    a,b=obs['reference'],obs['observed']
    require(len(a)==len(b)==len(obs['pixels'])==len(labels) and
            all(type(q) is int and 200<=q<=1200*300 for q in obs['pixels']),key+' samples')
    for v in a+b:
        require(len(v)==9 and 0<=v[0]<=v[1]<=v[2]<=v[3]<=255.001 and
                all(0<=k<=255 for k in v[4:7]) and abs(v[4]-v[5]-v[7])<.0016
                and abs(v[6]-v[5]-v[8])<.0016,key+' statistics')
    for name,groups,columns in (('luma',6,range(4)),('rgb',6,range(4,7)),
                                ('highlights',2,range(2,4))):
        mean=sum(abs(a[i][j]-b[i][j]) for i in range(groups) for j in columns)
        require(abs(mean/(groups*len(columns))-obs[name])<.0016,key+' '+name)


def check_mirrors(files, cars):
    base = files.data(TOOLS+'mirror_targets.json')
    table = files.data('Track/Checks/Mirrors.json')
    files.match(TOOLS+'mirror_targets.json', table['prior'])
    files.match(ASSETS+'Atelier.mesh', table['mesh'])
    require(set(table['inputs']) == {'Side', 'Angles', 'WheelPose'}, 'Mirror observations')
    for name, digest in table['inputs'].items():
        files.match('Track/Checks/'+name+'.json', digest)
    require(set(cars) == set(base) == set(table['cars']), 'Mirror pair roster')
    require(table['installation'] == dict(cockpitMM=178., plankMM=36.,
                                          estimatedEye=[0., 763., 0.]), 'Mirror datums')
    for code, car in cars.items():
        row = table['cars'][code]
        old = base[code]
        ink = row['ink']
        files.match(ASSETS+car['plate'], ink['print'])
        reason = 'Unverified mirror assembly '+code
        require(row['neighbour'] == old['nonMirror'] and row['assembly'] != old['previousAssembly']
                and ink['outside'] == old['outsidePanel'] and ink['panel'] != old['previousPrint']
                and row['previousMM'] == old['previousGlass'] and old['vane'] == (code != 'W17')
                and 0 <= row['maxMovementMM'] <= .085001, reason)
        aligned = row['alignment']
        require(aligned['original'] == old['originalErrors'] and aligned['first'] == old['firstFitErrors']
                and aligned['offsetXZ'] == old['offsetXZ'] and len(aligned['current']) == 3, reason)
        for a, b in zip(aligned['first'], aligned['current']):
            require(0 <= b < a if any(aligned['offsetXZ']) else abs(b-a) <= .001, reason)
        surface = row['optics']
        require(200 <= surface['widthMM'] <= 202 and 50 <= surface['heightMM'] <= 52 and
                0 <= surface['cornerInsetMM'] <= 10 and surface['minClearHeightMM'] >= 50 and
                24 <= surface['inboardDeg'] <= 28 and surface['spreadDeg'] > 8 and
                abs(surface['inboardDeg']-surface['outboardDeg']-surface['spreadDeg']) < .002 and
                surface['minRadiusMM'] >= 400 and surface['curvatureSamples'] >= 2701, reason)
        for layer in ('source', 'installed'):
            left, right = row[layer]
            require(left['solids'] == right['solids'] and 25 <= left['solids'] <= 27, reason)
            for side in (left, right):
                require(side['edges'] >= side['solids']-1 and len(side['marginsMM']) == 6
                        and min(side['marginsMM']) > 0 and side['clearLeadingFace'] > 0
                        and side['rear'] == side['driver'] == 10251 and side['lampSide'] == 15
                        and side['lampFront'] == 120, reason)


def check_camera_plan(files):
    r=files.data('Track/Checks/CameraPlan.json')
    files.match(ASSETS+'Atelier.mesh',r['mesh'])
    files.match(TOOLS+'track_fittings.py',r['caseSource'])
    require(files.data('Track/Checks/W17-Registration.json')['cockpit']['referenceSHA256']==r['photo']
            and r['frame']==[1200,750],'Different W17 overhead reference')
    changes = r['assembly']
    mirrors = files.data('Track/Checks/Mirrors.json')
    require(mirrors['mesh']==r['mesh'] and len(mirrors['cars'])==11, 'Missing camera assembly record')
    for name,item in mirrors['cars'].items():
        before,after = item['installedNeighbour'],item['completeNeighbour']
        if name=='W17':
            require(changes['prior']==before!=after==changes['current']
                    and changes['retained']==986 and changes['changed']=={
                    'Onboard camera':1,'Camera ferrule':2,'Telemetry antenna':1,
                    'Aerial lead':1,'Aerial grommet':2}
                    and changes['finish']=={'Telemetry antenna':1,'Aerial lead':1},
                    'Unexpected change outside W17 deck')
        else:
            require(before==after, 'Other body changed with W17 deck '+name)
    stations=files.data('Track/Checks/StationDetails.json')
    side=next(c for c in stations['cars'] if c['id']=='mercedes')['camera']
    require(r['mesh']==stations['mesh'] and r['side']==side and side['meanPx']<=.5,'W17 side changed')
    require(len(r['observations'])==len(r['rows'])==15 and len(r['bladeCentres'])==2 and
            r['rows']==sorted(set(r['rows'])) and r['prior']['rearMAE']>18,'Missing W17 measurements')
    for frame in ('prior','native','mobile'):
        view=r[frame]
        delta=[x-y for x,y in zip(view['rearX'],r['observations'],strict=True)]
        tips=[((x-a)**2+(y-b)**2)**.5 for (x,y),(a,b) in zip(view['tips'],r['bladeCentres'],strict=True)]
        require(all(abs(x-y)<.0002 for x,y in zip(delta,view['residualPx'],strict=True))
                and abs(view['rearMAE']-sum(map(abs,delta))/15)<.0002
                and abs(view['tipMAE']-sum(tips)/2)<.0002,'W17 residual mismatch')
        if frame=='prior':
            continue
        require(max(map(abs,delta))<1.65 and view['rearMAE']<.60 and view['tipMAE']<1.1
                and abs(view['frontWidthPx']-r['prior']['frontWidthPx'])<.75
                and abs(view['frontHeightPx']-r['prior']['frontHeightPx'])<1.5,'Check W17 outline')
        require([p['part'] for p in view['seats']]==['Telemetry antenna','Aerial grommet',
                'Aerial lead','Aerial grommet'] and all(p['probes']==32 and p['engagementMM']>1.85
                and p['exposedMM']>2.45 for p in view['seats']),'Unseated W17 deck fitting')
    sheet=r['sheet']
    require(sheet['file']=='CameraPlan.jpg' and sheet['size']==[2784,2250],'W17 inspection sheet')
    files.match('Track/White/CameraPlan.jpg',sheet['sha256'])


def check_camera_head(files, cars):
    book = files.data(TOOLS+'camera_targets.json')
    table = files.data('Track/Checks/CameraHead.json')
    files.match(ASSETS+'Atelier.mesh', table['mesh'])
    files.match(TOOLS+'camera_targets.json', table['targets'])
    files.match(TOOLS+'oblique.json', table['poses']['oblique'])
    files.match(TOOLS+'support_views.json', table['poses']['support'])
    require(len(table['cars']) == 11 and {p['code'] for p in table['cars']} == set(cars)
            and table['priorSource'] == book['source'], 'T camera assembly')
    measured = {p['id']:p for p in book['front']}
    support = {p['id']:p for p in book['top']}
    require(len(measured)==9 and set(support)=={'alpine','redbull'}, 'T camera targets')
    for row in table['cars']:
        code = row['code']
        key = row['id']
        for layer in ('native', 'mobile'):
            obs = row[layer]
            windows = obs['windowsMM']
            if code in ('MCL40','RB22','VCARB-03','VF-26','R26','MAC-26'):
                require(len(windows)==1 and windows[0][2]>94., code+' optical window')
            else:
                require(len(windows)==2, code+' optical windows')
            tips = obs['tipsMM']
            if code == 'W17':
                require(len(tips)==2 and max(abs(p[2]) for p in tips)<.01, code+' studio configuration')
                continue
            require(len(tips)==3 and 78.<tips[1][2]-tips[0][2]<92. and tips[2][1]<tips[0][1]
                    and abs(tips[2][2])<.01 and abs(tips[0][2]+tips[1][2])<.01,
                    code+' antenna arrangement')
            mounts = obs['contact']
            require(len(mounts)==3 and all(p['rimRays']>=150 and
                    min(p['depthMM'],p['revealMM'])>.04 for p in mounts), code+' plinth contacts')
            if key in measured:
                match = obs['front']
                require(0<=match['tipErrorPx']<row['prior']['tipErrorPx']*.5 and
                        abs(match['spreadPx']-match['targetPx'])<3. and
                        len(match['points'])==5 and match['photo']==row['prior']['photo'],
                        code+' local mask')
            if key in support:
                require(obs['plan']['centredPx']<3. and len(obs['plan']['points'])==3,
                        code+' socket plan')
        for part in ('tipsMM','windowsMM'):
            require(len(row['native'][part])==len(row['mobile'][part]) and all(
                abs(a-b)<.086 for v,w in zip(row['native'][part],row['mobile'][part])
                for a,b in zip(v,w)), code+' packed head')

    study = files.data('Track/Checks/WheelPose.json')
    angles = files.data('Track/Checks/Angles.json')
    require(study['mesh']==table['mesh']==angles['mesh'] and
            study['poses']==table['poses']['oblique'] and study['support']==table['poses']['support']
            and study['targets']==table['targets'], 'Wheel-only calibration provenance')
    lenses = {item['id']:item for item in files.data(TOOLS+'oblique.json')}
    extra = {item['id']:item for item in files.data(TOOLS+'support_views.json')}
    totals = {key:{metric:[] for metric in ('body','wheels','centre','ends')}
              for key in ('reference','wheelFit')}
    for row, geometry, pose in zip(study['cars'],table['cars'],angles['cars'],strict=True):
        key = row['id']
        require(row['code']==geometry['code'] and key==geometry['id']==pose['id'] and
                row['oblique']['reference']['body']==pose['meanPixels'] and
                row['oblique']['reference']['lens']==lenses[key]['lens'], key+' fixed lens')
        use_extra = measured.get(key,{}).get('angle')=='support'
        require(('support' in row)==use_extra and
                (not use_extra or row['support']['reference']['lens']==extra[key]['lens']),
                key+' second view')
        cap = row.get('support',row['oblique'])
        if key in measured:
            require(abs(cap['reference']['ends']-geometry['prior']['capErrorPx'])<.002,
                    key+' global cap residual')
        for which, results in totals.items():
            for field, values in results.items():
                if field in ('body','wheels'):
                    values.append(row['oblique'][which][field])
                elif key in measured:
                    values.append(cap[which][field])
    for which, results in totals.items():
        for field, values in results.items():
            require(len(values)==(11 if field in ('body','wheels') else 9)
                    and all(v>=0 for v in values)
                    and abs(sum(values)/len(values)-study['scores'][which][field])<.000051,
                    'Wheel-only sensitivity '+field)


def check_junctions(files,cars):
    data = files.data('Track/Checks/Bridges.json')
    book = files.data(TOOLS+'bridge_targets.json')
    files.match(TOOLS+'oblique.json',data['poses'])
    files.match(TOOLS+'bridge_targets.json',data['targets'])
    files.match(TOOLS+'support_views.json',data['support'])
    files.match(ASSETS+'Atelier.mesh',data['mesh'])
    targets = {item['code']:item for item in book['entries']}
    require(len(data['cars'])==11 and {r['code'] for r in data['cars']}==set(cars)==set(targets)
            and data['fields']==book['fields']==['stance','clearance','leg','convergence'],
            'Incomplete projection check')
    for row in data['cars']:
        code=row['code']
        rule=targets[code]
        require(rule['prior']==row['prior'] and rule['reference']==row['reference']
                and len(row['current'])==len(row['mobile'])==len(rule['prior'])==4,
                'Missing junction readings on '+code)
        if code in {'RB22','VCARB-03','R26','SF-26','FW48','MAC-26'}:
            for kind in ('access','mobileAccess'):
                detail=row[kind]
                require(detail['seatMM']>=.30 and detail['faceMM']>=.50 and
                        detail['painted']==(code!='RB22'),'Unverified access lid on '+code)
                if code=='RB22':
                    x,z=detail['centreMM']
                    # Measured centre is on the crown of the tilted socket.
                    # Its new foot is 193.25 mm aft and 17 mm off-centre.
                    require(abs(x-193.25)<.4 and abs(z+17)<.2 and
                            detail['sealSections']==168 and detail['sealSeatMM']>.80 and
                            detail['sealFaceMM']>.30 and
                            all(detail[name][1]<1.25<2.5<detail[name][0]
                                for name in ('obliquePx','supportPx')),
                            'Access registration or missing perimeter seal on '+code)
        landing='First flap' if code in {'W17','AMR26'} else 'Main plane'
        require(row['landing']==landing and
                max(abs(a-b) for a,b in zip(row['current'],row['mobile']))<=2.,
                'Wrong seating plane or quantization on '+code)
        if rule['range'] is None:
            require(code in {'W17','MCL40','AMR26'} and row['protected']==row['prior']
                    and row['toeParts']==(4 if code=='W17' else 0),
                    'Protected junction changed on '+code)
            if code=='AMR26':
                shadow=row['occlusion']
                require(shadow['unchangedParts']==10 and shadow['vertices']==19690,
                        'Changed AMR26 supports or nose flaps')
                for kind,field in [('source','current'),('mobile','mobile')]:
                    test=shadow[kind]
                    masked=test['hiddenPixels']
                    require(len(masked)==2 and min(masked)>0 and sum(masked)<=28
                            and test['priorShell']==test['supportsRestored']==rule['prior']
                            and [x-y for x,y in zip(row[field],rule['prior'])]==
                                test['delta']==[0.,0.,0.,-1.],
                            'AMR26 visible taper must be explained by the shell only')
        else:
            def outside(positions):
                return sum(max(0, a-x, x-b) for x,(a,b) in zip(positions,rule['range']))
            require(len(rule['range'])==4 and outside(row['prior'])==row['previousOutsidePx']
                    and abs(outside(row['current'])-row['currentOutsidePx'])<.001
                    and max(outside(row[k]) for k in ('current','mobile'))<outside(row['prior'])
                    and max(abs(a-b) for a,b in zip(row['current'],row['mobile']))<=2.,
                    'Unverified nose shape on '+code)
        for key in ('seats','mobileSeats'):
            mounts=row[key]
            require(len(mounts)==2 and {r['side'] for r in mounts}=={-1,1}
                    and all(r['samples']>=28 and r['footMM']>=.25 and r['collarMM']>=.25 for r in mounts),
                    'Open mounting face on '+code)


CROWN_VANES={'W17','SF-26','MCL40','AMR26','A526','FW48','MAC-26'}


def check_control_polygon(result, msg):
    """Recompute three vertical cuts of each displayed periodic spline in mm.

    Keep verification independent of NumPy, Blender and the generating script.
    Check all 176 mounted profiles, including locations outside the centreline.
    """
    from bisect import bisect_right
    series=result['sections']
    require(series['basis']=='periodic cubic ZY mm',msg)
    def at(line,z):
        j=bisect_right([p[0] for p in line],z)
        require(0<j<len(line),msg)
        (u,a),(v,b)=line[j-1],line[j]
        require(u<=z<v,msg)
        return a+(b-a)*(z-u)/(v-u)
    for key in ('before','after'):
        shapes=series[key]
        require(len(shapes)==8,msg)
        for points,thickness in zip(shapes,result[key+'MM'],strict=True):
            require(len(points)==32 and all(len(p)==2 and -500<p[0]<500 and
                    0<p[1]<650 for p in points),msg)
            curve=[]
            for j in range(32):
                span=[points[(j+k)%32] for k in (-1,0,1,2)]
                for i in range(8):
                    t=i/8
                    w=((1-t)**3, 3*t**3-6*t*t+4, 1+3*t+3*t*t-3*t**3, t**3)
                    curve.append([sum(x*p[d] for x,p in zip(w,span))/6 for d in (0,1)])
            upper,lower=curve[128::-1],curve[128:]+curve[:1]
            half=max(p[0] for p in curve)
            require(half>5 and abs(half+min(p[0] for p in curve))<.002,msg)
            for f,value in zip(result['halfWidths'],thickness,strict=True):
                h=at(upper,half*f)-at(lower,half*f)
                require(abs(h-value)<.001,msg)


def check_underside(code, result):
    msg='Inconsistent underside witness on '+code
    require(result['stationsMM']==[5,15,35,70,100,160,235,300]
            and result['halfWidths']==[0,.68,.85]
            and len(result['previous'])==64,msg)
    a,b=result['beforeMM'],result['afterMM']
    require(len(a)==len(b)==8 and all(len(line)==3 and all(0.<t<480. for t in line)
                                    for line in a+b),msg)
    require(max(y[0]-x[0] for x,y in zip(a[:7],b[:7]))>1.,msg)
    check_control_polygon(result,msg)
    fit=result['support']
    if code in {'AMR26','W17','MCL40'}:
        require(fit=='locked',msg)
        return
    require(len(fit['rows'])==len(fit['observed'])==3,msg)
    for key in ('before','after','mobile'):
        layer=fit[key]
        error=sum(abs(x-y) for x,y in zip(layer['x'],fit['observed'],strict=True))/3.
        require(abs(layer['mae']-error)<.00002 and abs(layer['offsetY'])<14.,msg)
    require(max(fit[k]['mae'] for k in ('after','mobile'))<min(1.,fit['before']['mae'])
            and max(abs(x-y) for x,y in zip(fit['after']['x'],fit['mobile']['x'],strict=True))<.35,msg)


def check_nose_volume(files,cars):
    report=files.data('Track/Checks/NoseVolume.json')
    optical=files.data('Track/Checks/Mirrors.json')['cars']
    survey=files.data('Track/Checks/Nose.json')
    photos={r['code'].replace(' ','-'):r for r in survey['cars']}
    files.match(ASSETS+'Atelier.mesh',report['mesh'])
    files.match(TOOLS+'track_nose_volume.py',report['stations'])
    files.match(TOOLS+'track_nose_check.py',report['inspection'])
    require(set(photos)==set(cars)==set(report['cars'])==set(optical) and
            report['ground']==36. and report['xc']==178. and
            len(survey['cars'])==11 and survey['points']==109,
            'Incomplete nose survey')
    frozen={
        'W17': '9b97abbc1212076a5d28722ccdf02dde16d6668dfee78aaf8fd809e0e6da7e36',
        'SF-26': '2ab47db3ce914f1781c3a7e28616dc5efeeacce148e53e8389ff50a5bbc6c4a2',
        'MCL40': '9da8b828c95a80b027f9139f9a51caf2a366b1da06a8a20d8bf321728ccff5c4',
        'RB22': 'a39281ab28acdb34a2caecc5a3e48682c291dbdbb70aeaea375273416fba40e1',
        'AMR26': '9fc60859ece906e7a16afd011734bb9f6f3f3c91cd568aed1cfeee7f4b092b15',
        'A526': '70b8c868c6daa1c54ef735dacf15ef5bb38643fb684481c02dc34495ae2e93ff',
        'FW48': '7d76c7c481cf2e914ea58385020162eb30c085b154459aef2b2b477d1d413c10',
        'VCARB-03': '04d2250fd8347fea058c73667ff8e43493b1005e0542e3c6ac90b3284ae557c3',
        'VF-26': '1be61b67acb19bcf5ba3883704c8e5bbb625dac24cfa8024d57521b3a5640ae8',
        'R26': 'c6b253cd299fca8df8772fea7e5c9425b023836cdc462ab91c74cc01c6c22f48',
        'MAC-26': '1a4fbabd2a20308891a3848cb7645661ef1257baff8e9871e51b4e0d228ffcf2',
    }
    for code,row in report['cars'].items():
        msg='Nose reference or assembly changed on '+code
        check_underside(code,row['underside'])
        assembly=row['assembly']
        mould=row['mould']
        prior=row['prior']
        edits=assembly['changed']
        seats={'Rocker fairing','Wishbone root fairing'}
        # Preserve the scope of the nose repair. A support sleeve can
        # change at either front corner, never a wishbone, push/pull rod or wheel.
        scope={'Actuator collar','Aerial socket','Camera window','Central flap housing',
               'Flap actuator','Flush adjuster bezel','Flush adjuster socket','Halo',
               'Halo fairing','Halo post','Instrument mast collar','Nose access lid seal',
               'Nose camera','Nose grille blade','Nose pylon','Nose quarter turn cup',
               'Nose quarter turn retaining ring','Nose quarter turn screw land',
               'Pitot aerial tip','Pitot bore rim','Pitot sensor','Pitot socket sleeve',
               'Pitot stem','Pylon shoe return','Survival cell and nose','Telemetry whisker'}
        blade={'Halo crown vane'}
        require(edits.get('Halo crown vane',0)==(2 if code in CROWN_VANES else 0),msg)
        require(row['xf']-row['xa']==145. and 1830.<=report['xc']-row['xa']<=2030.
                and assembly['locked']+sum(edits.values())==assembly['pieces']
                and assembly['locked']>940 and all(edits.get(k)==2 for k in seats)
                and set(edits)-seats-blade<=scope and len(set(edits)-seats-blade)<=25
                and assembly['prior']==optical[code]['completeNeighbour']==frozen[code]
                and assembly['current']==optical[code]['currentNeighbour']
                and assembly['prior']!=assembly['current'],msg)
        count=0 if code in ('MCL40','AMR26') else 2
        removed=['Pitot aerial tip','Pitot bore rim','Pitot sensor','Pitot socket sleeve']
        require(edits['Survival cell and nose']==1 and edits.get('Nose pylon',0)==count
                and edits.get('Pylon shoe return',0)==count
                and edits['Halo']==edits['Halo post']==edits['Halo fairing']==1
                and assembly['removed']==(removed if code=='VCARB-03' else []),msg)
        require(mould['sections']>=700 and mould['samples']==256
                and 0.<mould['minimumCurvaturePerM']<10.
                and 0.<=mould['flankAngleDeg']<=.0001
                and 20.<=mould['radius950']<200. and 45.<=mould['radiusXA']<200.
                and prior['minimumCover']<=mould['minimumCover'],msg)
        for layer in ('mould','source','mobile'):
            item=row[layer]
            require(all(.25<item[k]<110. for k in
                        ('reach','clearanceFront','minimumCover','side','keel','crown'))
                    and abs(item['reach']+item['clearanceFront']-100.)<.0001
                    and abs(item['frontXF']+item['reach']+1200.)<.0001
                    and abs(item['halfWidthXA']-mould['halfWidthXA'])<.35,msg)
        for field in ('minimumCover','keel','crown','side','frontXF'):
            require(abs(row['mobile'][field]-row['source'][field])<.23,msg)
        observation=row['observed']
        check=photos[code]
        require(observation['points']==check['points'],msg)
        for layer in ('source','mobile'):
            faces=row['faces'][layer]
            require(faces['faces']>4500 and faces['zero']==faces['reversed']==0
                    and .001<faces['minAreaMM2']<10.,msg)
        rods=row['rods']
        count={'SF-26':1,'RB22':2,'AMR26':1,'A526':1,'VF-26':1,
               'MCL40':2,'FW48':1,'MAC-26':1}.get(code,0)
        if count:
            fixed=code in ('FW48','MAC-26')
            n=1 if fixed else 25
            require(set(rods)=={'source','mobile'},msg)
            for layer in rods.values():
                require(len(layer)==count and {a['side'] for a in layer}==
                        ({-1,1} if count==2 else {1}),msg)
                for rod in layer:
                    require(rod['angles']==n and rod['samples']==n*210
                            and rod['degrees']==(0. if fixed else 3.35)
                            and all(len(rod[key])==n and .4<min(rod[key])<=max(rod[key])<150.
                                    for key in ('clearanceMM','overlapMM')),msg)
            for first,last in zip(rods['source'],rods['mobile']):
                require(first['side']==last['side']
                        and all(abs(a-b)<.4 for key in ('clearanceMM','overlapMM')
                                for a,b in zip(first[key],last[key])),msg)
        else:
            require(not rods,msg)
        if code not in {'W17','MCL40','AMR26'}:
            profile=observation['return']
            require(profile['distances']==[1.5,4.,8.,13.,19.],msg)
            for view in ('prior','current'):
                samples=profile[view]
                reference=profile['readings']
                pairs=list(zip(reference,samples['outlinePx'],strict=True))
                require(len(pairs)==2 and all(len(a)==len(b)==5 for a,b in pairs),msg)
                error=sum(abs(actual-target) for a,b in pairs for actual,target in zip(a,b))*.1
                require(0.<=error and abs(error-samples['localMAE'])<.00011,msg)
        for ver,label in [('original','previous'),('current','current')]:
            data=observation[ver]
            require(abs(data['obliquePx']-check[label+'Px'])<.00011 and
                    abs(data['sidePx']-check['side'+label.title()+'Px'])<.00011,msg)
    if plan.WHITE_INDEX in files.names:
        sheet=report['sheet']
        require(sheet['file']=='Noses.jpg' and sheet['size']==[3040,3854],'Nose detail plate')
        files.match('Track/White/Noses.jpg',sheet['sha256'])


def verify_upper_edges(files, cars):
    survey=files.data('Track/Checks/Nose.json')
    photometry=files.data(TOOLS+'nose_transitions.json')
    survey_cars={t['code'].replace(' ','-'):t for t in survey['cars']}
    anchors={s['id']:s for s in files.data(TOOLS+'bahrain.json')['studies']}
    points=files.data(TOOLS+'forebody_points.json')
    require(survey['sidePoints']==55 and photometry['schema']==1
            and len(photometry['sources'])==2
            and set(photometry['cars'])==set(survey_cars)==set(cars),
            'Unexpected edge columns')
    require(set(survey['edgeSources'])=={'track_crest.py','nose_transitions.json',
                                         'forebody_points.json','track_root.py'},
            'Missing edge probes')
    for path, sha in survey['edgeSources'].items():
        files.match(TOOLS+path,sha)
    count=0
    def avg(values):
        return sum(abs(x) for x in values)/len(values)
    for code,item in survey_cars.items():
        message='Upper nose '+code
        fixed=points['cars'][code]
        ref=photometry['cars'][code]
        columns=ref['legacy']
        x,*heights=fixed['nose']
        require([pair[:2] for pair in columns]==anchors[item['id']]['points'][2:5]
                and [p[0] for p in ref['half']]==list(range(x+10,x+20*len(heights)-10,20))
                and all(p[-1]>0. for p in columns+ref['half']), message)
        delta=avg([p[1]-p[2] for p in columns])
        require(abs(item['columnGapPx']-delta)<1.e-5
                and len(item['rootSideOffsetsPx'])==len(item['sideOffsetsPx'])==len(item['earlySideOffsetsPx'])==5
                and avg(item['rootSideOffsetsPx'])<item['sidePreviousPx']
                and abs(avg(item['sideOffsetsPx'])-item['sideCurrentPx'])<.00012
                and item['sideIncreased']==(item['sideCurrentPx']>item['sidePreviousPx'])
                and item['sideCurrentPx']-item['sidePreviousPx']<=delta+.00011
                and item['currentPx']<item['previousPx']
                and item['currentPx']<=item['rootAnglePx']+.00011, message)
        bands=item['edges']
        require(set(bands)=={'early','root','current'},message)
        for key,n in [('upper',len(heights)),('half',len(heights)-1),('legacy',3)]:
            signals=[bands[step][key] for step in ('early','root','current')]
            require(all(len(group)==n for group in signals),message)
            initial,intermediate,installed=map(avg, signals)
            require(installed<initial and installed<=intermediate,message)
        count+=len(ref['half'])
    require(count==104,'Missing intermediate nose transitions')


def check_forebody(files,cars):
    verify_upper_edges(files,cars)
    trial=files.data('Track/Checks/Forebody.json')
    frozen=files.data(TOOLS+'forebody_points.json')
    assembly=files.data('Track/Checks/NoseVolume.json')
    require(frozen['schema']==1 and frozen['mesh']==trial['previousMesh']==
            '306c4b282d905dc782be39c98057075758edfdf19e995deae43b02a758f049f6'
            and trial['mesh']==assembly['mesh']!=trial['previousMesh']
            and set(cars)==set(trial['cars'])==set(frozen['cars'])
            and trial['sections']==[-1000,-818,-547,-400,-292,-145,0,160,320],
            'Wrong forebody capture')
    require(set(trial['sources'])=={'track_halo.py','track_root.py','track_body.py','track_aperture.py',
            'running_gear.py','track_links.py','track_nose_check.py',
             'track_monocoque.py','track_root_check.py','white_roots.py','track_access.py','glb.py','track.glsl','forebody_points.json','bahrain.json'},
            'Missing forebody dependency')
    for file,value in trial['sources'].items():
        files.match(TOOLS+file,value)
    counts=[0,0]
    for code,row in trial['cars'].items():
        msg='Forebody '+code
        pin=frozen['cars'][code]
        trace=assembly['cars'][code]['assembly']
        changes=row['changed']
        require(trace['current']==row['currentHash']!=row['priorHash']==pin['full']
                and all(changes[name]==1 for name in ('Halo','Halo post','Halo fairing',
                        'Survival cell and nose','Pitot stem','Instrument mast collar'))
                and all(changes.get(name,0)==2
                        for name in ('Rocker fairing','Wishbone root fairing'))
                and all(changes[k]<=trace['changed'][k] for k in changes),msg)
        files.match('Track/STEP/'+code+'.step',row['cad'])
        files.match('Track/GLB/'+code+'.glb',row['glb'])
        check=row['installed']
        probes=1 if pin['signal'][5] is None else 2
        extra=2 if code in CROWN_VANES else 0
        if extra:
            rail=check['vanes']
            require(set(rail)=={'source','mobile'},msg)
            for tips in rail.values():
                require(len(tips)==2 and all(t['turns']==2 and
                        min(t['start'],t['rear'],t['thickness'])>2. and
                        t['anchor']>5. and t['crown']>4. for t in tips),msg)
            require(all(abs(a[k]-b[k])<.3 for a,b in zip(rail['source'],rail['mobile'])
                        for k in ('start','rear','anchor','thickness','crown')),msg)
        else:
            require(check['vanes']=={},msg)
        require(check['probes']==probes and check['parts']==14+4*probes+extra
                and 0.<check['minAreaMM2']<1. and 0.<check['minNormalDot']<=1.
                and check['exactCoordinates'] is True
                and 0.<=check['floatCastMM']<=2.**-13+5.e-9
                and 0.<check['quantisationMM']<=1./16.
                and .05<check['maxErrorMM']<=check['floatCastMM']+check['quantisationMM']+1.5e-8
                and min(check['sourceFaces'],check['mobileFaces'])>12000
                and row['cluster']==14+4*probes+extra,msg)
        exposed=row['sleeveExposed']
        require(len(exposed)==2 and exposed[1]==[0,0] and len(exposed[0])==2 and
                all(type(n)==int and 0<=n<=28 for n in exposed[0]) and sum(exposed[0])>0,msg)
        seats=check['shoulders']
        for stage in ('source','mobile'):
            group=seats[stage]
            require(len(group)==4 and {(t['side'],t['cover']) for t in group}==
                    {(side,name) for side in (-1,1) for name in
                     ('Rocker fairing','Wishbone root fairing')}
                    and min(t['tubMM'] for t in group)>4.
                    and min(t['armMM'] for t in group)>1.
                    and min(t['endMM'] for t in group)>3.,msg+' shoulder')
        require(all((a['side'],a['cover'])==(b['side'],b['cover'])
                    and max(abs(a[k]-b[k]) for k in ('tubMM','armMM','endMM'))<.5
                    for a,b in zip(seats['source'],seats['mobile'])),msg+' quantised seats')
        fit=row['clearance']
        require(fit['armMirrorMM']==0. and fit['bootGapMM']>1. and fit['aerialClear'] is True
                and fit['heelClear'] is True and fit['bladeSeats']==fit['priorSeats'] in (0,2),msg)
        old,new=row['prior'],row['current']
        require(len(new['probes'])==probes and 0.<=new['tipErrorPx']<min(old['tipErrorPx'],2.5),msg)
        px,py=new['probes'][0]
        u,v=pin['signal'][3:5]
        require(abs(((px-u)**2+(py-v)**2)**.5-new['tipErrorPx'])<.0002,msg)
        pre=row['preJunction']
        require(pre['readings']==new['halo']['readings']==len(pre['deltaPx'])
                and abs(pre['meanPx']-sum(map(abs,pre['deltaPx']))/pre['readings'])<.00011
                and new['halo']['meanPx']<pre['meanPx'],msg)
        for i,key in enumerate(('upper','halo')):
            n=len(pin['nose'])-1 if i==0 else sum(x is not None for x in sum(pin['edge'],[]))
            counts[i]+=n
            for d in (old[key],new[key]):
                errors=d['deltaPx']
                require(len(errors)==n==d['readings'] and max(map(abs,errors))<20.
                        and abs(d['meanPx']-sum(map(abs,errors))/n)<.00011,msg)
            require(0.<=new[key]['meanPx']<old[key]['meanPx'],msg)
        for version in (old,new):
            require(all(len(version[k])==9 for k in ('depth','keel','crown')) and
                    all(abs(d-t+b)<.0002 for d,t,b in
                        zip(version['depth'],version['crown'],version['keel'],strict=True)),msg)
        require(min(row['gain'][4:6])>12. and max(row['gain'])<75. and
                all(abs(b-a-g)<.0002 for a,b,g in zip(old['depth'],new['depth'],row['gain'],strict=True)),msg)
    require(counts==[115,228],'Forebody registration coverage')
    dims={'Roots.jpg':[4353,4666],'Halos.jpg':[5249,3676],'Pitots.jpg':[3777,4732],'Seats.jpg':[4785,4556]}
    require(set(trial['sheets'])==set(dims),'Forebody plates')
    for name,size in dims.items():
        require(trial['sheets'][name]['size']==size,name)
        if plan.WHITE_INDEX in files.names:
            files.match('Track/White/'+name,trial['sheets'][name]['sha256'])


def check_stern(files, cars):
    base = files.data(TOOLS+'rear_targets.json')
    table = files.data('Track/Checks/Stern.json')
    optics = files.data('Track/Checks/Mirrors.json')['cars']
    files.match(ASSETS+'Atelier.mesh', table['mesh'])
    files.match(TOOLS+'rear_targets.json', table['target'])
    files.match(TOOLS+'bahrain.json', table['cameras'])
    require(set(base['cars']) == set(table['cars']) == set(cars) == set(optics)
            and base['rows'] == [60, 75, 85, 95, 110, 125, 138], 'Rear edge coverage')
    for code, car in cars.items():
        old, item, mirror = base['cars'][code], table['cars'][code], optics[code]
        msg = 'Rear endplate '+code
        ink = old['print']
        printed = mirror['ink']['print']
        files.match(ASSETS+car['plate'], printed)
        if code == 'A526':
            lip = mirror['ink']['lip']
            require(lip == dict(prior=ink['printed'], samples=270609, bounds=[0, 1664, 851, 2272])
                    and printed == 'eeef5c63565ce5be33ca68f28f59be92a30e724b306f240d5fbaf2184fb14ca2'
                    and printed != lip['prior'], msg+' nose plate')
            printed = lip['prior']
        else:
            require('lip' not in mirror['ink'], msg+' unexpected nose plate')
        changes = {
            'RB22': ('462651b750d2443c151ef7f591a272ffee25f5baeb986890a38d08ac24fdae3a',
                   [[19914,3411,476,3718,630],[8854,2177,2474,2335,2568],[19918,378,1308,685,1462],[8854,3129,2474,3287,2568]]),
            'VCARB-03': ('f5683686d81633c5dbf194663f3173a1983929e0c5eb843bfd1913c318088769',
                   [[19467,3367,453,3698,587],[19463,397,1285,730,1419]]),
        }
        if code in changes:
            stamp, windows = changes[code]
            rolled = mirror['ink']['rolled']
            require(printed == stamp and rolled == dict(prior=ink['printed'],windows=windows)
                    and printed != rolled['prior'],msg+' cheek transfer')
            printed=rolled['prior']
        else:
            require('rolled' not in mirror['ink'],msg+' unexpected cheek transfer')
        require(mirror['frontNeighbour'] == old['prior'] != old['installed'] == mirror['installedNeighbour']
                and len(old['aftX']) == 7 and len(old['tyres']) == 2
                and old['priorPrint'] != printed == ink['printed']
                and mirror['ink']['rear'] == ink['samples'] and len(ink['samples']) == 2
                and ink['before'] != ink['after'] and min(ink['samples']) > 0, msg)
        require(set(item['ink']) == set(old['ink']), msg)
        for title, detail in item['ink'].items():
            box = detail['rect']
            require(len(box) == 4 and box[0] < box[2] and box[1] < box[3], msg)
            u, v, w, h = (a-b for a, b in zip(box, old['ink'][title], strict=True))
            offset = ((u+w)**2+(v+h)**2)**.5/2.
            require(abs(offset-detail['offset']) <= .00051 and 0 <= offset < 6.2
                    and .999 <= detail['coverage'] <= 1., msg)
        before, after = item['tyreErrorPx']
        require(0 <= after < min(1.2, before) and len(item['camera']) == 7
                and 15 < item['camera'][3] < 286, msg)
        for view in ('fixed', 'perspective'):
            prior = item['before'][view]
            source, packed = (item[k]['edge'][view] for k in ('source', 'installed'))
            for estimate in (prior, source, packed):
                residual = estimate['error']
                require(len(residual) == 7 and
                        abs(sum(map(abs, residual))/7.-estimate['mean']) < .00011, msg)
            require(max(source['mean'], packed['mean']) < prior['mean']
                    and abs(source['mean']-packed['mean']) < .02, msg)
            if view == 'fixed':
                require(max(source['mean'], packed['mean']) < 1.7 and
                        max(map(abs, source['error']+packed['error'])) < 3.1, msg)
        for key in ('source', 'installed'):
            pair = item[key]['installation']
            require(len(pair) == 2, msg)
            for side in pair:
                bottom, top = side['signalMM']
                lens = side['lens']
                lo, hi = lens['aboveDatumMM']
                require(700 <= lo < bottom-36 < top-36 < hi <= 870 and lens['xrMM'] <= 750.
                        and 0 <= lens['fittedAxisDeg'] <= 5. and 0 <= lens['planeErrorMM'] < .28
                        and lens['readings'] == 69, msg)
                require(700 <= bottom-36 < top-36 <= 870 and side['fasteners'] == 3
                        and side['rays'] == 231 and 1.5 < side['faceMM'] < 2.25
                        and 3 < side['edgeMM'] < 5 and 8 < side['landMM'] < 9
                        and 2430 < side['maxX'] <= 2495., msg)
    if plan.WHITE_INDEX in files.names:
        sheet = table['sheet']
        require(sheet['file'] == 'Stern.jpg' and sheet['size'] == [3040, 4876], 'Rear reference sheet')
        files.match('Track/White/Stern.jpg', sheet['sha256'])


def check_endplates(files, cars):
    rear = files.data(TOOLS+'rear_targets.json')['cars']
    marks = files.data(TOOLS+'endplate_targets.json')
    base = files.data(TOOLS+'mirror_targets.json')
    record = files.data('Track/Checks/Endplates.json')
    mirror = files.data('Track/Checks/Mirrors.json')['cars']
    files.match(ASSETS+'Atelier.mesh', record['mesh'])
    files.match(TOOLS+'bahrain.json', record['cameras'])
    files.match(TOOLS+'endplate_targets.json', record['target'])
    files.match('Track/Checks/WheelPose.json', record['pose'])
    require(set(marks['crest']) == {'SF-26', 'FW48', 'R26'}
            and len(marks['levels']) == 9, 'Crest observations')
    require(set(marks['side']) == set(cars) == set(record['cars'])
            and marks['prior'] == base['W17']['nonMirror'] != marks['installed']
            and marks['changed'] == {'Front endplate':2, 'Endplate bolt':4,
                'Endplate fairing stem':2, 'Endplate trailing blade':2, 'Endplate shoe':2}
            and marks['rows'] == list(range(390, 571, 20)), 'Endplate targets')
    for code, row in record['cars'].items():
        why = 'Outboard joints or outline '+code
        installed = marks['installed'] if code == 'W17' else base[code]['nonMirror']
        if code in marks['crest']:
            from statistics import median
            entry = marks['crest'][code]
            require(installed == entry['prior'] != entry['installed'], why)
            expected = {'Front endplate': 2}
            if code != 'SF-26':
                expected['Endplate bolt'] = 4
            require(entry['changed'] == expected, why)
            installed = entry['installed']
            a, b = row['crest']['earlier'], row['crest']['current']
            require(a['side']['meanPx'] > b['side']['meanPx']
                    and b['side'] == row['source']['silhouette'], why)
            for key in ('reference', 'wheelFit'):
                orig, final = a[key], b[key]
                require(final['error'] < orig['error'] and final['shape'] < orig['shape']
                        and final['spanError'] < orig['spanError']+.1, why)
                for r in (orig, final):
                    require(len(entry['x']) == len(entry['mask']) == len(r['curve']) == 9, why)
                    d = [x-t for x,t,use in zip(r['curve'],entry['x'],entry['mask']) if use]
                    m = median(d)
                    require(len(d) >= 8 and abs(m-r['shift']) < .001
                            and abs(sum(abs(x-m) for x in d)/len(d)-r['shape']) < .001
                            and abs(sum(map(abs,d))/len(d)-r['error']) < .001
                            and abs(abs(r['span']-entry['yr'][1]+entry['yr'][0])-r['spanError']) < .001,
                            why)
        require(mirror[code]['frontNeighbour'] == installed == rear[code]['prior']
                and mirror[code]['installedNeighbour'] == rear[code]['installed'], why)
        obs = marks['side'][code]
        for layer in ('source', 'installed'):
            data = row[layer]
            walls = data['boundsXFHeightSpanMM']
            foils = ['Main plane','First flap','Trim flap']
            require(len(walls) == 2 and 565 < walls[0][2] < walls[1][2] < 680
                    and data['foilContacts'] == [foils, foils], why)
            result = data['silhouette']
            require(len(result['closest']) == len(obs) == 6, why)
            d = [((x-u)**2+(y-v)**2)**.5 for (x,y),(u,v) in zip(obs, result['closest'])]
            require(abs(sum(d)/6-result['meanPx']) <= .001 and
                    abs(max(d)-result['maxPx']) <= .001, why)
            require([r['side'] for r in data['attachment']] == [-1,1], why)
            for s in data['attachment']:
                require(set(s['foils']) == set(foils) and len(s['proudMM']) == 2
                        and all(0. < p < 3. for p in s['proudMM'])
                        and all(p['samples'] > 0 and p['minCoverMM'] > 2.
                                for p in s['foils'].values()), why)
            if code != 'W17':
                continue
            require([r['side'] for r in data['detail']] == [-1, 1], why)
            for seat in data['detail']:
                expected = {k:1 for k in (*foils, 'Outboard tunnel', 'Endplate fairing stem',
                                           'Endplate trailing blade', 'Endplate shoe')}
                expected['Endplate bolt'] = 2
                require(seat['joints'] == expected and len(seat['proudMM']) == 2
                        and all(1. < q < 3. for q in seat['proudMM']), why)
                foot = seat['landing']
                require(foot['stations'] == 421 and foot['open'] == 0 and
                        1. < foot['minMM'] < foot['maxMM'], why)
                require(set(seat['foils']) == set(foils), why)
                for name, n in zip(foils, (70,68,88)):
                    stat = seat['foils'][name]
                    require(stat['samples'] == n and stat['minCoverMM'] > 2., why)
                require(len(marks['highlights']) == len(seat['edgePx']) == 10, why)
                mae = sum(abs(p-t) for p,t in zip(seat['edgePx'], marks['highlights']))/10
                require(abs(mae-seat['meanPx']) <= .001 and mae < 2.5, why)
        require(abs(row['source']['silhouette']['meanPx']
                    -row['installed']['silhouette']['meanPx']) < .04, why)
    for side in record['before']['frontal']:
        require(side['meanPx'] > 15. and side['landing']['stations'] == 421 and
                side['landing']['open'] > 280, 'Old endplate shape')
    if plan.WHITE_INDEX in files.names:
        sheet = record['sheet']
        require(sheet['size'] == [2240,3032] and sheet['file'] == 'Endplates.jpg', 'Wall sheet')
        files.match('Track/White/Endplates.jpg', sheet['sha256'])
        detail = record['crests']
        require(detail['file'] == 'Crests.jpg' and detail['size'] == [2440,3110], 'Upper edges')
        files.match('Track/White/Crests.jpg', detail['sha256'])


def check_reports(files, cars, movies):
    check_junctions(files,cars)
    check_nose_volume(files,cars)
    check_forebody(files,cars)
    check_camera_head(files,cars)
    check_camera_plan(files)
    check_mirrors(files,cars)
    check_endplates(files,cars)
    check_stern(files,cars)
    check_steering(files,cars)
    if plan.PROFILE_REPORT in files.names:check_light_levels(files,cars)
    reports = 'Track/Checks/'
    mouth = files.data(reports+'Shutters.json')
    files.match(ASSETS+'Atelier.mesh',mouth['mesh'])
    files.match('Track/GLB/AMR26.glb',mouth['glb'])
    require(mouth['code']=='AMR26' and mouth['bladesPerBank']==8 and mouth['raysPerExport']==48
            and mouth['columns']==['iOS','GLB'] and len(mouth['maxVerticalDeltaMm'])==2
            and max(mouth['maxVerticalDeltaMm'])<.7
            and mouth['meanCornerPx']<3 and mouth['maxCornerPx']<5
            and mouth['visiblePixels']['side']<500 and mouth['visiblePixels']['above']>12000,
            'AMR26 extractor geometry mismatch')
    stations = files.data(reports+'StationDetails.json')
    files.match(ASSETS+'Atelier.mesh',stations['mesh'])
    require(len(stations['cars'])==len(cars)
            and {r['id'] for r in stations['cars']}=={c['id'] for c in cars.values()},
            'Station checks do not cover the field')
    for r in stations['cars']:
        for area,count in (('camera',6),('drum',2)):
            d=r[area]
            require(len(d['anchors'])==len(d['residualPx'])==count
                    and all(0.<=q<10. for q in d['residualPx'])
                    and abs(sum(d['residualPx'])/count-d['meanPx'])<.001
                    and 0.<=d['meanPx']<d['beforePx'],
                    f"Unverified {area} on {r['id']}")
    ports = files.data(reports+'NosePorts.json')
    files.match(ASSETS+'Atelier.mesh',ports['mesh'])
    port_keys={'W17','MCL40','R26','AMR26','VCARB-03'}
    require({row['key'] for row in ports['cars']}==port_keys and len(ports['cars'])==5
            and ports['columns']==['STEP','GLB','iOS'] and ports['rays']==41,'Nose opening checks')
    for row in ports['cars']:
        key=row['key']
        files.match('Track/STEP/'+key+'.step',row['step'])
        files.match('Track/GLB/'+key+'.glb',row['glb'])
        expect={'edge':4,'recess':5 if key=='R26' else 3,'blade':4 if key=='R26' else 0}
        for q in row['rays']:
            values=q['distance']
            kind=q['kind']
            expect[kind]-=1
            a,b={'edge':(-.1,4.),'blade':(1.,4.),
                 'recess':(row['estimatedDepth']-.2,row['estimatedDepth']+.2)}[kind]
            require(len(values)==3 and all(a<v<b and abs(values[0]-v)<.35 for v in values),
                    'Incorrect nose opening '+key)
        require(not any(expect.values()),'Missing nose probe '+key)
    mobile = files.data(reports+'Mobile.json')
    files.match(TOOLS+'track_mobile.py',mobile['tool'])
    expected = {stem+'-'+view+'.jpg':'Track/Studio/'+stem+'-'+view+'.png'
                for stem in cars for view in plan.MOBILE_VIEWS}
    if movies:
        expected.update({stem+'-light.mp4':'Track/Sweeps/'+stem+'.mp4' for stem in cars})
    require(mobile['width']==1920 and set(mobile['assets'])==set(expected),'Missing phone versions')
    require(len({r['mobile'] for r in mobile['assets'].values()})==len(expected),'Duplicate phone assets')
    for name,source in expected.items():
        row=mobile['assets'][name]
        files.match(source,row['source'])
        files.match(STILLS+name,row['mobile'])
        require(32. <= row['dB'] < 200. and min(row['size'])>0, 'Unchecked phone version '+name)
        if name.endswith('.mp4'):
            require((row['frames'],row['fps'],row['size'])==(141,30,[1024,640]),name)
        else:
            width,height=png_size(files,source)
            target=[1920,round(1920*height/width)]
            require(mobile_print_size(files,STILLS+name)==row['size']==target,
                    'Unexpected crop or size '+name)
            if name.endswith('-survey.jpg'):
                require(target[1] in (1080,1279,1280,1281),'Wrong survey height '+name)
    receipts = files.data(reports+'TrackResources.json')
    codes = [car['code'] for car in cars.values()]
    require(receipts['series'] == 'track' and set(receipts['exports']) == set(codes), 'TrackResources.json')
    for ext in (*plan.ARCHIVES, 'ibl', 'look'):
        key = 'Atelier.'+ext
        files.match((BASE if ext in ('ibl', 'look') else ASSETS)+key, receipts['resources'][key])
    files.match(TOOLS+'CircuitPrint.png', receipts['printing']['atlas'])
    files.match(ASSETS+'Atelier.coat', files.data(reports+'Coating.json')['sha256'])
    files.match(ASSETS+'Atelier.rays', files.data(reports+'RayTree.json')['sha256'])
    witnesses = files.data(reports+'Rays.json')
    for k,ext in (('geometry','mesh'),('trees','rays'),('light','light')):
        files.match(ASSETS+'Atelier.'+ext,witnesses[k])
    for k,src in (('assembly','ray.js'),('shader','ray.glsl'),('shading','secondary.glsl')):
        files.match(TOOLS+src,witnesses[k])
    require(witnesses['reference']=='Embree' and witnesses['cameraViews']==[0,4,5,11,12] and
            [p['code'] for p in witnesses['results']]==codes,'Reflected hit references')
    for metric,key in [('count','occupied'),('hit','secondaryHits')]:
        require(sum(row[metric] for row in witnesses['results'])==witnesses[key],key)
    for hit in witnesses['results']:
        require(hit['count']>10000 and hit['hit']>4000 and hit['maxErrorMM']<1 and
                all(hit[f]==0 for f in ('extra','wrong','missing','tag','overflow')),hit['code'])
        response=hit['returnedSurface']
        require(response['positionMM']['mean']<.05 and response['positionMM']['max']<1 and
                response['normalDifference']['max']<.01 and response['visibility']['max']<.003
                and response['light']['max']<.01,hit['code'])
    for survey in ('Angles', 'Side', 'Contacts'):
        files.match(ASSETS+'Atelier.mesh', files.data(reports+survey+'.json')['mesh'])
    checks = files.data('Track/GLB/Validation.json')
    require(set(checks) == {stem+'.glb' for stem in cars}, 'Incomplete GLB validation')
    for name, row in checks.items():
        require(row['issues']['numErrors'] == row['issues']['numWarnings'] == 0, 'Khronos validation '+name)
    for name in (reports+'Geometry.json', 'Track/STEP/Grid.json'):
        rows = files.data(name)
        require([row['model'] for row in rows] == codes, name)
        for row in rows:
            stats = receipts['exports'][row['model']]
            if name.endswith('Geometry.json'):
                require(row['glbVariants'] == 5 and row['sourceTriangles'] == stats['glb']['triangles']
                        and row['stepNamedAndColouredSolids'] == row['solids'] == stats['step']['solids'], name)
            else:
                require(row['unit'] == 'mm' and row['reimportedSolids'] == stats['step']['solids'], name)
    check_studio(files, cars, receipts, movies)


def check_pose(r, p, qa, frames):
    code=r['code']
    cfg=qa['configuration']
    move=qa['travel']
    require(p['code']==code and p['spec']==qa['spec'] and p['source']==r['files'][code+'.blend'],code)
    require(move['newPartCrossings']==0 and move['checkedFrames']==frames and
            move['maxPivotDriftMM']<.001 and 0<=p['peakAngleDifferenceDeg']<.002,code+' display poses')
    require(set(p['front'])==set(move['frontPieces']) and
            len(p['front'])==r['fore']==cfg['movingFrontProfiles'] and
            p['rear']==['Lower rear flap','Active rear flap'],code+' moving elements')
    require(p['front']==(['Trim flap'] if code in ('W17','AMR26') else ['First flap','Trim flap']),code)
    active=p['activeSpanMM']
    require(set(active)==set(p['front']+p['rear']) and r['trimSpan']==active['Trim flap'],code)
    keys={'Main plane','First flap','Trim flap','Rear wing main plane','Lower rear flap','Active rear flap'}
    require(set(p['maximumDegrees'])==keys,code)
    for k,v in p['maximumDegrees'].items():
        require(len(v)==len(frames) and v[0]==0,code)
        if k not in active:
            require(not any(v),(code,k))
            continue
        spans=active[k]
        target=move['frontDegrees' if k in p['front'] else 'rearDegrees']
        require(all(a<b for a,b in zip(v,v[1:])) and abs(v[-1]-target)<.002,(code,k))
        require(spans[0][0]<-400 and spans[-1][1]>400 and
                abs(spans[0][0]+spans[-1][1])<.25 and all(a<b for a,b in spans),(code,k))
        if len(spans)!=1:
            require(k in p['front'] and len(spans)==2 and spans[0][1]<0<spans[1][0] and
                    abs(spans[0][1]+spans[1][0])<.25,(code,k))
    require(r['mast']==[p['cameraWidthMM'],p['intakeBodyWidthMM']] and min(r['mast'])>0,code)
    require(len(p['links'])==4 and r['rod']==cfg['frontRod'],code)
    for i,end in enumerate(('front','rear')):
        pair=[x for x in p['links'] if x['axle']==end]
        require([x['side'] for x in pair]==['left','right'],code)
        for rod in pair:
            a=rod['outwardDegrees']
            require(rod['spanMM']>100 and rod['type']==cfg[end+'Rod']==('push' if a<0 else 'pull')
                    and 1<abs(a)<90 and abs(a-r['rodAngle'][i])<.1,code+' '+end+' rod')


def check_travel(files,cars):
    """Verify all distances and compare both moving surfaces with their records."""
    from travel_review import validate
    base='Track/White/'
    page=files.read(base+'Travel.html')
    record=embedded(page,b'motion')
    html=files.read(TOOLS+'white_travel.html').replace(b'\r\n',b'\n')
    require(html.count(b'@@TRAVEL@@')==1 and page==html.replace(b'@@TRAVEL@@',record),
            'Stale motion exhibit or non-local code')
    motion=json.loads(record)
    ledger=files.data(base+'Measurements.json')
    files.match(base+'Measurements.json',motion['measurements'])
    n,d=validate(motion,ledger)
    require(set(motion['cars'])==set(cars) and n==2200 and d>0,'Incomplete clearance records')
    for filename,sha in motion['source'].items():files.match(TOOLS+filename,sha)
    for code,row in motion['cars'].items():files.match(base+code+'.blend',row['blend'])


def check_white(files, cars):
    base = 'Track/White/'
    page = files.read(plan.WHITE_INDEX).decode('utf8')
    require('proof=false;' in page and '__CARS__' not in page, 'White proof page')
    require('id="travel"' in page and 'Travel.html#' in page,'Missing motion link')
    check_travel(files,cars)
    require('id="closePair"' in page and 'id="closeViews"' in page, 'Missing current comparison')
    local=files.data('Track/Checks/Forebody.json')['cars']
    require(files.read(base+'Details.jpg', 3) == b'\xff\xd8\xff' and
            'href="Details.jpg"' in page,'Missing mechanical contact sheet')
    require(files.read(base+'Noses.jpg', 3) == b'\xff\xd8\xff' and 'href="Noses.jpg"' in page,
            'Missing nose detail comparison')
    for plate in ('Roots.jpg','Halos.jpg','Pitots.jpg','Seats.jpg'):
        require(files.read(base+plate,3)==b'\xff\xd8\xff' and f'href="{plate}"' in page,plate)
    require(files.read(base+'Stern.jpg', 3) == b'\xff\xd8\xff' and 'href="Stern.jpg"' in page,
            'Missing rear wall comparison')
    require(files.read(base+'Crests.jpg', 3) == b'\xff\xd8\xff' and 'href="Crests.jpg"' in page,
            'Missing crest comparison')
    require(files.read(base+'Endplates.jpg', 3) == b'\xff\xd8\xff' and 'href="Endplates.jpg"' in page,
            'Missing W17 wing comparison')
    require(files.read(base+'Comparison.jpg', 3) == b'\xff\xd8\xff', 'Missing white comparison')
    data = page.split('<script id="records" type="application/json">',1)[1].split('</script>',1)[0]
    records = json.loads(data)
    require([r['code'] for r in records] == list(cars), 'White edition order')
    report = files.data(base+'Measurements.json')
    poses = files.data(base+'Actuation.json')
    require(poses['specSHA256']==report['specSHA256'] and set(poses['cars'])==set(cars) and
            poses['frames']==list(range(1,26,3)) and 'href="Actuation.json"' in page,'White pose records')
    same_view = {}
    micro = files.data(base+'Details.json')['cars']
    require(set(micro)==set(cars), 'Missing detail photos')
    files.match(ASSETS+'Atelier.mesh',report['mesh'])
    files.match('Source/specs/fia_2026_11teams_spec.json',report['specSHA256'])
    checks = {r['code']:r for r in report['cars']}
    curves = files.data(base+'Continuity.json')
    cross = {r['car']:r for r in curves['cars']}
    require(set(checks) == set(cross) == set(cars), 'Incomplete STEP checks')
    for r in records:
        code = r['code']
        macro = code+'-'+plan.WHITE_DETAILS[code][0]+'.png'
        require(set(r['files']) == {code+s for s in plan.WHITE_SUFFIXES}|{macro}, code)
        require(r['macro']==macro and png_size(files,base+macro)[0]>=1920,macro)
        check_pose(r,poses['cars'][code],checks[code],poses['frames'])
        m=micro[code]
        image=code+'-micro.png'
        require(m['image']==image and m['sha256']==r['files'][image] and
                m['source']==r['files'][code+'.blend'] and m['samples']>=96,image)
        shot=m['shot']
        require(list(png_size(files,base+image))==shot['pixels'] and shot['pixels'][0]>=1920 and
                shot['pixels'][0]*3==shot['pixels'][1]*5 and shot['targets'] and shot['frame']==1 and
                (shot['hidden']>0)==bool(shot.get('cutaway'))==(code in ('SF-26','MCL40')),image)
        visible=m['sight']
        require(0<visible['visible']<=visible['probes'] and
                visible['visible']>=.12*visible['probes'],(code,'hidden subject'))
        if code=='MCL40':require(shot['hidden']==2 and shot['subject']=='Front wing hinge pin',image)
        require([t['group'] for t in m['tyres']]==[8,9,10,11],code)
        for t in m['tyres']:
            legend='280/705 R18' if t['group']<10 else '375/710 R18'
            require(t['legend']==legend and t['samples']>100 and t['glyphCount']==10 and
                    t['rootMM'][0]<=t['rootMM'][1]<0<t['crestMM'][0]<=t['crestMM'][1]<1,
                    code+' sidewall')
        require(r['optics']==shot and r['tread']==m['tyres'],code+' detail metadata')
        files.match('Track/STEP/'+code+'.step',cross[code]['step'])
        require(checks[code]['step']==cross[code]['step'] and checks[code]['pairs']==20,code)
        probes = sum(v['comparisons'] for v in cross[code]['surfaces'].values())
        require(checks[code]['curvatureProbes']==probes and probes>0,code)
        bilateral = cross[code]['bilateral']
        require({'Halo','Engine cowling','Survival cell and nose','Sidepod and radiator throat'}
                <=set(bilateral),code)
        require(all(0<=q['maxReflectedMM']<.001 and 0<=q['maxPlaneAngleDeg']<.001
                    and q['samples']>0 for q in bilateral.values()),code)
        mirror = dict(samples=sum(q['samples'] for q in bilateral.values()),
                      maxPositionMM=max(q['maxReflectedMM'] for q in bilateral.values()),
                      maxPlaneDeg=max(q['maxPlaneAngleDeg'] for q in bilateral.values()),
                      halo=bilateral['Halo'])
        require(checks[code]['bilateral']==r['mirror']==mirror,code)
        for name,value in r['files'].items():
            files.match(base+name, value)
        name = base+code
        report = files.data(name+'.json')
        require(report['code'] == code and report['count'] == r['measured']['count'], name)
        require(report['source']==checks[code]['whiteGeometry'] and report['count']==checks[code]['parts'],name)
        require(report['nonManifold'] == report['nonPositiveVolume'] == 0, name)
        require([p['frame'] for p in report['poses']] == [1,13,25], name)
        require(len(report['rearOpticFrameMargin'])==2 and min(report['rearOpticFrameMargin'])>.09,name)
        for p in report['poses']:
            require(p['widthMM'] <= 1900 and p['axleMM'] <= 3400 and
                    len(p['contacts']) == 4 and max(map(abs,p['contacts'])) <= 2e-6, name)
        w,h = png_size(files,name+'.png')
        require(w >= 2880 and abs(w/h-2.09)<.005, name)
        focus=[local[code][stage] for stage in ('prior','current')]
        require(r['sleeveExposed']==local[code]['sleeveExposed'], 'Stale suspension margins '+code)
        require(r['focusStudy']==[[s['depth'][4],s['upper']['meanPx'],s['halo']['meanPx'],
                    len(s['probes'])] for s in focus], 'Stale forebody metrics '+code)
        require(len(r['forms']) == 4 and files.size(name+'.blend')>1000000, name)
        require(0<=r['start']<10 and r['forms'][0]['rows'][r['start']]['label']==r['focus'], name)
        require(len({x['k'] for a in r['forms'][:2] for x in a['rows']})==20, name)
        for form,suffix in zip(r['forms'], plan.WHITE_SHEETS):
            require(len(form['rows'])==10 and form['w']*2*form['h']<=16000000, code)
            match = (form['w'], form['h'], form['rows'])
            require(match == same_view.setdefault(suffix,match), 'White plate mismatch '+code)
            key = code+suffix
            header = files.read(base+key,12)
            require(key == form['file'] and header[:4] == b'RIFF' and header[8:] == b'WEBP', key)
            cursor = 0
            for region in form['rows']:
                require(region['y'] == cursor and region['h']>0 and len(region['registration'])==64, key)
                cursor += region['h']
            require(cursor == form['h'], key)


def validate(files, *, sources_only=False, installed=False):
    cars = plan.cars_by_stem(files.data(ASSETS+'Atelier.json'))
    helmet = files.data(TOOLS+'track_helmet_sources.json')
    movies = any(name.startswith(STILLS) and name.endswith('-light.mp4') for name in files.names)
    expected = plan.source_names(cars, helmet, movies)
    expected.update(TOOLS+file for file in plan.SCRIPTS)
    expected.update({BASE+'Atelier.ibl', BASE+'Atelier.look', BASE+'Atelier.coat', 'Source/studio_small_03_1k.hdr'})
    if not sources_only:
        expected.update(plan.COMMANDS)
    if not (sources_only or installed):
        profiles = bool(files.names & plan.profile_names(cars))
        white = bool(files.names & plan.white_names(cars))
        expected.update(plan.output_names(cars, movies, profiles, white))
        expected.update({'Index.html', 'Paddock-Atelier.html'})
    missing = sorted(expected-files.names)
    require(not missing, 'Missing package files '+', '.join(missing[:6]))
    for name in sorted(files.names):
        constrained = (name.startswith((ROAD, ASSETS, 'Track/', TOOLS+'track_helmet_art/')) or
                       name.startswith(TOOLS) and name.endswith(('.json', '.png')))
        if constrained and name not in expected:
            require(plan.optional_output(name), 'Unlisted Track file '+name)
        if name != 'Paddock-Track.html' and name.endswith(('.json', '.csv', '.svg', '.md', '.html', '.js',
                                                          '.cjs', '.py', '.glsl', '.txt', '.cmd')):
            check_text(name, files.read(name))
    check_examples(files, cars)
    check_sources(files, cars, helmet, movies)
    references = livery_references(files, cars, helmet)
    if not sources_only:
        for name, template in plan.COMMANDS.items():
            content = files.read(name)
            require(content == plan.command_bytes(files.read(TOOLS+template)), 'Stale launcher '+name)
            require(b'\r\n' in content and b'\n' not in content.replace(b'\r\n', b''), 'Expected CRLF '+name)
        require(b'set "ATELIER_SERIES=track"' in files.read('Paddock-Track.cmd'), 'Incorrect Track launcher')
    if not (sources_only or installed):
        check_reports(files, cars, movies)
        if white:
            check_white(files, cars)
        check_gallery(files, cars, movies, references)
        check_alignment(files, cars)
        check_helmets(files, cars, helmet)
        check_viewer(files, cars)
    summary = 'Verified Track sources' if sources_only or installed else 'Verified Track release'
    if plan.PROFILE_REPORT in files.names:
        summary += ' including 11 Bahrain profiles'
    print(summary, 'with 11 cars, 110 mobile stills and', 11 if movies else 0, 'light passes', flush=True)


def verify_files(members, *, sources_only=False, installed=False):
    validate(Files(paths=members), sources_only=sources_only, installed=installed)


def verify_directory(root, installed=False):
    repo = root/'Source'
    members = {name: file for file, name in plan.sources(repo, repo/'Road')}
    # Verify this copy, even when the verifier itself belongs to a different checkout.
    for name in [*plan.COMMANDS, 'Source/studio_small_03_1k.hdr', BASE+'Atelier.ibl',
                 BASE+'Atelier.look', BASE+'Atelier.coat', BASE+'AtelierStills/front-stage.jpg',
                 BASE+'AtelierStills/hero-stage.jpg']:
        members[name] = plan.regular(root/name, root)
    for name in plan.SCRIPTS:
        members[TOOLS+name] = plan.regular(root/TOOLS/name, root)
    if not installed:
        cars = plan.cars_by_stem(json.loads(members[ASSETS+'Atelier.json'].read_bytes()))
        movies = any(key.endswith('-light.mp4') for key in members)
        for file, name in plan.outputs(root, cars, movies):
            members[name] = file
        for name in ('Index.html', 'Paddock-Atelier.html'):
            members[name] = plan.regular(root/name, root)
    verify_files(members, installed=installed)


def verify_archive(path):
    with path.open('rb') as stream:
        digest = road_assets.digest(stream)
    receipt = path.with_suffix(path.suffix+'.sha256').read_text(encoding='ascii').strip()
    require(receipt == digest+'  '+path.name, 'Archive SHA-256 mismatch')
    with ZipFile(path) as archive:
        infos = archive.infolist()
        names = {file.filename for file in infos}
        require(len(names) == len(infos) and 'SHA256SUMS.txt' in names, 'Duplicate or missing ZIP entries')
        for file in infos:
            plan.check_name(file.filename)
            require(not stat.S_ISLNK(file.external_attr >> 16) and file.file_size > 0,
                    'Invalid ZIP member '+file.filename)
        hashes = {}
        for row in archive.read('SHA256SUMS.txt').decode('utf-8').splitlines():
            value, name = row.split('  ', 1)
            require(re.fullmatch('[a-f0-9]{64}', value) and name not in hashes, 'Invalid SHA256SUMS.txt')
            hashes[name] = value
        require(set(hashes) == names-{'SHA256SUMS.txt'}, 'Unlisted or missing ZIP entries')
        for name, value in hashes.items():
            with archive.open(name) as stream:
                require(road_assets.digest(stream) == value, 'ZIP member digest mismatch '+name)
        validate(Files(archive=archive, sums=hashes))
        print(len(infos), 'ZIP entries checked, including CRC and SHA-256')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--installed', action='store_true', help='Check launchers and Source before rendering the gallery')
    options = parser.parse_args()
    if options.path.is_dir():
        verify_directory(options.path.resolve(), installed=options.installed)
    elif options.installed:
        parser.error('--installed needs an unpacked Grid folder')
    else:
        verify_archive(options.path)
