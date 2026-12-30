"""Wheel-registered photographs and two states of the same paint slot."""
import json
import os
import sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw

from forebody_joint_plate import sha,get,style,publish,write_json,remove_sources,SWATCH,LIGHT,GREY,INK

def compose(root,work,data):
    ref=work.parent/'shared/reference'
    proof=work/'profile'
    sources,shots=data['sources'],data['shots']
    code=sources['code']
    high=sources['quality']=='print'
    out=code+'-Collar'+('Study' if high else 'Trial')
    receipt=work/'checks'/(out+'.json')
    target=work/'audit'/(out+'.webp')
    assert receipt.exists()==target.exists()
    old=get(receipt)['sha256'] if receipt.exists() else None
    doc=get(root/'Checks'/(code+'-Surface.json'))
    assert doc['collar']['parent']==sources['parent']
    assert doc['collar']['recipe']==sources['recipe']
    assert doc['sha256']==sources['current']==sha(root/(code+'-Surface.blend'))
    frames,details,changes,images={},{},{},{}
    for key,entry in shots.items():
        rows=images[key]=[]
        for side,frame in enumerate(entry['frames']):
            path=proof/f'Collar-{key}-{side}.png'
            note=path.with_suffix('.json')
            assert frame['file']==path.name and sha(path)==frame['sha256'] and sha(note)==frame['receipt']
            record=get(note)
            assert record==dict(sha256=frame['sha256'],signature=dict(
                code=code,source=sources,content=entry['setup'],key=key,side=side,rig=entry['rig']))
            im=Image.open(path).convert('RGB')
            assert im.size==((1536,1024) if high else (792,528)) and np.asarray(im).std()>3.
            rows.append(im)
            frames[path.name]=frame['sha256']
            details[note]=frame['receipt']
        assert len(rows)==2
        delta=np.max(abs(np.asarray(rows[0],'i2')-np.asarray(rows[1],'i2')),axis=-1)
        changes[key]=int(np.count_nonzero(delta>10))
    assert len(frames)==4
    assert min(changes.values())>20,changes
    w=1380 if high else 792
    h=w*2//3
    pad,gap=42,18
    H=2*h+623
    sheet=Image.new('RGB',(3*w+2*gap+2*pad,H),INK)
    draw=ImageDraw.Draw(sheet)
    cells={}
    def label(x,y,s,size,colour=GREY,weight='regular'):
        font=style(size,weight)
        assert x+draw.textlength(s,font=font)<sheet.width-pad+4,s
        draw.text((x,y),s,font=font,fill=colour)
    def position(x,y,im,key,cw=w,ch=h):
        target=(pad+(w+gap)*x,y,cw,ch)
        cells[key]=target
        if im.size!=(cw,ch):
            im=im.resize((cw,ch),Image.Resampling.LANCZOS)
        sheet.paste(im,target[:2])
    def photograph(file,box):
        assert sha(ref/file)==sources['photos'][file]
        with Image.open(ref/file) as pic:
            return pic.crop(tuple(box)).convert('RGB')
    accent=SWATCH[code]

    title,intro={
        'AMR26':('进气口前缘的色带','在主进气口前缘沿模线折回黄绿色窄条，保留开口和隔板原有的形状。'),
        'FW48':('进气口底座','铜色罩壳下收进深色底座，保留检修口和两侧小翼。'),
        'MAC-26':('Halo 上缘的碳布','降低 Halo 上方窄翼的树脂亮度，避免强反射遮住窄翼和白色支架之间的透光缝。')}[code]
    label(pad,21,code+'    '+title,52,LIGHT,'bold')
    label(pad,108,intro,30)
    for col,s in enumerate(('赛道实拍','精修前','精修后')):
        label(pad+col*(w+gap),184,s,33,accent if col==2 else LIGHT,'bold')
    y=248
    for key,caption in (('Primary','第一机位'),('Alternate','第二机位')):
        info=shots[key]['setup']
        assert info['sha256']==sources['photos'][info['file']]
        pic=photograph(info['file'],info['rect'])
        assert pic.width*2==pic.height*3
        position(0,y,pic,key+'Photo')
        for side,im in enumerate(images[key]):
            position(1+side,y,im,key+str(side))
        label(pad,y+h+12,caption+'    '+info['file'],26)
        label(pad+w+gap,y+h+12,'前后沿用同一机位和同一光源',26)
        rig=shots[key]['rig']
        label(pad+2*(w+gap),y+h+12,
              f"Cycles    {rig['width']} × {rig['height']}    {rig['samples']} 采样上限",26)
        y+=h+77
    label(pad,y+18,'只改局部材质，保留结构和贴图坐标。',31,accent,'bold')
    label(pad,y+88,'照片中的曝光、光线方向和车辆配置因场次而异。色带边界和树脂参数依据影像估计。',27)
    assert y+190<sheet.height
    result=dict(code=code,file=target.name,sources=sources,shots=shots,cells=cells,
                dimensions=list(sheet.size),changedPixels10=changes)
    result['sha256']=publish(target,sheet,old)
    write_json(receipt,result)
    assert sha(target)==get(receipt)['sha256']
    assert all(not f.is_symlink() and f.parent==proof and f.suffix=='.json'
               and sha(f)==h for f,h in details.items())
    remove_sources(proof,frames)
    for f in details:
        f.unlink()
    print('Return comparison',code,changes,flush=True)


if __name__=='__main__':
    root,work=(Path(q).resolve() for q in sys.argv[1:])
    assert __debug__ and root.name=='Forebody' and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root,work,json.loads(sys.stdin.buffer.read()))
