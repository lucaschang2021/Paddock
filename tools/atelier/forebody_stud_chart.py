"""Compare the A526 terminal under unchanged wheel cameras and inspection lights."""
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
    assert code=='A526'
    out=code+'-Studs'+('Study' if high else 'Trial')
    receipt=work/'checks'/(out+'.json')
    target=work/'audit'/(out+'.webp')
    assert receipt.exists()==target.exists()
    old=get(receipt)['sha256'] if receipt.exists() else None
    doc=get(root/'Checks'/(code+'-Surface.json'))
    assert doc['studs']['parent']==sources['parent']
    assert sources['checks']==sha(root/'Checks/A526-Studs.json')
    assert doc['sha256']==sources['current']==sha(root/(code+'-Surface.blend'))
    result=get(root/'Checks/A526-Studs.json')['photos']
    metrics={v['file']: v for v in get(root/'Checks/A526-Web.json')['photos']}
    axis={v['file']:v['after']for v in result}
    frames,details,changes,images={},{},{},{}
    for key,entry in shots.items():
        rows=images[key]=[]
        for side,frame in enumerate(entry['frames']):
            path=proof/f'Studs-{key}-{side}.png'
            note=path.with_suffix('.json')
            assert frame['file']==path.name and sha(path)==frame['sha256'] and sha(note)==frame['receipt']
            record=get(note)
            assert record==dict(sha256=frame['sha256'],signature=dict(
                code=code,source=sources,content=entry['setup'],key=key,side=side,rig=entry['rig']))
            im=Image.open(path).convert('RGB')
            assert im.size==((1800,900) if high else (812,406)) and np.asarray(im).std()>3.
            rows.append(im)
            frames[path.name]=frame['sha256']
            details[note]=frame['receipt']
        assert len(rows)==2
        delta=np.max(abs(np.asarray(rows[0],'i2')-np.asarray(rows[1],'i2')),axis=-1)
        changes[key]=int(np.count_nonzero(delta>10))
    assert len(frames)==12 and min(changes.values())>30,changes
    w=1584 if high else 812
    h=w//2
    pad,gap=47,17
    H=5*h+984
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
        assert sha(ref/file)==metrics[file]['sha256']
        with Image.open(ref/file) as pic:
            return pic.crop(tuple(box)).convert('RGB')
    accent=SWATCH[code]

    label(pad,20,'A526    鼻锥快拆件与蓝漆收边',50,LIGHT,'bold')
    label(pad,101,'沿曲面法线开六个盲孔，装入台阶式锁头。蓝漆随上沿下弯，黑色树脂留出窄边。',29)
    for col,s in enumerate(('赛道实拍','调整前','调整后')):
        label(pad+col*(w+gap),177,s,33,accent if col==2 else LIGHT,'bold')
    y=245
    for key,caption in (('Side','侧视'),('LowJP','低位斜视'),('High','高位斜视')):
        info=shots[key]['setup']
        file=info['file']
        assert info['sha256']==metrics[file]['sha256']
        pic=photograph(file,info['rect'])
        assert pic.width==pic.height*2
        position(0,y,pic,key+'Photo')
        for side,im in enumerate(images[key]):
            position(1+side,y,im,key+str(side))
        label(pad,y+h+12,caption+'    '+file,26)
        if file in axis:
            quantity='相对鼻尖  /  整车机位'
            r=axis[file]
            change=f"{r['radius']['mae']:.2f}  /  {r['raw']['mae']:.2f} px"
        else:
            quantity='反光和运动模糊遮住了锁扣'
            change='仅复核明暗与轮廓'
        label(pad+w+gap,y+h+12,quantity,26)
        label(pad+2*(w+gap),y+h+12,change,28,accent,'bold')
        y+=h+86
    label(pad,y+26,'装配细节    第一排为调整前，第二排为调整后',37,LIGHT,'bold')
    label(pad,y+96,'白模显示鼻锥外皮与锁头之间的环隙。斑马纹检查孔周边的曲率变化。',28)
    for col,s in enumerate(('白模','斑马纹','线框')):
        label(pad+col*(w+gap),y+164,s,30,LIGHT,'bold')
    y+=230
    for side in range(2):
        for x,key in enumerate(('Foot','Zebra','Wire')):
            position(x,y,images[key][side],key+str(side))
        y+=h+gap
    label(pad,y+38,'同机位、同光照。两组误差都是新版三个近侧锁头中心到实拍的平均距离，单位为原图像素。',28)
    label(pad,y+110,'前者扣除了鼻尖的整体偏移，后者保留偏移。盲孔深度为展示估计值，照片无法确认内部锁止结构。',27)
    assert y+160<sheet.height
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
    print('Nose terminal',code,changes,flush=True)


if __name__=='__main__':
    root,work=(Path(q).resolve() for q in sys.argv[1:])
    assert __debug__ and root.name=='Forebody' and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root,work,json.loads(sys.stdin.buffer.read()))
