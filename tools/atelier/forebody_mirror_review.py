"""Independent visible-centre check on the two mirror housings.

The human readings below are boxes around the visible part of each
housing, near then far. Offsets are measured in pixels of the original
140x70 crops. The assembly bounds are display-model datums, not a
claim of technical eligibility. No input pose is solved against a mirror.
"""
import os
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from assembly import specific
from forebody_joint_plate import INK,LIGHT,GREY,SWATCH,style,sha,get,publish,write_json
from track_projection import side_lens,project
from geometry import sample
from grid import GRID

READINGS={
    'W17': [[19,46.5,60,58.5],[75,40,97,52]],
    'SF-26': [[31.5,45.5,65,56.5],[71,40.5,94,52]],
    'MCL40': [[49,47.5,86,59],[27.5,37.5,65,50.5]],
    'RB22': [[21.5,47.5,60,59.5],[64.5,42.5,89,54]],
    'AMR26': [[42,43.5,72.5,54.5],[38,35.5,69,46]],
    'A526': [[27,44.5,63,57],[55,38.5,81.5,50.5]],
    'FW48': [[50,47,82,58],[31,36,63,48]],
    'VCARB-03': [[35.5,44,68.5,56],[59.5,39,82.5,51]],
    'VF-26': [[27,49,64,61],[55,41.5,84.5,53.5]],
    'R26': [[26,43,59,55],[54,36,81,47.5]],
    'MAC-26': [[55,47.5,88,59.5],[39.5,39.5,72,51]],
}

HERE=Path(__file__).resolve().parent
MINT='#55edcc'
ORANGE='#ffc275'


def centre(r):return .5*(r[0:2]+r[2:4])


def assess(c,s,previous,ref,obs,poses):
    code=c.code.replace(' ','-')
    pos,offset,*_=side_lens(c,s)
    mark=np.array(s['points'][7])-[54,13]
    x,y=mark.astype(int)
    y+=s['frame'][1]*(s['row']-1)
    picture=ref/('test-%d.jpg'%s['plate'])
    with Image.open(picture)as plate:
        img=plate.crop((x,y,x+140,y+70)).convert('RGB')
    shells=[p for p in specific(c)if p.name=='Mirror shell']
    assert [p.group for p in shells]==[3,4]
    marks=[]
    for part,reading in zip(shells,READINGS[code],strict=True):
        points=sample(part)[0].reshape(-1,3)
        q=points@pos.T+offset-mark
        limits=np.r_[q.min(0),q.max(0)]
        delta=centre(limits)-centre(np.array(reading))
        marks.append(dict(visible=reading,model=limits.round(3).tolist(),residualPx=delta.round(3).tolist()))
    errors=np.array([m['residualPx']for m in marks])
    # Translate the pair as a whole, holding the width and pose fixed.
    # If this correction does not fit, a silhouette alone is not grounds
    # to displace the supports through a body panel or an optical stop.
    delta=np.linalg.solve(pos[:,:2],-errors.mean(0))
    bounds=np.min([o['marginsMM']for o in previous['installed']],axis=0)
    within=bool(np.all((delta>=[-bounds[0],-bounds[4]])&(delta<=[bounds[1],bounds[5]])))
    saved=previous['alignment']['current']
    assert obs['code'].replace(' ','-')==poses['code'].replace(' ','-')==code
    targets=np.array([q['observed']for q in obs['points']if q['name']=='mirrors'])
    assert targets.shape==(2,2)
    predicted=[]
    for j,method in enumerate(('reference','wheelFit')):
        cam=poses['oblique'][method]['lens']
        def metric(adjust):
            projections=[project(cam,sample(p)[0].reshape(-1,3)+adjust)for p in shells]
            centres=[.5*(q.max(0)+q.min(0))for q in projections]
            return float(np.linalg.norm(centres-targets,axis=1).mean())
        assert abs(metric(0.)-saved[1+j])<.15
        predicted.append(round(metric([*delta,0.]),3))
    note=dict(observations=marks,photo=picture.name,sha256=sha(picture),box=[int(x),int(y),140,70],
              nearFarMeanPx=np.linalg.norm(errors,axis=1).mean().round(3).item(),
              requiredMm=delta.round(2).tolist(),marginsMm=bounds.tolist(),within=within,
              fixedObliquePx=saved[1],wheelObliquePx=saved[2],translatedObliquePx=predicted)
    return img,note


def report(root,work):
    check=work/'checks'/'Reflectors.json'
    board=work/'audit'/'Reflectors.webp'
    assert work.name=='latest'and root.name=='Forebody'and work==work.resolve()
    optical=root.parent/'Track'/'Checks'/'Mirrors.json'
    optical_note=get(optical)
    ref=work.parent/'shared'/'reference'
    for tag,digest in optical_note['inputs'].items():
        assert sha(optical.with_name(tag+'.json'))==digest
    sides=get(HERE/'bahrain.json')['studies']
    old=get(check) if check.is_file()else None
    out=Image.new('RGB',(1920,1550),INK)
    g=ImageDraw.Draw(out)
    def text(x,y,v,n=23,tone=LIGHT,face='regular'):
        g.text((x,y),v,font=style(n,face),fill=tone)
    text(50,36,'后视镜与 Halo 的相对位置',41,LIGHT,'bold')
    text(50,104,'前后轮心固定机位。空心框按模型外壳投影，十字标出实拍可见部分的中心。读数以原照片像素为单位。',23,GREY)
    text(1540,44,'近侧',27,MINT,'bold')
    text(1660,44,'远侧',27,ORANGE,'bold')
    text(1780,48,'2026',26,GREY,'mono')
    records={}
    obs,poses=[get(optical.with_name(tag+'.json'))['cars']for tag in ('Angles','WheelPose')]
    for i,c in enumerate(GRID):
        code=c.code.replace(' ','-')
        study,=[s for s in sides if s['id']==c.id]
        img,r=assess(c,study,optical_note['cars'][code],ref,obs[i],poses[i])
        signed=get(root/'Checks'/(code+'-Under.json'))['evidence']
        assert signed['file']==r['photo'] and signed['sha256']==r['sha256']
        records[code]=r
        x,y=50+(i%2)*930,187+(i//2)*220
        g.line((x,y-16,x+888,y-16),fill='#3a4148',width=2)
        out.paste(img.resize((364,182),Image.Resampling.LANCZOS),(x,y))
        for j,pair in enumerate(r['observations']):
            tint=(MINT,ORANGE)[j]
            lo,hi=(np.asarray(pair['model']).reshape(2,2)*2.6+[x,y])
            g.rectangle([tuple(lo),tuple(hi)],outline=tint,width=2)
            a,b=centre(np.array(pair['visible']))*2.6+[x,y]
            for t,width in (('#101216',5),(tint,2)):
                g.line((a-9,b,a+9,b),fill=t,width=width)
                g.line((a,b-9,a,b+9),fill=t,width=width)
        text(x+395,y+1,code,31,SWATCH[code],'mono')
        text(x+395,y+47,'侧照双中心平均偏差',22)
        text(x+701,y+47,'%5.1f px'%r['nearFarMeanPx'],24,LIGHT,'mono')
        text(x+395,y+86,'斜前照按轮胎定姿',22)
        text(x+701,y+86,'%5.1f px'%r['wheelObliquePx'],24,LIGHT,'mono')
        text(x+395,y+126,'按侧照平移后，斜前照误差',21,GREY)
        text(x+701,y+126,'%5.1f px'%r['translatedObliquePx'][1],24,GREY,'mono')
    for i,l in enumerate(('同一侧照里，两面镜子可能部分重叠。','上表的两个机位分别使用原照片的像素尺度。','第三行只试算平移，沿用第二行的机位。','本轮保留支座位置，独立校正两面镜片的反射。')):
        text(995,1301+i*42,l,23,LIGHT if i==3 else GREY)
    n=sum(r['within']for r in records.values())
    result=dict(file=board.name,source=sha(optical),script=sha(Path(__file__)),cars=records,
                sha256=publish(board,out,old['sha256']if old else None))
    write_json(check,result)
    assert sha(board)==get(check)['sha256']
    print('Dual centres',len(records),'within translation limits',n)


if __name__=='__main__':
    import sys
    assert __debug__
    report(*map(Path,sys.argv[1:]))
