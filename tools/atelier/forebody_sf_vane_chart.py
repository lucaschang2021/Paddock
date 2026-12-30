"""Photographic references, tip inspections and two independent machining states."""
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
    coat='recipe' in sources
    out=code+('-Copper' if coat else '-Vanes')+('Study' if high else 'Trial')
    receipt=work/'checks'/(out+'.json')
    target=work/'audit'/(out+'.webp')
    assert receipt.exists()==target.exists()
    old=get(receipt)['sha256'] if receipt.exists() else None
    doc=get(root/'Checks'/(code+'-Surface.json'))
    assert doc['copper' if coat else 'vanes']['parent']==sources['parent']
    if coat:
        assert doc['copper']['recipe']==sources['recipe']
    assert doc['sha256']==sources['current']==sha(root/(code+'-Surface.blend'))
    mark=root/'Checks'/(code+'-Vanes.json')
    assert sources['checks']==sha(mark)
    issue=get(mark)
    profiles=issue['photos']
    frames,details,changes,images={},{},{},{}
    for key,entry in shots.items():
        rows=images[key]=[]
        for side,frame in enumerate(entry['frames']):
            path=proof/f'Vane-{key}-{side}.png'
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
    assert len(frames)==(6 if coat else 12)
    assert min(changes.values())>20,changes
    if not coat:
        assert min(changes[k]for k in ('Clay','Zebra','Wire'))>90
    w=1380 if high else 792
    h=w*2//3
    pad,gap=42,18
    H=3*h+727 if coat else 5*h+1050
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

    sf=code=='SF-26'
    title='相机座两侧的折边小翼' if sf else '进气口肩部的双层小翼'
    intro=('对比小翼竖直段的前后位置、高度和弦长。外侧保留三色带，内侧露出碳纤维。' if sf else
           '关注短翼从肩部抬起的角度、两片之间的透光缝以及碳纤维翼尖的位置。')
    if coat:
        title='黑色卷边与铜色包覆'
        intro='对照唇边最外侧的反射线、铜色带转入侧面的宽度和纵向细纹。黑色分隔片与后方标识保持原位。'
    label(pad,21,code+'    '+title,52,LIGHT,'bold')
    label(pad,108,intro,30)
    for col,s in enumerate(('赛道实拍','精修前','精修后')):
        label(pad+col*(w+gap),184,s,33,accent if col==2 else LIGHT,'bold')
    y=248
    names=('巴林','铃鹿','反侧近照') if sf else ('赛道前侧','巴林正面','赛道侧面')
    for key,caption in zip(('Primary','Alternate','Reverse'),names,strict=True):
        info=shots[key]['setup']
        assert info['sha256']==sources['photos'][info['file']]
        pic=photograph(info['file'],info['rect'])
        assert pic.width*2==pic.height*3
        position(0,y,pic,key+'Photo')
        for side,im in enumerate(images[key]):
            position(1+side,y,im,key+str(side))
        label(pad,y+h+12,caption+'    '+info['file'],26)
        note='用相机壳和车轮估算视角' if key=='Reverse' else '沿用车轮标定的镜头，进气口顶点对齐'
        label(pad+w+gap,y+h+12,note if sf else '沿用车轮标定的镜头，不移动进气口',26)
        rig=shots[key]['rig']
        label(pad+2*(w+gap),y+h+12,
              f"Cycles    {rig['width']} × {rig['height']}    {rig['samples']} 采样上限",26)
        y+=h+77
    if coat:
        label(pad,y+20,'保持同一表面与机位，仅替换进气口外壁的材质。',31,accent,'bold')
        label(pad,y+98,'根据侧照估计竖纹间距，使用着色法线表现细纹。光照与曝光不同，颜色只作视觉参照。',27)
    else:
        subject='小翼、根部和接合面'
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
        stats='        '.join(f"{v['before']['meanPx']:.2f} → {v['after']['meanPx']:.2f} px" for v in profiles if 'after' in v)
        label(pad,y+25,('上缘端点平均距离    ' if sf else '四个翼尖平均距离    ')+stats,30,accent,'bold')
        if sf:
            label(pad,y+95,'前三行按照片原始像素量取。巴林和铃鹿只平移画幅，量相对进气口的位置。反侧由相机壳、进气口和前轮估算机位。',27)
            label(pad,y+144,'铃鹿全车机位下的绝对误差由 34.93 增至 53.54 px。远侧端点受运动模糊影响。下方横向壳体在三张照片中并不相同。',27)
        else:
            label(pad,y+95,'上面三张照片保留车轮标定机位。仅在测量前两张时对齐入口顶点，侧照里翼尖被遮挡，未计入误差。',27)
            label(pad,y+144,'参考巴林照片确定四片短翼的安装方式。第一行右侧的长件是另一种配置，不作为第二片短翼的测点。',27)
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
