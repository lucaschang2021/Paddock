"""Register the two A526 nose studies and archive just the finished comparison."""
import json
import os
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

from forebody_joint_plate import get, sha, style, publish, write_json, remove_sources, INK, GREY, LIGHT, SWATCH


def compose(root, work, data):
    title = 'A526-SolarStudy'
    profile = work/'profile'
    study, dest = work/'checks', work/'audit'
    source, shots = data['sources'], data['shots']
    out, note = dest/(title+'.webp'), study/(title+'.json')
    assert out.exists() == note.exists()
    old = get(note)['sha256'] if note.exists() else None
    sun = get(study/'A526-Solar.json')
    deck = get(root/'Checks/A526-Surface.json')
    previous = get(study/'A526-StudsStudy.json')
    assert sha(study/'A526-Solar.json') == source['direction']
    assert sha(study/'A526-StudsStudy.json') == source['print']
    assert source['writer'] == sha(Path(__file__))
    assert source['parent'] == deck['studs']['parent'] and source['current'] == deck['sha256']
    assert source['current'] == sha(root/deck['file']) == previous['sources']['current']
    assert previous['sha256'] == sha(dest/previous['file'])
    photograph = work.parent/'shared/reference'/sun['origin']
    assert sha(photograph) == sun['photograph']
    photo = Image.open(photograph).convert('RGB')
    cells, frames, notes = {}, {}, {}
    changes = {}
    assert set(shots) == {'High','Wide'}
    pad, gap, w = 54, 18, 1352
    h = w//2
    sheet = Image.new('RGB', (3*w+2*gap+2*pad, 2*h+1076), INK)
    draw = ImageDraw.Draw(sheet)

    def label(x, y, s, size, colour=GREY, weight='regular'):
        font = style(size, weight)
        assert x + draw.textlength(s, font=font) <= sheet.width-pad
        draw.text((x,y), s, fill=colour, font=font)

    def put(i, y, image, name, width=w, height=h):
        x = pad+i*(w+gap)
        cells[name] = [x, y, width, height]
        shot = image.resize((width,height), Image.Resampling.LANCZOS)
        sheet.paste(shot, (x,y))
        return shot

    accent = SWATCH['A526']
    label(pad,32,'A526   /   巴林日照下的鼻锥与翼座',55,LIGHT,'bold')
    label(2400,59,'两版均使用同一组车轮标定、太阳方向、曝光和焦距。',32)
    for i, text in enumerate(['巴林实拍','锁座及表面修订前','锁座及表面修订后']):
        label(pad+i*(w+gap),143,text,35,accent if i == 2 else LIGHT,'bold')
    y = 216
    for key in ('Wide','High'):
        shot = shots[key]
        assert shot['setup']['sha256'] == sun['photograph']
        assert shot['rig']['shutter'] == shots['Wide']['rig']['shutter']
        assert shot['rig']['raceTrack'] == shots['Wide']['rig']['raceTrack']
        put(0,y,photo.crop(shot['setup']['rect']),key+'Photo')
        saves = []
        for side, info in enumerate(shot['frames']):
            frame = profile/f'Sun-{key}-{side}.png'
            rec = frame.with_suffix('.json')
            assert info == dict(file=frame.name, sha256=sha(frame), receipt=sha(rec))
            assert get(rec) == dict(hash=info['sha256'], args=dict(
                source=source, light=shot['rig'], side=side, shot=key))
            frames[frame.name], notes[rec] = info['sha256'], info['receipt']
            with Image.open(frame) as im:
                assert im.size == (shot['rig']['width'],shot['rig']['height'])
                saves.append(np.asarray(put(side+1,y,im.convert('RGB'),key+str(side)), dtype=np.int16))
        delta = np.abs(saves[1] - saves[0]).max(axis=2)
        changes[key] = int((delta > 10).sum())
        assert changes[key] > 70
        y += h+gap

    # These extractions show only the current shape, at the same projected
    # coordinates. Compare a surface region under the two lighting setups.
    assert shots['High']['setup']['rect'] == previous['shots']['High']['setup']['rect']
    with Image.open(dest/previous['file']) as base:
        x0,y0,bw,bh = previous['cells']['High1']
        oldlight = base.crop((x0,y0,x0+bw,y0+bh)).convert('RGB').resize((w,h),Image.Resampling.LANCZOS)
    x0,y0,_,_ = cells['High1']
    sunlight = sheet.crop((x0,y0,x0+w,y0+h))
    x0,y0,_,_ = cells['HighPhoto']
    real = sheet.crop((x0,y0,x0+w,y0+h))
    y += 20
    label(pad,y,'固定新版鼻锥曲面与漆面，比较反射与投影',35,LIGHT,'bold')
    y += 70
    for i, (text, pic, tag) in enumerate([
            ('实拍','real','SunRef'),('原有维修区光源','old','SunPit'),('赛道日照估计','fitted','SunNow')]):
        obj = dict(real=real,old=oldlight,fitted=sunlight)[pic]
        label(pad+i*(w+gap),y,text,31,accent if i == 2 else GREY)
        put(i,y+61,obj.crop((226,158,1285,536)),tag,w,483)
    y += 583
    val = sun['samples']
    label(pad,y,'拟合太阳仰角 %.1f°。前翼、后轮和底板提供拟合样本。另两区未参与求解，阴影交并比分别为 %.1f%% 和 %.1f%%。' %
          (sun['elevation'],100*val['tip']['iou'],100*val['deck']['iou']),30,LIGHT)
    label(pad,y+61,'保留轮心定位。试车轮圈、标线与路面仅用于日照对照。光强、反射与 1/1000 秒快门均为估计值。',28)
    assert y+100 < sheet.height
    item = dict(code='A526', file=out.name, sources=source, shots=shots, cells=cells,
                dimensions=list(sheet.size), changedPixels10=changes, sha256=publish(out,sheet,old))
    write_json(note,item)
    assert sha(out) == get(note)['sha256']
    assert all(not f.is_symlink() and f.parent == profile and f.suffix == '.json'
               and sha(f) == sig for f, sig in notes.items())
    remove_sources(profile,frames)
    for p in notes:
        p.unlink()
    print('Sun study',sun['elevation'],changes,flush=True)


if __name__ == '__main__':
    models, folder = (Path(s).resolve() for s in sys.argv[1:])
    assert __debug__ and models.name == 'Forebody' and folder == Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(models,folder,json.loads(sys.stdin.buffer.read()))
