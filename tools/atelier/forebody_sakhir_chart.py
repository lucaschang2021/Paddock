"""Contact sheet from the same two intake scenes in the portable Sakhir file."""
import json
import os
import sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw

from forebody_joint_plate import sha,get,style,publish,write_json,remove_sources,SWATCH,LIGHT,GREY,INK
from forebody_sakhir_survey import WINDOWS


def compose(root,work,data):
    ref=work.parent/'shared/reference'
    proof=work/'profile'
    sources,shots=data['sources'],data['shots']
    code=sources['code']
    high=sources['quality']=='print'
    out=code+'-Sakhir'+('Study' if high else 'Trial')
    receipt=work/'checks'/(out+'.json')
    target=work/'audit'/(out+'.webp')
    assert receipt.exists()==target.exists()
    old=get(receipt)['sha256'] if receipt.exists() else None
    assert sha(root/'Sakhir.blend')==sources['model'] and sha(root/'Checks/Sakhir.json')==sources['record']
    reg=root/'Checks'/(code+'-Sakhir.json')
    assert sources['cad']==sha(reg)
    doc=get(reg)
    assert sources['step']==doc['sha256']==sha(root/doc['file'])
    views=doc['photo']['views']
    frames,details,changes,images={},{},{},{}
    for key,entry in shots.items():
        rows=images[key]=[]
        for side,frame in enumerate(entry['frames']):
            path=proof/f'Sakhir-{key}-{side}.png'
            note=path.with_suffix('.json')
            assert frame['file']==path.name and sha(path)==frame['sha256'] and sha(note)==frame['receipt']
            record=get(note)
            assert record==dict(sha256=frame['sha256'],signature=dict(
                source=sources,key=key,side=side,rig=entry['rig']))
            im=Image.open(path).convert('RGB')
            assert im.size==((1360,880) if high else (680,440)) and np.asarray(im).std()>3.
            rows.append(im)
            frames[path.name]=frame['sha256']
            details[note]=frame['receipt']
        assert len(rows)==2
        delta=np.max(abs(np.asarray(rows[0],'i2')-np.asarray(rows[1],'i2')),axis=-1)
        changes[key]=int(np.count_nonzero(delta>10))
        assert changes[key]>max(60,delta.size//1100),(key,changes[key])
    assert len(frames)==10
    w=1190 if high else 680
    h=w*11//17
    gap,pad=18,40
    keys=('Track','Angle','Clay','Zebra','Wire')
    sheet=Image.new('RGB',(3*w+2*gap+2*pad,4*h+800),INK)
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
        assert sha(ref/file)==doc['photo']['references'][file]
        with Image.open(ref/file) as pic:
            return pic.crop(tuple(box)).convert('RGB')
    accent=SWATCH[code]
    label(pad,25,code+'    进气口与车顶短翼',54,LIGHT,'bold')
    change=('换下上方弯翼，装入低位短翼' if code=='RB22' else '换上宽进气口、内部隔板与一对短翼')
    label(pad,110,change+'。两种装配共用底盘、镜头与灯光，切换场景可复查。',31)
    for col,title in enumerate(('巴林测试  /  原始照片','比赛配置  /  对照','巴林配置  /  装配后')):
        label(pad+col*(w+gap),195,title,32,accent if col==2 else LIGHT,'bold')
    y=258
    for key in keys[:2]:
        photo=views[key]
        position(0,y,photograph(photo['file'],photo['window']),key+'Real')
        for col,im in enumerate(images[key]):
            position(col+1,y,im,key+str(col))
        dx,dy=photo['centrePx']
        u,v=photo['lipRelativePx']
        dim=photo['sizePx']
        label(pad,y+h+12,'正侧面' if key=='Track' else '斜前方',28,LIGHT,'bold')
        label(pad+208,y+h+12,f'中心投影偏差  X {dx:+.1f}    Y {dy:+.1f} px',27)
        label(pad+w+gap,y+h+12,f'以进气唇为基准  X {u:+.1f}    Y {v:+.1f} px',27)
        label(pad+2*(w+gap),y+h+12,f'投影尺寸差  宽 {dim[0]:+.1f}    高 {dim[1]:+.1f} px',27)
        y+=h+89
    for j,label0 in enumerate(('油泥与结构件','反射条纹','实际三角网格')):
        label(pad+j*(w+gap),y+7,label0+'    上排比赛  /  下排巴林',29,LIGHT,'bold')
    y+=67
    for col,key in enumerate(keys[2:]):
        for side,im in enumerate(images[key]):
            position(col,y+side*(h+gap),im,key+str(side))
    y+=2*h+gap+29
    file,box=WINDOWS[code]['Race']
    position(0,y,photograph(file,box),'Race',323,209)
    more=views['Side']
    rect=np.array(more['window'])+np.tile(more['offset'],2)
    photo=photograph(more['file'],rect)
    sheet.paste(photo.resize((323,209),Image.Resampling.LANCZOS),(pad+341,y))
    cells['Test']=(pad+341,y,323,209)
    race='铃鹿' if code=='RB22' else '墨尔本'
    label(757,y+5,'左为'+race+'，右为另一张巴林侧照。两套零件不重叠安装。',29,LIGHT,'bold')
    total=sum(len(row['contacts']) for row in doc['items'])
    label(757,y+76,f'STEP 回读确认 {total} 处贴合。两片短翼均单独建模，原结构可切回。',26)
    label(757,y+138,'原始机位未随短翼移动。斜拍数值会受轮胎、镜头和进气口投影偏差影响。',24)
    assert y+209<sheet.height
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
    print('Sakhir contact sheet',code,changes,flush=True)


if __name__=='__main__':
    root,work=(Path(q).resolve() for q in sys.argv[1:])
    assert __debug__ and root.name=='Forebody' and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    compose(root,work,json.loads(sys.stdin.buffer.read()))
