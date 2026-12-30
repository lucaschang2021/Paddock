"""One permanent proof for six cameras. Photographs remain unaltered."""
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from forebody_optic_survey import CODES
from forebody_joint_plate import sha, get, style, write_json, publish, remove_sources, SWATCH, LIGHT, GREY, INK


def compose(work,doc):
    source,shots=doc['sources'],doc['cars']
    assert source['chart']==sha(Path(__file__)) and tuple(shots)==CODES
    high=source['quality']=='print'
    proof=work/'profile'
    register=work/'checks'/'OpticRings.json'
    assert sha(register)==source['rings']
    settings=get(register)
    w=1248 if high else 704
    h=w//2
    pad,gap,bar,top,foot=32,14,66,148,82
    key='OpticalDetail' if high else 'OpticalTrial'
    dest,receipt=work/'audit'/(key+'.webp'),work/'checks'/(key+'.json')
    previous=get(receipt) if receipt.exists() else None
    if previous:
        assert previous['file']==dest.name and sha(dest)==previous['sha256']
    frames,notes={},{}
    sheet=Image.new('RGB',(3*w+2*(pad+gap),top+len(CODES)*(bar+h)+foot),INK)
    d=ImageDraw.Draw(sheet)
    d.text((pad,44),'车顶相机    黑色镜筒与荧光端盖',font=style(44,'bold'),fill=LIGHT,anchor='lm')
    d.text((sheet.width-pad,44),'ATELIER    /    ONBOARD',font=style(30,'mono'),fill=GREY,anchor='rm')
    d.text((pad,106),'以轮心定位，对照荧光黄色版本。保留中央识别带与两侧端面，还原镜筒的低光泽黑色涂层。',
           font=style(30),fill=GREY,anchor='lm')
    names=['法拉利','迈凯伦','阿斯顿·马丁','威廉姆斯','奥迪','凯迪拉克']
    for j,code in enumerate(CODES):
        shot=shots[code]
        plan=settings[code]
        assert len(shot['frames'])==2 and shot['section']['ends']==76
        assert shot['section']['sides']==plan['sides']
        assert not high or shot['source']['current']
        path=work.parent/'shared'/'reference'/shot['file']
        assert sha(path)==shot['sha256']==plan['photo']
        with Image.open(path) as im:
            crop=shot['rig']['region']
            assert min(crop)>=0 and crop[2]<=im.width and crop[3]<=im.height
            photo=im.crop(crop).convert('RGB')
            assert photo.width==2*photo.height
            tiles=[photo.resize((w,h),Image.Resampling.LANCZOS)]
        for side,rec in enumerate(shot['frames']):
            path=proof/rec['file']
            note=path.with_suffix('.json')
            assert path.name==f'Optics-{code}-{side}.png' and path.parent==proof
            assert sha(path)==rec['sha256'] and sha(note)==rec['record']
            assert get(note)['source']==dict(code=code,side=side,sources=shot['source'],rig=shot['rig'])
            with Image.open(path) as im:
                assert im.size==(w,h) and im.mode=='RGB'
                tiles.append(im.copy())
            frames[path.name]=rec['sha256']
            notes[note]=rec['record']
        a,b=(np.asarray(q,dtype='i2') for q in tiles[1:])
        delta=np.max(abs(a-b),axis=2)
        shot['changedPixels']=int((delta>16).sum())
        assert shot['changedPixels']>96,(code,shot['changedPixels'])
        assert shot['rig']['slot']==(2 if code in ('MCL40','AMR26') else 1)
        # A numerically different dark shell is insufficient. Verify the
        # central identification band remains visible in *both* samples.
        def yellow(p):
            r,g,b=np.moveaxis(p,2,0)
            region=(r>96)&(g>96)&(g>.835*r)&(np.minimum(r,g)-b>32)
            return int(region[h//4:7*h//8,w//4:3*w//4].sum())
        shot['identification']=[yellow(p) for p in (a,b)]
        assert min(shot['identification'])>.002*w*h,(code,shot['identification'])
        assert ('gallery' in shot)==(code=='MCL40')
        shot['cells']=[]
        for col,(tile,view) in enumerate(zip(tiles,['实拍','原版','精修'],strict=True)):
            x,y=pad+col*(w+gap),top+j*(bar+h)
            d.line((x,y,x+w,y),fill='#373d44',width=2)
            text=(names[j]+'    '+code+'    /    '+view if col==0 else view)
            if col==2:
                text+='    ·    端面间距 '+str(2*plan['widthMM'])+' mm'
            d.text((x,y+bar//2),text,font=style(31,'bold'),fill=SWATCH[code] if col==2 else GREY,anchor='lm')
            sheet.paste(tile,(x,y+bar))
            shot['cells'].append([x,y+bar,x+w,y+bar+h])
    d.text((pad,sheet.height-41),'标注为模型尺寸。照片中零件的反光、遮挡和车身姿态会随赛站变化。两次渲染沿用同一机位与灯光。',
           font=style(28),fill=GREY,anchor='lm')
    doc.update(file=dest.name,dimensions=list(sheet.size),sha256=publish(dest,sheet,previous['sha256'] if previous else None))
    write_json(receipt,doc)
    assert get(receipt)==doc and sha(dest)==doc['sha256']
    assert all(p.parent==proof and p.suffix=='.json' and not p.is_symlink() and sha(p)==h for p,h in notes.items())
    remove_sources(proof,frames)
    for p in notes:
        p.unlink()
    print('Camera shells',key,[v['changedPixels'] for v in shots.values()],flush=True)


if __name__=='__main__':
    work=Path(sys.argv[1]).resolve()
    assert __debug__ and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(work,json.loads(sys.stdin.buffer.read()))
