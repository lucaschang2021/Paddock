"""Three columns of paired SF-26 and team-specific induction studies."""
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
    out=code+'-Induction'+('Study' if high else 'Trial')
    receipt=work/'checks'/(out+'.json')
    target=work/'audit'/(out+'.webp')
    assert receipt.exists()==target.exists()
    old=get(receipt)['sha256'] if receipt.exists() else None
    doc=get(root/'Checks'/(code+'-Surface.json'))
    assert doc['induction']['parent']==sources['parent']
    assert doc['sha256']==sources['current']==sha(root/(code+'-Surface.blend'))
    mark=root/'Checks'/(code+'-Induction.json')
    assert sources['checks']==sha(mark)
    issue=get(mark)
    profiles=issue['photos']
    frames,details,changes,images={},{},{},{}
    for key,entry in shots.items():
        rows=images[key]=[]
        for side,frame in enumerate(entry['frames']):
            path=proof/f'Lip-{key}-{side}.png'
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
    assert len(frames)==10
    assert changes['Primary']+changes['Alternate']>20,changes
    assert min(changes[k]for k in ('Clay','Zebra','Wire'))>90
    w=1380 if high else 792
    h=w*2//3
    pad,gap=42,18
    H=4*h+926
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

    label(pad,21,code+'    进气口截面与支座',52,LIGHT,'bold')
    label(pad,108,'从入口内侧沿圆肩向下看，比较口沿宽度、两侧的收束和下缘与支座的交接。',30)
    for col,s in enumerate(('赛道实拍','精修前','精修后')):
        label(pad+col*(w+gap),184,s,33,accent if col==2 else LIGHT,'bold')
    y=248
    for key,caption in (('Primary','机位一'),('Alternate','机位二')):
        info=shots[key]['setup']
        assert info['sha256']==sources['photos'][info['file']]
        pic=photograph(info['file'],info['rect'])
        assert pic.width*2==pic.height*3
        position(0,y,pic,key+'Photo')
        for side,im in enumerate(images[key]):
            position(1+side,y,im,key+str(side))
        label(pad,y+h+12,caption+'    '+info['file'],26)
        label(pad+w+gap,y+h+12,'以车轮标定相机，不单独对齐车顶',26)
        rig=shots[key]['rig']
        label(pad+2*(w+gap),y+h+12,
              f"Cycles    {rig['width']} × {rig['height']}    {rig['samples']} 采样上限",26)
        y+=h+77
    subject='入口与安装面'
    note=f"对照同一机位。以回读的 STEP 实体核对 {len(issue['seats'])} 处配合。"
    label(pad,y+18,subject+'    上排为调整前，下排为调整后',36,LIGHT,'bold')
    label(pad,y+94,'对照相同机位的白模、反射纹和线框。'+note,28)
    for i,title in enumerate(('白模','反射纹','线框')):
        label(pad+(w+gap)*i,y+162,title,30,LIGHT,'bold')
    y+=230
    for side in (0,1):
        for i,key in enumerate(('Clay','Zebra','Wire')):
            position(i,y,images[key][side],key+str(side))
        y+=h+18
    y+=58
    stats='        '.join(f"{v['17']['before']['mean']:.2f} → {v['17']['after']['mean']:.2f} px" for v in profiles)
    label(pad,y+25,'入口半宽的平均绝对偏差    '+stats,30,accent,'bold')
    label(pad,y+99,'半宽按原图像素计算，顶部对齐后逐行测量。上方的对照图按车轮标定位置显示。',27)
    assert y+156<sheet.height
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
    print('Arch comparison',code,changes,flush=True)


if __name__=='__main__':
    root,work=(Path(q).resolve() for q in sys.argv[1:])
    assert __debug__ and root.name=='Forebody' and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root,work,json.loads(sys.stdin.buffer.read()))
