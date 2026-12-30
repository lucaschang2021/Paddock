"""Independent MAC-26 photographs. Same-light, same-camera carbon return proof."""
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
    out=code+'-Cheek'+('Study' if high else 'Trial')
    receipt=work/'checks'/(out+'.json')
    target=work/'audit'/(out+'.webp')
    assert receipt.exists()==target.exists()
    old=get(receipt)['sha256'] if receipt.exists() else None
    if high:
        doc=get(root/'Checks'/(code+'-Surface.json'))
        assert doc['cheek']['parent']==sources['parent']
        assert doc['cheek']['film']==sources['film']
        assert doc['sha256']==sources['current']==sha(root/(code+'-Surface.blend'))
    frames,details,changes,images={},{},{},{}
    for key,entry in shots.items():
        rows=images[key]=[]
        for side,frame in enumerate(entry['frames']):
            path=proof/f'Cheek-{key}-{side}.png'
            note=path.with_suffix('.json')
            assert frame['file']==path.name and sha(path)==frame['sha256'] and sha(note)==frame['receipt']
            record=get(note)
            assert record==dict(sha256=frame['sha256'],signature=dict(
                code=code,source=sources,content=entry['setup'],key=key,side=side,rig=entry['rig']))
            im=Image.open(path).convert('RGB')
            assert im.size==((1512,1008) if high else (792,528)) and np.asarray(im).std()>3.
            rows.append(im)
            frames[path.name]=frame['sha256']
            details[note]=frame['receipt']
        assert len(rows)==2
        delta=np.max(abs(np.asarray(rows[0],'i2')-np.asarray(rows[1],'i2')),axis=-1)
        changes[key]=int(np.count_nonzero(delta>10))
    assert len(frames)==6
    assert min(changes[key] for key in ('Angle','Bahrain'))>1200,changes
    w=1350 if high else 792
    h=w*2//3
    gap,pad=18,40
    sheet=Image.new('RGB',(3*w+2*gap+2*pad,3*h+698),INK)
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
        assert sha(ref/file)==sources['references'][file]
        with Image.open(ref/file) as pic:
            return pic.crop(tuple(box)).convert('RGB')
    accent=SWATCH[code]
    label(pad,22,code+'    鼻锥两侧',52,LIGHT,'bold')
    label(pad,100,'白色顶面向下收口。两张同侧照片显示深色碳纤维，另一侧保留银色窄带。',30)
    for col,s in enumerate(('实车照片','调整前','调整后')):
        label(pad+col*(w+gap),182,s,32,accent if col==2 else LIGHT,'bold')
    y=248
    for key,title in (('Angle','深色侧面'),('Bahrain','巴林测试'),('Opposite','另一侧的银色窄带')):
        setup=shots[key]['setup']
        assert sources['references'][setup['file']]==setup['sha256']
        position(0,y,photograph(setup['file'],setup['rect']),key+'Real')
        for col,im in enumerate(images[key]):
            position(col+1,y,im,key+str(col))
        label(pad,y+h+12,title,28,LIGHT,'bold')
        label(pad+w+gap,y+h+12,setup['file'],26)
        rig=shots[key]['rig']
        label(pad+2*(w+gap),y+h+12,
              f"Cycles    {rig['width']} × {rig['height']}    {rig['samples']} 采样上限",26)
        y+=h+89
    label(pad,y+3,'比较白色边界、FIA 字标和支撑杆下方的深色区域。',29,accent,'bold')
    label(pad,y+74,'每排前后渲染使用同一机位与灯光。鼻锥几何、法线和纹理坐标均未改变。',27)
    assert y+122<sheet.height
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
    print('Asymmetry check',code,changes,flush=True)


if __name__=='__main__':
    root,work=(Path(q).resolve() for q in sys.argv[1:])
    assert __debug__ and root.name=='Forebody' and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root,work,json.loads(sys.stdin.buffer.read()))
