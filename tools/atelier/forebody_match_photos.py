"""Make small lossless camera guides in memory from local, registered photographs.

This is the Pillow side of the Blender inspection book. None of the photographs
or scene guides enters the mobile app or the repository.
"""
import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

from PIL import Image
from forebody_photo_marks import MARKS


OPTION = {'FW48': 'Outrigger', 'VCARB-03': 'Casings'}
TITLES = {
    'A': '鼻尖与翼座', 'B': '鼻根与前轮', 'C': 'Halo 正侧',
    'D': '车顶主机位', 'E': '鼻锥第二机位', 'F': 'Halo 第二机位', 'G': '车顶第二机位',
    'H': '选装正面', 'I': '选装斜侧', 'J': '选装正侧',
    'K': '进气口包覆 · 侧照', 'L': '进气口包覆 · 赛道',
    'M': '支座通道 · 原件', 'N': '支座通道 · 内壁试件',
    'O': '左肩字标 · 黄机身', 'P': '右肩字标 · 黑机身'
}


def load(path):
    return json.loads(path.read_bytes())


def signs(path):
    with path.open('rb') as fp:
        return sha256(fp.read()).hexdigest()


def plates(work, code, pixels=True):
    study = work / 'checks'
    ref = work.parent / 'shared/reference'
    base = load(study / (code + '-Elevation.json'))
    crops = load(study / (code + '-Surface.json'))['crops']
    perspective = load(study / (code + '-RoofStudy.json'))
    alternative = load(study/'Secondary.json')['cars'][code]
    assert base['sources']['current'] == perspective['sources']['current']
    assert base['sources']['quality'] == perspective['sources']['quality'] == 'print'
    photos = {}
    records = {}
    def add(key, rig, src, original, desired, shade=None):
        x, y, x1, y1 = map(int, desired)
        file = src['file']
        path = ref/file
        assert ref in path.parents and path.resolve() == path and '..' not in Path(file).parts
        if file not in photos:
            assert signs(path) == src['sha256']
            photos[file] = Image.open(path).convert('RGB')
        picture = photos[file]
        assert 0 <= x < x1 <= picture.width and 0 <= y < y1 <= picture.height, (file, desired)
        w, h = x1-x, y1-y
        assert w >= 120 and h >= 72 and key not in records
        assert all(a == int(a) for a in original)
        u,v,r,b = map(int, original)
        assert (r-u)*rig['height'] == (b-v)*rig['width']
        data = dict(photo=file, sha=src['sha256'], rect=[x,y,x1,y1], size=[w,h],
                    origin=[u,v,r,b], rig={k:rig[k] for k in (
                        'camera','lens','sensor','type','span','shift','view','look',
                        'world','exposure','width','height','samples','seed')},
                    title=TITLES[key], shade=shade)
        if 'bounce' in rig:
            data['rig']['bounce'] = rig['bounce']
        if pixels:
            crop = picture.crop((x,y,x1,y1))
            stream = BytesIO()
            crop.save(stream, format='PNG', compress_level=3)
            raw = stream.getvalue()
            assert Image.open(BytesIO(raw)).tobytes() == crop.tobytes()
            data['png'] = sha256(raw).hexdigest()
            data['bytes'] = base64.b64encode(raw).decode('ascii')
        records[key] = data

    shot = base['sources']['photo']
    w, h = shot['frame']
    y = shot['offset']
    for key, j in zip('ABC', [3,6,9]):
        c = crops[j]
        assert c['column'] == 0 and c['row'] == j//3 and c['size'] == [w,h]
        u,v,r,b = map(round, c['box'])
        add(key, base['rig'], shot, [0,y,w,y+h], [u,v+y,r,b+y])
    if code == 'FW48':
        # Two independent crops. Coordinates are original photo pixels.
        assert (w,h) == (1200,250)
        collar = [416,y+15,608,y+111]
    for key, view, index in [('D','Primary',0),('G','Alternate',1)]:
        shot = perspective['shots'][view]
        src = shot['setup']
        rect = src['rect']
        if index:
            assert src['file'] == alternative['file'] and src['sha256'] == alternative['sha256']
            scale = alternative['size'][0]/alternative['width']
            for k, part in [('E','nose'),('F','halo')]:
                u,v,w,h = alternative[part]['box']
                window = [round(x*scale) for x in (u,v,u+w,v+h)]
                add(k,shot['rig'],src,rect,window,MARKS[code][index][-1])
        add(key,shot['rig'],src,rect,rect,MARKS[code][index][-1])
    if code in OPTION:
        tag = OPTION[code]
        option = load(study/(code+'-'+tag+'Study.json'))
        assert option['sources']['parent'] == base['sources']['current']
        assert option['sources']['quality'] == 'print'
        for key, scene in [('H','Primary'),('I','Alternate'),('J','Side')]:
            if key == 'J' and code != 'VCARB-03':
                continue
            shot = option['shots'][scene]
            src = shot['setup']
            rect = src['rect']
            add(key,shot['rig'],src,rect,rect,int(code == 'FW48' and key == 'H'))
    if code == 'FW48':
        shot = base['sources']['photo']
        add('K',base['rig'],shot,[0,y,1200,y+250],collar,MARKS[code][0][-1])
        shot = option['shots']['Alternate']
        src = shot['setup']
        assert src['rect'] == [1720,310,2200,630]
        add('L',shot['rig'],src,src['rect'],[1857,405,2167,575],0)
    if code == 'SF-26':
        setup = load(study/'SF-26-VanesStudy.json')
        assert setup['sources']['quality'] == 'print'
        for key, shot, bounds in [('O','Primary',[1855,265,2115,455]),
                                  ('P','Reverse',[975,12,1385,312])]:
            row = setup['shots'][shot]
            src = row['setup']
            add(key,row['rig'],src,src['rect'],bounds,int(key == 'O'))
    if code!='VCARB-03':
        marks = load(work/'checks'/'WheelTrace.json')['cars'][code]
        entry = load(work/'checks'/(code+'-Elevation.json'))['sources']['photo']
        assert marks['offset']==entry['offset']==y and marks['file']==entry['file']
        cx,cy = {
            'W17':(509,104),'SF-26':(524,91),'MCL40':(509,92),'RB22':(531,102),
            'AMR26':(514,81),'A526':(502,81),'FW48':(524,75),'VF-26':(517,96),
            'R26':(505,78),'MAC-26':(506,77)
        }[code]
        bounds=[cx-60,y+cy-49,cx+60,y+cy+31]
        ew,eh=entry['frame']
        assert ew==1200 and bounds[3]<=y+eh
        for key in 'MN':
            add(key,base['rig'],entry,[0,y,ew,y+eh],bounds,MARKS[code][0][-1])
    return records


if __name__ == '__main__':
    assert __debug__
    folder = Path(sys.argv[1]).resolve()
    cards = {c:plates(folder, c) for c in sys.argv[2:]}
    sys.stdout.buffer.write(json.dumps(cards, separators=(',', ':'), allow_nan=False).encode())
