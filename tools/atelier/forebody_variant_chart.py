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
    tag=sources['label']
    out=code+'-'+tag+('Study' if high else 'Trial')
    receipt=work/'checks'/(out+'.json')
    target=work/'audit'/(out+'.webp')
    assert receipt.exists()==target.exists()
    old=get(receipt)['sha256'] if receipt.exists() else None
    doc=get(root/'Checks'/(code+'-Surface.json'))
    if tag in ('Outrigger','Casings'):
        assert doc['sha256']==sources['parent']==sha(root/(code+'-Surface.blend'))
        assert get(root/'Checks'/(code+'-'+tag+'Studio.json'))['sha256']==sources['current']==sha(root/(code+'-'+tag+'.blend'))
    else:
        assert doc[tag.lower()]['parent']==sources['parent']
        assert doc['sha256']==sources['current']==sha(root/(code+'-Surface.blend'))
    mark=root/'Checks'/(code+'-'+tag+'.json')
    assert sources['checks']==sha(mark)
    issue=get(mark)
    profiles=issue['photos']
    frames,details,changes,images={},{},{},{}
    for key,entry in shots.items():
        rows=images[key]=[]
        for side,frame in enumerate(entry['frames']):
            path=proof/f'Variant-{key}-{side}.png'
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
    views=[k for k in shots if k not in ('Clay','Zebra','Wire')]
    assert len(frames)==2*(len(views)+3)
    assert min(changes.values())>20,changes
    assert min(changes[k]for k in ('Clay','Zebra','Wire'))>90
    w=1380 if high else 792
    h=w*2//3
    pad,gap=42,18
    H=(len(views)+2)*h+1070-77*(3-len(views))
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
        'Span':('进气口下方的长截面横件','对比横件与进气口相接的位置、外端截面和侧面长度。保留上层翻起的小翼。'),
        'Outrigger':('可拆式横向壳体','巴林照片中看不到这一配置。中列保留测试装配，右列增装单侧底座和壳体。'),
        'Casings':('巴林测试的横向附件','保留左右检修窗与原来的紧固件。第一行巴林斜照里可见横件，第二行比赛配置没有相同的外伸轮廓。'),
        'Flags':('进气口两侧的翻边竖板','对照竖板外侧的可印刷面积、顶沿走势和横件外伸长度，注意白色图案的方向。'),
        'Radius':('进气口肩部与内唇','观察上角过渡、内口宽度和两侧唇口厚度。保留原有冠顶位置，重新配合两片隔板。')}[tag]
    label(pad,21,code+'    '+title,52,LIGHT,'bold')
    label(pad,108,intro,30)
    for col,s in enumerate(('赛道实拍','测试配置','选装配置') if tag=='Outrigger' else ('赛道实拍','比赛配置','巴林选装') if tag=='Casings' else ('赛道实拍','精修前','精修后')):
        label(pad+col*(w+gap),184,s,33,accent if col==2 else LIGHT,'bold')
    y=248
    for key in views:
        caption={'Primary':'第一机位','Alternate':'第二机位','Reverse':'巴林','Side':'正侧','Front':'正前'}[key]
        if tag=='Flags':
            caption={'Primary':'前斜','Alternate':'正侧','Reverse':'高视点','Front':'正前'}[key]
        info=shots[key]['setup']
        assert info['sha256']==sources['photos'][info['file']]
        pic=photograph(info['file'],info['rect'])
        assert pic.width*2==pic.height*3
        position(0,y,pic,key+'Photo')
        for side,im in enumerate(images[key]):
            position(1+side,y,im,key+str(side))
        label(pad,y+h+12,caption+'    '+info['file'],26)
        note='轮心标定侧照，原图像素较少' if key=='Side' else '仅平移取景框对齐局部基准'
        if tag=='Flags':
            note='仅按摄像头中点平移取景框' if key!='Front' else '正面下弯处仍偏高，保留对照'
        if key=='Alternate' and tag=='Span':
            note='反侧机位由前轮和车顶部件估计'
        label(pad+w+gap,y+h+12,note,26)
        rig=shots[key]['rig']
        label(pad+2*(w+gap),y+h+12,
              f"Cycles    {rig['width']} × {rig['height']}    {rig['samples']} 采样上限",26)
        y+=h+77
    assert views
    subject=title+'与接合面'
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
    def score(row):
        return f"{row['before']['meanPx']:.2f} → {row['after']['meanPx']:.2f}"
    if tag=='Outrigger':
        statement='壳体轮廓对照    '+ '        '.join(f"{p['trainMAE']:.2f} / {p['holdMAE']:.2f} px" for p in profiles if p.get('present'))
        line='每组为参与拟合与独立保留列的局部平均距离。先按照片平移测量框，再比较轮廓，数值用原始像素表示。'
        caveat='保留测试装配作为默认版本。两张照片仅能说明外形和位置，无法确认内部构造、用途或另一侧的配置。'
    elif tag=='Casings':
        first,_,side=profiles
        statement=f"巴林局部轮廓    近侧 {first['meanPx']:.2f} px    远侧 {first['far']['meanPx']:.2f} px    外端面 {first['endReading']['meanPx']:.2f} px"
        line=f"按进气口冠顶平移取景框，近侧未平移时为 {first['rawMeanPx']:.2f} px。保留原侧盖，外部附件单独装卸。"
        caveat=f"侧照中原侧盖的偏差为 {side['coverOnlyMeanPx']:.2f} px，装上附件为 {side['meanPx']:.2f} px。仅凭侧照无法判断伸出量和内部功能。"
    elif tag=='Flags':
        statement='竖板和弯角平均距离    '+'        '.join(score(p)+' px' for p in profiles if p.get('scored',True))
        front=profiles[3]
        lower=front['after']['regions']
        error=.5*(lower['leftBend']['meanPx']+lower['rightBend']['meanPx'])
        line=f"每行按车顶摄像头平移。正面从直立版的 {front['straight']['meanPx']:.2f} 降至 {front['meanPx']:.2f} 像素。两侧下弯处仍有 {error:.1f} 像素平均偏差。"
        caveat='不平移时，正面右板及两个下弯的误差比精修前大。侧面比直立版多约半个像素。保留原进气口接面，内部连接按可见轮廓估算。'
    elif tag=='Span':
        side=profiles[3]
        raw=f"{side['before']['rawMeanPx']:.2f} → {side['after']['rawMeanPx']:.2f} px"
        statement='前斜、反侧、车轮标定侧照的轮廓平均距离    '+'        '.join([score(profiles[0])+' px',score(profiles[2])+' px',raw])
        line='第二行仅量远侧。第三行保留车轮机位，若另以上层小翼水平对齐，轮廓平均距离为 '+score(side)+' px。侧照原始分辨率有限。'
        caveat='铃鹿重叠处的一条暗边 '+score(profiles[1])+' px，可能来自后翼。无法判定部件轮廓，不作为通过依据。'
    else:
        statement='内沿采样的平均距离    '+'        '.join(score(p)+' px' for p in profiles)
        line='对齐冠顶后按照片原始像素量取。保留不同角度的残差，未将颜色反光边缘当作精确的工程轮廓。'
        caveat='巴林两侧的外部附件有配置差异，本次肩部调整不以附件宽度为目标。'
    label(pad,y+25,statement,30,accent,'bold')
    label(pad,y+95,line,27)
    label(pad,y+144,caveat,27)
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
