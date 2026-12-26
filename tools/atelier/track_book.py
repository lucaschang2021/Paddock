"""Build a local-first, static index for the Track collection.

    python tools/atelier/track_book.py /path/to/Track
    python tools/atelier/track_book.py /path/to/Track --strict

Missing files are indicated in partial builds. A strict build requires all
stills, scene files, proofs, model files and launch links. No network access,
CAD stack, browser, image conversion or rendering is needed.
"""
from argparse import ArgumentParser
from datetime import date
import json
from pathlib import Path
import re
import struct
from urllib.parse import urlsplit

from colourways import colours
from grid import GRID
from track_setup import COLOURS, LIVERIES

HERE = Path(__file__).resolve().parent
VIEWS = {
    'hero': '全车', 'front': '正面', 'cockpit': '座舱', 'feature': '特写',
    'side': '侧视', 'angle': '赛道', 'mix1': '配色一', 'mix2': '配色二', 'mix3': '配色三',
}
FINISH = ('高光清漆', '丝缎哑光', '金属银粉', '珍珠釉', '双色变色漆', '液态铬')
PLATES = ('https://livedoor.blogimg.jp/f1newsjp/imgs/9/e/9e6a5aee.jpg',
          'https://livedoor.blogimg.jp/f1newsjp/imgs/c/a/cace3b64.jpg')
SLUGS = {'redbull': 'red-bull-racing', 'aston_martin': 'aston-martin', 'rb': 'racing-bulls'}
# The reference number identifies the car in oblique.json, not the model.
ENTRIES = {
    'mercedes': ('梅赛德斯', '63', '银色鼻锥两侧留出细窄的青绿色边线。侧箱上的银色斜纹向车尾收窄，与黑色引擎盖上的星徽相接。'),
    'ferrari': ('法拉利', '44', '白色从进气口绕向座舱，顺着红色侧箱收成一条细线。侧视能看清白肩、盾徽和车号的位置。'),
    'mclaren': ('迈凯伦', '81', '木瓜橙从车鼻延伸到座舱，黑色侧箱把前后两块橙色分开。轮圈内侧有一圈彩色渐变。'),
    'redbull': ('红牛', '3', '金属蓝底色在弧形侧箱上明暗分明。黄色鼻尖呼应进气口，红色跃牛横跨引擎盖。'),
    'aston_martin': ('阿斯顿·马丁', '14', '荧光黄细线沿深绿色车身折向侧箱下沿，把进气口下方的凹面勾勒出来。'),
    'alpine': ('阿尔派', '10', '粉色从车鼻穿过座舱保护架，在两侧轮圈上再次出现。俯视时可以看到蓝色侧箱肩部的弧度。'),
    'williams': ('威廉姆斯', '55', '车顶进气口前缘采用铜色，侧箱下部是一块白色楔形。两者之间，深蓝逐渐过渡到亮蓝。'),
    'rb': ('小红牛', '30', '白色车身在侧箱中部切入靛蓝色。引擎盖上的跃牛朝向座舱，黄色进气口与鼻尖相互呼应。'),
    'haas': ('哈斯', '51', '白色侧箱上的黑色字标顺着车身向上倾斜，红黑斜纹沿着进气口上方延伸至尾部。'),
    'audi': ('奥迪', '5', '钛银色车鼻与黑色上盖交接，侧箱后段露出一块亮红色。前后视角能看清不同位置的四环。'),
    'cadillac': ('凯迪拉克', '11', '左右车身采用相反的黑白配色。两种颜色在座舱保护架中央相遇，向后延伸成细窄的扇形纹。'),
}
EVENTS = {
    'F1_Grand_Prix_Of_Japan___Practice': '日本站练习赛',
    'F1_Grand_Prix_Of_Japan___Qualifying': '日本站排位赛',
    'F1_Grand_Prix_Of_Japan': '日本站',
    'F1_Grand_Prix_Of_Australia': '澳大利亚站',
    'F1_Grand_Prix_Of_China___Sprint__Qualifying': '中国站冲刺排位赛',
    'F1_Grand_Prix_of_Brazil___Qualifying': '巴西站排位赛',
    'Formula_1_Testing_in_Bahrain___Day_1': '巴林测试第一天',
    'Formula_1_Testing_in_Bahrain___Day_3': '巴林测试第三天',
}
# Short, shot-specific pointers. Photo captions and credits stay with the links.
DETAILS = {
    'mercedes': '看前翼眼纹、车鼻两侧的青绿线和进气口边缘的反光。',
    'ferrari': '从车尾能看到蓝底 IBM 字标，车身白色区域另有 HP 标记。',
    'mclaren': '画面中间橙色的车是 1 号。留意尾翼黑色方块和保护架中央的 Mastercard。',
    'redbull': '侧箱上方的亮蓝区域有一层细小的斜纹，光线掠过时尤其明显。',
    'aston_martin': '红蓝双色的 Valvoline 图案位于车鼻前端，旁边是荧光黄细线。',
    'alpine': '俯视能看清 43 号下方的 BWT 水滴标和粉色车鼻的分界。',
    'williams': '从车后看尾翼上的 BARCLAYS 字标，以及深蓝与亮蓝的分界。',
    'rb': '从 41 号向鼻尖看，可以核对字标次序、黄白分色和前翼红字。',
    'haas': '留意侧箱黑色 HAAS 的倾角，以及前方白底黑字的 FIX 标记。',
    'audi': '画面下方银色的车是 27 号。放大看前翼银底上的黑色字标和进气口红线。',
    'cadillac': '这一侧是白色车身，能看到轮盖的白环和侧箱上斜排的 TWG。',
}


def same_number(row, car, number):
    if (row['id'], row['code'], row['number']) != (car.id, car.code, number):
        raise ValueError(f'Incorrect livery reference for {car.code} #{number}')
    if date.fromisoformat(row['date']).year != 2026 or not all(
            row[k].strip() for k in ('event', 'driver', 'driverZh', 'credit')):
        raise ValueError(f'Incomplete livery reference for {car.code}')
    for field, prefix in {
        'image': 'https://media.formula1.com/image/upload/',
        'source': 'https://www.formula1.com/en/latest/article/',
        'driverUrl': 'https://www.formula1.com/en/drivers/',
        'numberUrl': 'https://www.formula1.com/en/results/2026/races/',
    }.items():
        if not remote(row[field]) or not row[field].startswith(prefix):
            raise ValueError(f'Unexpected {field} for {car.code}')
    if '/trackside-images/2026/' not in row['image']:
        raise ValueError(f'Unexpected year for {car.code}')
    return dict(row, detail=DETAILS[car.id])


# Labels only. The actual list and original URLs are taken from the print report.
MARKS = {
    'fia': 'FIA', 'nmc2': 'NMC²',
    '00': 'Peroni 0.0', 'azzurro': 'Peroni 0.0', 'nastro': 'Peroni 0.0', 'peroni': 'Peroni 0.0',
    'alpineword': 'Alpine 字标', 'amd': 'AMD', 'amg': 'AMG', 'aston': 'Aston Martin 字标',
    'atlword': 'Atlassian', 'att': 'AT&T', 'benz': 'Mercedes-Benz', 'bingx': 'BingX',
    'bny': 'BNY', 'boss': 'BOSS', 'bp': 'bp', 'bull': 'Red Bull', 'bwt': 'BWT',
    'bwtfull': 'BWT', 'cadscript': 'Cadillac 手写标', 'cadword': 'Cadillac 字标', 'cashapp': 'Cash App',
    'cato': 'Cato Networks', 'ceva': 'CEVA Logistics', 'core': 'Core Scientific',
    'coreweave': 'CoreWeave', 'coreweaveicon': 'CoreWeave', 'crowdstrike': 'CrowdStrike',
    'dewalt': 'DEWALT', 'dpworld': 'DP World', 'dxc': 'DXC', 'elevenlabs': 'ElevenLabs',
    'eni': 'eni', 'eniicon': 'eni', 'estrella': 'Estrella Galicia', 'fix': 'Fix Network',
    'fordblue': 'Ford', 'fordfull': 'Ford Racing', 'g42': 'G42', 'geminiword': 'Gemini',
    'gr': 'GR', 'greenetweed': 'Greene Tweed', 'h': 'Haas', 'haastooling': 'HaasTooling',
    'hahnair': 'Hahnair', 'hardrock': 'Hard Rock', 'hondaicon': 'Honda', 'hp': 'HP',
    'hugo': 'HUGO', 'ibm': 'IBM', 'ifs': 'IFS', 'indramind': 'IndraMind', 'ineos': 'INEOS',
    'iwc': 'IWC', 'jaaq': 'JAAQ', 'jackpot': 'Jackpot City', 'komatsu': 'Komatsu',
    'maaden': 'Ma’aden', 'maadenicon': 'Ma’aden', 'mclaren': 'McLaren', 'mobil1': 'Mobil 1',
    'pegasus': 'Mobil · Pegasus',
    'ms': 'Microsoft', 'msc': 'MSC', 'netapp': 'NetApp', 'nexgenlogo': 'NexGen',
    'nexgenword': 'NexGen', 'ninjaone': 'NinjaOne', 'okx': 'OKX', 'oneflight': 'ONEflight',
    'orion': 'Orion180', 'password': '1Password', 'petronas': 'PETRONAS',
    'petronastext': 'PETRONAS 字标', 'player': 'Player 0.0', 'playngocolour': 'Play’n GO',
    'primax': 'PETRONAS PRIMAX', 'puma': 'PUMA', 'pzero': 'P ZERO', 'qatar': 'Qatar Airways',
    'raybanplain': 'Ray-Ban', 'rb': 'Racing Bulls', 'redbull': 'Red Bull 车队标', 'redpair': 'Red Bull',
    'redplain': 'Red Bull', 'richardmille': 'Richard Mille', 'rings': 'Audi', 'sap': 'SAP',
    'servicenow': 'ServiceNow', 'shield': 'Ferrari', 'speedmark': 'McLaren Speedmark',
    'syntium': 'PETRONAS Syntium', 'teamviewer': 'TeamViewer', 'tgr': 'Toyota Gazoo Racing',
    'tommy': 'Tommy Hilfiger', 'trakracer': 'Trak Racer', 'tudor': 'TUDOR', 'twg': 'TWG',
    'uc': 'UniCredit', 'ucm': 'UChicago Medicine', 'unicredit': 'UniCredit', 'velo': 'VELO',
    'valvolineicon': 'Valvoline', 'visit': 'Visit Qatar', 'vpower': 'Shell V-Power',
    'w': 'Williams', 'whoop': 'WHOOP', 'wilkinson': 'Wilkinson Sword', 'wings': 'Aston Martin',
    'mbword': 'Mercedes-Benz 字标', 'bonvoy': 'Marriott Bonvoy', 'damac': 'DAMAC',
    'coinpayments': 'CoinPayments', 'ruckus': 'RUCKUS', 'moser': 'H. Moser & Cie.',
    'xmtrading': 'XMTrading', 'zcg': 'ZCG', 'zyn': 'ZYN',
}


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def remote(url):
    info = urlsplit(url)
    return (info.scheme == 'https' and bool(info.hostname) and not info.username
            and not info.password and not re.search(r'[\x00-\x1f\\]', url))


# Separate test-day transfer stock. The base GLB does not bake these marks.
SESSION_PRINTS = {
    'haas': ('Mphasis · 前翼内侧', 'https://www.haasf1team.com/partners/mphasis'),
    'aston_martin': ('CELSIUS · 测试日轮圈', 'https://commons.wikimedia.org/wiki/File:Celsius_Energy_Drink_logo.png'),
}


def credits(report, key, missing):
    listed = report.get('vehicles', {}).get(key, [])
    urls = {}
    if not listed:
        missing.append(f'Checks/Impressions.json, {key}')
    for slug in listed:
        source = report.get('artwork', {}).get(slug, {}).get('url', '')
        if not remote(source):
            missing.append(f'Checks/Impressions.json, {key}/{slug}')
            continue
        urls.setdefault(source, set()).add(MARKS.get(slug, slug.capitalize()))
    if key in SESSION_PRINTS:
        label, address = SESSION_PRINTS[key]
        if not remote(address):
            raise ValueError('Missing source for '+label)
        urls.setdefault(address, set()).add(label)
    return sorted([dict(url=url, name=' · '.join(sorted(names)),
                        site=urlsplit(url).hostname.removeprefix('www.'))
                   for url, names in urls.items()], key=lambda x: x['name'].lower())


def build(folder, strict=False):
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise ValueError(f'Missing Track directory: {folder}')
    missing = []

    def asset(name, *, optional=False, ratio=None, size=None):
        path = folder/name
        if not path.is_file() or not path.stat().st_size:
            if not optional:
                missing.append(name)
            return None
        if ratio or size:
            with path.open('rb') as stream:
                header = stream.read(24)
            if len(header) != 24 or header[:8] != b'\x89PNG\r\n\x1a\n' or header[12:16] != b'IHDR':
                raise ValueError(f'Invalid PNG header: {name}')
            width, height = struct.unpack('>II', header[16:])
            if (not (width and height) or (ratio and abs(width/height-ratio) > .005)
                    or (size and (width, height) != size)):
                raise ValueError(f'Unexpected frame {width} x {height}: {name}')
        return name

    source = read(HERE/'bahrain.json')
    plates = {row['id']: row for row in source['studies']}
    angles = {row['id']: row for row in read(HERE/'oblique.json')}
    livery_refs = read(HERE/'same_number.json')
    if (len(GRID) != 11 or any(set(table) != set(ENTRIES)
                               for table in (plates, angles, livery_refs, DETAILS))):
        raise ValueError('Survey roster mismatch')
    if not remote(source['source']) or not remote(source['second']):
        raise ValueError('Unexpected reference address')
    # Keep the actual filename case when the collection moves to a case-sensitive volume.
    proof_folder = folder/'Checks/Proofs'
    files = {}
    if proof_folder.is_dir():
        for image in proof_folder.iterdir():
            if image.is_file() and image.suffix.lower() == '.png':
                if image.name.lower() in files:
                    raise ValueError(f'Ambiguous proof filename: {image.name}')
                files[image.name.lower()] = image.name
    # This set uses the calibrated Bahrain camera, apart from the nine Studio views.
    # Do not silently publish a mixture of calibrated views and studio fallbacks.
    profiles = 'Checks/Profiles.json'
    profile_dir = folder/'Profiles'
    has_profiles = (folder/profiles).exists() or (profile_dir.is_dir() and any(
        f.suffix.lower() in {'.png', '.blend', '.json'} for f in profile_dir.iterdir()))
    if has_profiles:
        required = [profiles] + [
            'Profiles/'+c.code.replace(' ', '-')+suffix
            for c in GRID for suffix in ('.png', '.blend', '.json')]
        unavailable = [name for name in required if not asset(name, optional=True)]
        if unavailable:
            raise ValueError('Incomplete calibrated profile set: '+', '.join(unavailable[:10]))
        for name in required:
            if name.endswith('.json') and not isinstance(read(folder/name), (dict, list)):
                raise ValueError(f'Invalid profile metadata: {name}')
    report_file = folder/'Checks/Impressions.json'
    report = read(report_file) if report_file.exists() else {}
    cars = []
    for car in GRID:
        key = car.id
        stem = car.code.replace(' ', '-')
        if not re.fullmatch('[a-zA-Z0-9-]+', stem):
            raise ValueError(f'Invalid filename stem {stem}')
        number, livery = LIVERIES[key]
        reference = same_number(livery_refs[key], car, number)
        base, second, trim, finish, _ = COLOURS[key]
        title, ref_number, note = ENTRIES[key]
        paints = [dict(name=livery, color=base, accent=trim, dark=second, type=FINISH[finish])]
        for mix in colours(key)['mixes']:
            paints.append(dict(name=mix['name'], color=mix['color'], type=FINISH[mix['recipe']]))
        row = plates[key]
        profile = None
        if has_profiles:
            size = (3600, 900 if row['plate'] == 1 else 750)
            if tuple(3*v for v in row['frame']) != size:
                raise ValueError(f'Unexpected plate dimensions for {key}')
            prefix = 'Profiles/'+stem
            profile = dict(png=asset(prefix+'.png', size=size), blend=prefix+'.blend',
                           json=prefix+'.json', width=size[0], height=size[1])
        trial = files.get(f'{stem}-side-02.png'.lower())
        side_proof = asset('Checks/Proofs/'+trial, size=(1056, 660)) if trial else None
        shot = angles[key]['url']
        if not remote(shot) or urlsplit(shot).hostname != 'media.formula1.com':
            raise ValueError(f'Unexpected photograph address for {key}')
        photo = dict(angle=shot, angleNo=ref_number, event=EVENTS[shot.split('/')[-2]],
                     plate=row['plate'], row=row['row'], frame=row['frame'],
                     side=PLATES[row['plate']-1],
                     official='https://www.formula1.com/en/teams/'+SLUGS.get(key, key))
        scenes = {}
        for view, label in VIEWS.items():
            prefix = f'Studio/{stem}-{view}'
            proof, extras = None, []
            if view == 'angle' or (stem == 'W17' and view in ('front', 'cockpit')):
                proof = asset(f'Checks/Proofs/{stem}-{view}-01.png')
                for run in ((2, 3) if view == 'angle' else (7, 8, 9, 10)):
                    filename = files.get(f'{stem}-{view}-{run:02d}.png'.lower())
                    if filename and asset('Checks/Proofs/'+filename, optional=True):
                        extras.append(dict(run=run, png='Checks/Proofs/'+filename))
            mix = int(view[-1]) if view.startswith('mix') else 0
            scenes[view] = dict(label=paints[mix]['name'] if mix else label, mix=mix,
                                png=asset(prefix+'.png', ratio=16/9 if view == 'angle' else 1.6),
                                blend=asset(prefix+'.blend'), proof=proof, extras=extras)
        movie = asset('Sweeps/'+stem+'.mp4', optional=True)
        cars.append(dict(id=key, code=car.code, team=car.team, title=title, number=number,
                         note=note, paints=paints, scenes=scenes, ref=photo, sameNumber=reference,
                         profile=profile, sideProof=side_proof, marks=credits(report, key, missing),
                         step=asset('STEP/'+stem+'.step'), glb=asset('GLB/'+stem+'.glb'),
                         video=movie, sweep=asset('Sweeps/'+stem+'.blend', optional=True)))
    if len({p['name'] for c in cars for p in c['paints'][1:]}) != 33:
        raise ValueError('Expected three distinct special finishes on each car')
    catalog = dict(cars=cars, views=list(VIEWS), journal=source['source'], f1=source['second'],
                   profiles=profiles if has_profiles else None,
                   alignment=asset('Alignment.html'), review=asset('Review.html') if (folder/'Review.html').is_file() else None,
                   structure=asset('Structure.html'), sections=asset('Sections.html'), longitudinal=asset('Longitudinal.html'),
                   bahrain=asset('R26-Bahrain.html'),vents=asset('AMR26-Vents.html'),
                   gallery=asset('../Index.html'),
                   viewer=asset('../Paddock-Track.html'), launcher=asset('../Paddock-Track.cmd'))
    if missing and strict:
        raise ValueError(f'{len(missing)} missing assets or credits: '+', '.join(missing[:15]))
    template = (HERE/'track_book.html').read_text(encoding='utf8')
    if template.count('__TRACK_BOOK__') != 1:
        raise ValueError('Invalid gallery template')
    payload = json.dumps(catalog, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    output = folder/'Track.html'
    output.write_text(template.replace('__TRACK_BOOK__', payload.replace('<', r'\u003c')),
                      encoding='utf8', newline='\n')
    counts = {name: sum(bool(scene[name]) for c in cars for scene in c['scenes'].values())
              for name in ('png', 'blend', 'proof')}
    extra_count = sum(len(s['extras']) for c in cars for s in c['scenes'].values())
    print(f'{output}: 11 cars, {counts["png"]} images, {counts["blend"]} scenes, '
          f'{counts["proof"]} pairs, {extra_count} additional trials, '
          f'{sum(bool(c["profile"]) for c in cars)} profiles, '
          f'{sum(bool(c["sideProof"]) for c in cars)} studio side trials, '
          f'{sum(bool(c["video"]) for c in cars)} sweeps')
    if missing:
        print(f'Partial build. {len(missing)} assets or credits pending. Rebuild after export.')
    return output


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('directory', type=Path, help='Track directory')
    cli.add_argument('--strict', action='store_true', help='require a complete offline package')
    args = cli.parse_args()
    build(args.directory, args.strict)
