"""Contact sheet for paint treatments with a second photographic angle."""
import json
import os
import sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw

from forebody_joint_plate import sha,get,style,publish,write_json,remove_sources,SWATCH,LIGHT,GREY,INK
CONTEXT={"VCARB-03":[0.123,0.454,0.591,0.805],"MCL40":[0.77,0.54,0.998,0.711],"MAC-26":[0.104,0.409,0.548,0.742],"FW48":[0.724,0.445,0.997,0.65],"AMR26":[0.125,0.528,0.565,0.919]}
NOTES={
    'VCARB-03': ('黄色包角沿肩线收窄，保留车标和下沿碳纤维。','留意鼻尖下缘的黑黄过渡以及车标外侧的切线。'),
    'MCL40': ('橙色收尖向车头延伸，保留鼻端黑色留白。','不同分站的翼端广告有变化，比较时请沿鼻尖上缘观察。'),
    'MAC-26': ('白色上表面、炭黑分界线与冷银肩部依次过渡。','斜面上的反射亮度随拍摄角度和阳光位置改变。'),
    'FW48': ('沿蓝色肩部收紧红白细线，露出下方碳纤维。','左图可对照蓝色漆面与端板白线的相对位置。'),
    'AMR26': ('沿弧面调节珠光绿的侧向反射，保留荧光细线。','两种机位下观察上表面和侧壁的亮度差。')
}


def compose(root,work,data):
    ref=work.parent/'shared/reference'
    proof=work/'profile'
    sources,shots=data['sources'],data['shots']
    code=sources['code']
    high=sources['quality']=='print'
    out=code+'-NoseFilm'+('Study' if high else 'Trial')
    receipt=work/'checks'/(out+'.json')
    target=work/'audit'/(out+'.webp')
    assert receipt.exists()==target.exists()
    old=get(receipt)['sha256'] if receipt.exists() else None
    if high:
        doc=get(root/'Checks'/(code+'-Surface.json'))
        assert doc['noseFilm']['parent']==sources['parent']
        assert doc['noseFilm']['film']==sources['film']
        assert doc['sha256']==sources['current']==sha(root/(code+'-Surface.blend'))
    frames,details,changes,images={},{},{},{}
    for key,entry in shots.items():
        rows=images[key]=[]
        for side,frame in enumerate(entry['frames']):
            path=proof/f'NoseFilm-{key}-{side}.png'
            note=path.with_suffix('.json')
            assert frame['file']==path.name and sha(path)==frame['sha256'] and sha(note)==frame['receipt']
            record=get(note)
            assert record==dict(sha256=frame['sha256'],signature=dict(
                code=code,source=sources,content=entry['setup'],key=key,side=side,rig=entry['rig']))
            im=Image.open(path).convert('RGB')
            assert im.size==((1408,704) if high else (832,416)) and np.asarray(im).std()>3.
            rows.append(im)
            frames[path.name]=frame['sha256']
            details[note]=frame['receipt']
        assert len(rows)==2
        delta=np.max(abs(np.asarray(rows[0],'i2')-np.asarray(rows[1],'i2')),axis=-1)
        changes[key]=int(np.count_nonzero(delta>10))
        if key=='Side':
            assert changes[key]>40,(key,changes[key])
    assert len(frames)==4
    w=1240 if high else 808
    h=w//2
    gap,pad=18,40
    sheet=Image.new('RGB',(3*w+2*gap+2*pad,2*h+720),INK)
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
    title,compare=NOTES[code]
    label(pad,24,code+'    鼻锥漆面',54,LIGHT,'bold')
    label(pad,106,title+'   两次曝光共用相机、灯光和车身曲面。',31)
    for col,s in enumerate(('实车照片','修整前','修整后')):
        label(pad+col*(w+gap),182,s,32,accent if col==2 else LIGHT,'bold')
    y=249
    for key,keyname in (('Side','侧视  /  按前后轮定位'),('Angle','第二视角  /  按独立照片定位')):
        setup=shots[key]['setup']
        assert sources['references'][setup['file']]==setup['sha256']
        position(0,y,photograph(setup['file'],setup['rect']),key+'Real')
        for col,im in enumerate(images[key]):
            position(col+1,y,im,key+str(col))
        label(pad,y+h+12,keyname,27,LIGHT,'bold')
        label(pad+w+gap,y+h+12,setup['file'],25)
        rig=shots[key]['rig']
        label(pad+2*(w+gap),y+h+12,
              f"Cycles    {rig['width']} × {rig['height']}    {rig['samples']} 采样上限",25)
        y+=h+88
    name=sources['context']
    with Image.open(ref/name) as pic:
        rect=[round(a*b) for a,b in zip(CONTEXT[code],pic.size*2,strict=True)]
    photo=photograph(name,rect)
    assert abs(photo.width/photo.height-2.)<.025,(code,photo.size)
    position(0,y,photo,'Context',514,257)
    label(605,y+7,'巴林测试    另一张实拍',29,LIGHT,'bold')
    label(605,y+77,compare,26)
    label(605,y+142,'前后顶点、三角面、法线与纹理坐标一致。白模沿用原曲面检测结果。',25)
    label(605,y+204,'照片保留原有曝光，不据此推算绝对色值。',25)
    assert y+257<sheet.height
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
    print('Lacquer contact sheet',code,changes,flush=True)


if __name__=='__main__':
    root,work=(Path(q).resolve() for q in sys.argv[1:])
    assert __debug__ and root.name=='Forebody' and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root,work,json.loads(sys.stdin.buffer.read()))
