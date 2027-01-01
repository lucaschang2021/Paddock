"""Align the W17 side view on its hub centres with the Bahrain reference.

All three rows share one scale. The render is positioned with one similarity
transform (translation, uniform zoom and roll), never a local image warp.
The only temporary asset used by --trial is the current cropped Cycles frame.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ART = HERE.parents[1]/'Paddock/Resources/Track/Stills'
PHOTO = '5263f2d7c12a2e7e911727f67e7069e113230b958c24fb91105915cfaee2ef09'
HUBS = (complex(167.98, 200.27), complex(879.66, 194.7075))
MODEL = (complex(322, 650), complex(1424, 650))


def read(path):
    return json.loads(path.read_bytes())


def stamp(path):
    assert path.is_file() and not path.is_symlink()
    return sha256(path.read_bytes()).hexdigest()


def reference(root, code):
    # Only the real frame and hub measurements are taken from the elevation
    # study. That study's rendered frame predates the changes in this book.
    checks = root/'latest/checks'
    record = read(checks/(code+'-Elevation.json'))
    sources = record['sources']
    row = sources['photo']
    assert record['code'] == code and sources['calibration'] == stamp(checks/'WheelCamera.json')
    assert row['file'] in ('test-1.jpg', 'test-2.jpg')
    path = root/'shared/reference'/row['file']
    assert stamp(path) == row['sha256']
    w, h = row['frame']
    with Image.open(path) as im:
        assert im.size == (1200,1500) and w == im.width and h in (250,300)
    assert 0 <= row['offset'] <= 1500-h and row['offset'] % h == 0
    hubs = [complex(*row[key]) for key in ('rear', 'front')]
    if code == 'W17':
        assert tuple(hubs) == HUBS and row['offset'] == 300 and stamp(path) == PHOTO
    ratio = (hubs[1]-hubs[0])/(MODEL[1]-MODEL[0])
    offset = hubs[0]-MODEL[0]*ratio
    assert .59 < abs(ratio) < .66 and abs(ratio.imag) < .017
    assert all(abs(p*ratio+offset-hub)<1e-6 for p, hub in zip(MODEL, hubs))
    return path, dict(height=h, top=row['offset'], rear=row['rear'], front=row['front'],
                      matrix=[ratio.real,ratio.imag,offset.real,offset.imag])


def align(im):
    assert im.size == (1920, 1200)
    rotation = (MODEL[1]-MODEL[0])/(HUBS[1]-HUBS[0])
    offset = MODEL[0]-rotation*HUBS[0]
    a, b = rotation.real, rotation.imag
    for x, target in zip(HUBS, MODEL):
        assert abs(rotation*x+offset-target) < 1.e-6
    return im.transform((1200,300), Image.Transform.AFFINE,
                        (a,-b,offset.real,b,a,offset.imag), Image.Resampling.BICUBIC)


def current(root, width):
    if width:
        assert width % 16 == 0
        height = width*5//8
        im = Image.new('RGB', (width, height))
        area = Image.open(root/'latest/profile/Ink-W17-side.png').convert('RGB')
        assert abs(area.width-width*.952)<2 and abs(area.height-height*.376)<2
        im.paste(area,(int(.021*width),height-int(.689*height)))
        return im.resize((1920,1200), Image.Resampling.LANCZOS)
    path = ART/'W17-side.jpg'
    check = read(root/'latest/checks/W17-portable.json')
    assert stamp(path) == check[path.name]['mobile']
    return Image.open(path).convert('RGB')


def track_frames(root, real):
    """No 2D pose correction. Both Blender scenes shared the measured lens."""
    audit = root/'latest/audit'
    log = root/'latest/checks'
    base = root/'shared/v1_baseline/SideMarks'
    old = read(log/'W17-Elevation.json')
    final = read(log/'Matched-W17.json')
    assert old['rig'] == final['rig'] and old['rig']['width'] == 3600
    assert final['sources']['elevation'] == stamp(log/'W17-Elevation.json')
    assert old['sources']['current'] == final['sources']['baseline'] == stamp(base/'W17-Surface.blend')
    assert stamp(audit/old['file']) == old['sha256']
    assert stamp(audit/final['file']) == final['sha256']
    assert final['sources']['tool'] == stamp(Path(__file__).with_name('forebody_marks_camera.py'))
    scene = Path(read(base/'snapshot.json')['W17-Surface.blend']['path'])
    assert final['sources']['current'] == stamp(scene)
    x, y, w, h = old['cells'][2]
    assert (w, h) == (3600, 900)
    with Image.open(audit/old['file']) as sheet, Image.open(audit/final['file']) as current:
        assert current.size == (w, h)
        frames = sheet.crop((x, y, x+w, y+h)), current
        return (real, *(f.convert('RGB').resize(real.size, Image.Resampling.LANCZOS) for f in frames))


def board(root, width, matched=False):
    base = root/'shared/v1_baseline/SideMarks'
    prior = base/'W17-side.jpg'
    assert stamp(prior) == read(base/'snapshot.json')[prior.name]['sha256']
    ref, _ = reference(root, 'W17')
    with Image.open(ref) as atlas:
        assert atlas.size == (1200,1500)
        real = atlas.crop((0,300,1200,600)).convert('RGB')
    frames = track_frames(root, real) if matched else (real, align(Image.open(prior).convert('RGB')), align(current(root,width)))
    im = Image.new('RGB', (1280,1080), '#111416')
    draw = ImageDraw.Draw(im)
    win = Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'

    def label(x, y, text, size, colour, bold=False, anchor='la'):
        font = ImageFont.truetype(str(win/('msyhbd.ttc' if bold else 'msyh.ttc')), size)
        draw.text((x,y), text, font=font, fill=colour, anchor=anchor)

    label(40,18,'W17   /   奔驰侧面涂装' + ('　·　实拍机位' if matched else '　·　应用正侧'),30,'#f5f6f5',True)
    label(1240,32,'PADDOCK     /     2026',16,'#61dccc',True,'ra')
    boxes = ['巴林测试实拍','调整前模型','调整后模型' + ('  ·  试样' if width else '')]
    for i, (row, title) in enumerate(zip(frames, boxes)):
        top = 75 + 316*i
        draw.line((40,top,1240,top), fill='#3b4445')
        label(40,top+9,'0'+str(i+1),16,'#6aded1',True)
        label(81,top+7,title,18,'#eff3f2',True)
        im.paste(row.crop((0,13,1200,282)), (40,top+40))
        for hub in HUBS:
            x = round(hub.real)+40
            draw.line((x,top+303,x,top+309), fill='#61dccc', width=2)
    line = ('按巴林实拍的前后轮心标定，偏离正侧约 9.4°。两版模型共用相机、快门与灯光。保留比赛版 63 号。'
            if matched else '以两轮轮心对齐。正侧模型与实拍方向相差约 9.4°，判断标志位置请参看赛道机位。')
    label(40,1031,line,16,'#b4bfbe')
    return im


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--trial',type=int,default=0)
    parser.add_argument('--track', action='store_true')
    args = parser.parse_args()
    assert not (args.track and args.trial)
    root = args.root.resolve(strict=True)
    directory = root/'latest/audit'
    assert __debug__ and root.name == 'paddock_atelier' and directory.resolve(strict=True)==directory
    path = directory/('W17-Track.jpg' if args.track else 'W17-Register.jpg')
    frame = board(root,args.trial,args.track)
    pending = path.with_suffix('.pending')
    assert not path.is_symlink() and not pending.is_symlink()
    with pending.open('xb') as f:
        frame.save(f,'JPEG', quality=96, subsampling=0, optimize=True)
    with Image.open(pending) as saved:
        assert saved.size == frame.size
        saved.verify()
    pending.replace(path)
    print(path, stamp(path)[:12])


if __name__ == '__main__':
    main()
