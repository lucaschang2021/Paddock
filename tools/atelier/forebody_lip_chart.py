"""Wheel-camera comparisons of the mechanically installed upper body."""
import json
import os
import sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw

from forebody_joint_plate import sha,get,style,publish,write_json,remove_sources,SWATCH,LIGHT,GREY,INK

LABELS={
    'W17':      '银色肩部与青色进气口边缘。核对两侧天线及居中的后天线。',
    'SF-26':    '沿黑色内缘检查窄进气口。横杆下方还有两支向外伸出的探头。',
    'MCL40':    '橙色外壳包住深色唇边。留意后天线在斜视下与前排的重叠。',
    'RB22':     '黄色外壳内留出薄窄的深色边缘。对照进气口两侧的短翼与安装脚。',
    'AMR26':    '从尖顶和荧光细线往下看，检查弧形 Halo 与驾驶舱转接处。',
    'A526':     '检查摄像机撑杆的高度和前倾角，再沿深色边缘观察进气口。',
    'FW48':     '浅色外壳向深蓝色内壁收口。注意两片隔板与入口底部的交点。',
    'VCARB-03': '黄色包边沿两侧回折，内壁保持深色。核对中间隔板的斜度。',
    'VF-26':    '比赛版窄口。核对红色壳体内侧的碳纤维唇边及两道独立隔板。',
    'R26':      '核对红色隔板、黑色横杆端头与三根天线的相对位置。',
    'MAC-26':   '深色外壳的银边勾出进气口轮廓。对照天线底座和 Halo 弧线。'
}


def compose(root,work,data):
    ref=work.parent/'shared/reference'
    proof=work/'profile'
    sources,shots=data['sources'],data['shots']
    code=sources['code']
    high=sources['quality']=='print'
    special=code in ('VF-26','R26')
    bracket='pickup' in sources
    out=code+('-Pickup' if bracket else '-Roof')+('Study' if high else 'Trial')
    receipt=work/'checks'/(out+'.json')
    target=work/'audit'/(out+'.webp')
    assert receipt.exists()==target.exists()
    old=get(receipt)['sha256'] if receipt.exists() else None
    doc=get(root/'Checks'/(code+'-Surface.json'))
    assert doc['pickup' if bracket else 'fairing']['parent']==sources['parent']
    if bracket:
        assert sources['pickup']==sha(root/'Checks/R26-Pickup.json')
        panel=get(root/'Checks/R26-Pickup.json')['photo']['views']
    assert doc['sha256']==sources['current']==sha(root/(code+'-Surface.blend'))
    if high and sources['band']:
        assert doc['entryLip']['recipe']==sources['band']
    if code=='VF-26':
        assert sources['priorDuct']==doc['duct']['parent']
    if code=='R26':
        assert sources['instrument']==sha(root/'Checks/R26-Radio.json')
        if high:
            assert sources['priorRadio']==doc['radio']['parent']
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
    assert len(frames)==(10 if special else 4)
    assert changes['Primary']+changes['Alternate']>20,changes
    if special:
        assert min(changes[k]for k in ('Clay','Zebra','Wire'))>90
    w=1380 if high else 792
    h=w*2//3
    pad,gap=42,18
    H=2*h+602+(2*h+324 if special else 0)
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

    label(pad,21,code+('    进气口单侧支臂' if bracket else '    车顶与驾驶舱'),52,LIGHT,'bold')
    label(pad,108,'检查短臂端面双孔、上方圆罩和倾斜安装座。对应照片中的赛道配置。' if bracket else LABELS[code],30)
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
        label(pad+w+gap,y+h+12,'按固定横杆校准，支臂未参与定位' if bracket else '以车轮标定相机，不单独对齐车顶',26)
        rig=shots[key]['rig']
        label(pad+2*(w+gap),y+h+12,
              f"Cycles    {rig['width']} × {rig['height']}    {rig['samples']} 采样上限",26)
        y+=h+77
    if special:
        subject='摄像机与天线' if code=='R26' else '进气口局部'
        note=('横杆不动，前排两组底座前移 16 mm，后排底座前移 13 mm。'
              if code=='R26' else '两片隔板与内壁单独建模。')
        if bracket:
            subject='支臂端面'
            note='倒角和孔底为实体。孔深为估计值。'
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
    p=sources['profile']
    text=f"模型横杆跨度 {p['span']:g} mm     前排天线尖端间距 {p['spacing']:g} mm     镜头外圈 {p['windows']} 处"
    if bracket:
        stats='      '.join(f"{title}    {panel[j]['before']['meanPx']:.2f} → {panel[j]['after']['meanPx']:.2f} px" for j,title in (('bra','机位一'),('barca','机位二')))
        text='支臂轮廓的平均偏差      '+stats
    label(pad,y+25,text,30,accent,'bold')
    label(pad,y+99,'每排的两次渲染共用镜头与灯光。不同分站、车手和曝光会影响涂装与横杆识别色。',27)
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
    print('Roof comparison',code,changes,flush=True)


if __name__=='__main__':
    root,work=(Path(q).resolve() for q in sys.argv[1:])
    assert __debug__ and root.name=='Forebody' and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root,work,json.loads(sys.stdin.buffer.read()))
