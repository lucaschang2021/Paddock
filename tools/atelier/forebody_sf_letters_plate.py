"""Two sides of the SF-26 intake. Preserve the original installed-camera views."""
import os
from pathlib import Path
import sys

import numpy as np
from PIL import Image,ImageDraw

from forebody_joint_plate import LIGHT, GREY, INK, style
from forebody_pair_plate import pairs, deliver


def compare(work, publish_final):
    proofs,frames,notes,report,sources=pairs(work,'SF-26','Ferrari','OP',publish_final)
    rows=[]
    for key in 'OP':
        frame=report[key]
        a,b=(frame[k]['proof'] for k in ('before','after'))
        assert frame['info']['shade']==int(key=='O')
        assert a['seen']<b['seen']==14
        for p in (a,b):
            errors=[np.linalg.norm(np.subtract(v['render'],v['photo'])) for v in p['probes']]
            assert len(errors)==14 and abs(np.mean(errors)-p['mean'])<.001
            assert p['seen']==sum(v['visible']for v in p['probes'])
        assert [v['photo']for v in a['probes']]==[v['photo']for v in b['probes']]
        assert b['mean']<.10*a['mean']
        # A second gate on the actual photo exposure. A material can be
        # geometrically unoccluded and still disappear under a specular edge.
        x,y,r,s=frame['info']['rect']
        values=[]
        for image in proofs[key]:
            f=np.asarray(image.convert('L'))
            pitch=image.width/(r-x)
            samples=[]
            for v in b['probes']:
                px,py=v['render']
                u,w=round((px-x)*pitch),round((py-y)*pitch)
                rad=max(2,round(pitch*(2.7 if key=='O' else 4)))
                patch=f[w-rad:w+rad+1,u-rad:u+rad+1]
                assert patch.shape==(rad*2+1,rad*2+1)
                samples.append(np.percentile(patch,90)-np.percentile(patch,10))
            values.append(round(float(np.median(samples)),1))
        frame['contrast']=values
        if publish_final:
            assert values[2]>35 and values[2]>values[1]+15
        rows.append(f"字标点可见数    {a['seen']} / 14  →  {b['seen']} / 14"
                    f"           字标平均投影偏差    {a['mean']:.1f}  →  {b['mean']:.1f} px")
        print(key,rows[-1],values)
    if not publish_final:
        return
    sheet=Image.new('RGB',(3516,2150),INK)
    draw=ImageDraw.Draw(sheet)
    cells={}
    accent='#fe8c7b'
    def label(x,y,text,size=29,fill=LIGHT,bold=False):
        face=style(size,'bold' if bold else 'regular')
        assert x+draw.textlength(text,font=face)<sheet.width-26
        draw.text((x,y),text,fill=fill,font=face)
    label(30,22,'SF-26    /    进气口两侧的字标',46,LIGHT,True)
    label(2120,37,'保持小翼、镜座、照明和机位不变    ·    调整贴花与油墨',32,accent)
    for i,name in enumerate(('实拍','原位置','曲面重新定位')):
        label(30+i*1156,110,name,32,GREY)
    for j,key in enumerate('OP'):
        top=169+923*j
        for col,source in enumerate(proofs[key]):
            left=30+col*1156
            size=(1144,round(source.height*1144/source.width))
            tile=source.resize(size,Image.Resampling.LANCZOS)
            sheet.paste(tile,(left,top))
            cells[key+str(col)]=[left,top,*tile.size]
        label(31,top+848,('左侧 · 黄色识别带','右侧 · 黑色识别带')[j]+'          '+rows[j],30)
    label(30,2018,'模型复核    /    按原片中的字角和笔画测量，左右侧各 14 点。平均偏差包含被遮挡字角的几何投影。',31,accent,True)
    label(30,2086,'两张照片均用于定位。O、P 采用局部材质。警示图案依照片近似，紧固件为凹凸着色，不改动装车几何。',27,GREY)
    deliver(work,'SF-26-LettersStudy','SF-26',__file__,sheet,cells,frames,notes,report,sources)


if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    assert __debug__ and folder==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    assert sys.argv[2] in ('check','publish')
    compare(folder,sys.argv[2]=='publish')
