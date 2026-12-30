"""Three camera pairs, then inspection passes for the A526 removable vanes."""
import json
import os
from pathlib import Path
import sys

import numpy as np
from PIL import Image,ImageDraw

from forebody_joint_plate import sha,get,style,publish,write_json,remove_sources,SWATCH,LIGHT,GREY,INK


def plate(root,work,item):
    target=work/'audit/A526-HornsStudy.webp'
    receipt=work/'checks/A526-HornsStudy.json'
    assert all(not p.exists() and not p.is_symlink() and p.resolve()==p for p in (target,receipt))
    src=item['sources']
    assert item['code']=='A526' and sha(root/'A526-Horns.blend')==src['library']
    assert sha(root/'Checks/A526-HornsStudio.json')==src['studio']
    part=root/'Checks/A526-Horns.json'
    assert sha(part)==src['drawing']
    drawdata=get(part)
    assert sha(root/drawdata['file'])==drawdata['sha256']
    survey=drawdata['survey']
    files,notes,images,changes={},{},{},{}
    directory=work/'profile'
    for label,view in item['shots'].items():
        assert len(view['frames'])==2
        for i,frame in enumerate(view['frames']):
            p=directory/f'Horn-{label}-{i}.png'
            note=p.with_suffix('.json')
            assert frame['file']==p.name and frame['sha256']==sha(p) and frame['note']==sha(note)
            key=dict(sources=src,index=i,label=label,rig=view['rig'])
            assert get(note)==dict(signature=key,sha256=frame['sha256'])
            files[p.name]=frame['sha256']
            notes[note]=frame['note']
            with Image.open(p) as picture:
                assert picture.size==(1536,768)
                images[label+str(i)]=picture.convert('RGB')
        a,b=[np.asarray(images[label+str(i)],'i') for i in (0,1)]
        change=abs(a-b).max(2)
        # The region comes from the actual traced edges in source pixels.
        k=label if label in item['references'] else 'Alternate'
        ratio=1536/item['references'][k]['size'][0]
        r=survey['views'][k]
        offset=np.asarray(r['crop'][:2])-item['references'][k]['rect'][:2]
        counts=[]
        for picks in r['picks']:
            q=(np.array(picks)+offset)*ratio
            x,y=np.floor(q.min(0)).astype('i')
            w,h=np.ceil(q.max(0)).astype('i')
            region=change[y:h,x:w]
            count=int((region>12).sum())
            assert region.size>2000 and count>region.size*.025,(k,label,count)
            counts.append(count)
        changes[label]=counts
    assert len(files)==len(notes)==len(images)==12
    for key,record in item['references'].items():
        p=work.parent/'shared/reference'/record['photo']
        assert p.parent==work.parent/'shared/reference' and p.resolve()==p and sha(p)==record['sha']
        with Image.open(p) as picture:
            crop=picture.convert('RGB').crop(record['rect'])
        assert list(crop.size)==record['size']
        images[key+'Photo']=crop
    canvas=Image.new('RGB',(3540,3408),INK)
    draw=ImageDraw.Draw(canvas)
    tint=SWATCH['A526']
    cells={}
    def label_at(x,y,s,n=30,ink=GREY,bold=False):
        font=style(n,'bold' if bold else 'regular')
        assert x+draw.textlength(s,font=font)<canvas.width-23
        draw.text((x,y),s,font=font,fill=ink)
    def panel(k,x,y):
        im=images[k]
        assert im.width==2*im.height
        canvas.paste(im.resize((1140,570),Image.Resampling.LANCZOS),(x,y))
        cells[k]=[x,y,1140,570]
    label_at(36,27,'A526    /    进气口肩翼',53,LIGHT,True)
    label_at(1200,43,'三组固定机位    ·    下方为同一仰视机位的曲面检测',32,tint,True)
    for col,name in enumerate(('实拍局部','原件','后掠肩翼')):
        label_at(36+1164*col,125,name,31,LIGHT)
    for row,k in enumerate(('Primary','Alternate','Wide')):
        y=184+row*614
        for col,suffix in enumerate(('Photo','0','1')):
            panel(k+suffix,36+1164*col,y)
    for col,(k,kind) in enumerate((('Clay','白模'),('Zebra','反射线'),('Wire','轮廓线框'))):
        x=36+1164*col
        label_at(x,2039,kind+'   /   原件',30,LIGHT)
        panel(k+'0',x,2094)
        label_at(x,2692,kind+'   /   后掠肩翼',30,tint)
        panel(k+'1',x,2746)
    a,b=(survey['stats'][k] for k in ('before','after'))
    s=(f"三张照片共 {a['marks']} 个轮廓点。按固定相机座和镜头定位，偏差 {a['meanPx']:.1f} → {b['meanPx']:.1f} px。"
       f"沿用整车取景为 {a['rawPx']:.1f} → {b['rawPx']:.1f} px。照片参与拟合。")
    label_at(36,3344,s,29)
    item.update(file=target.name,sha256=publish(target,canvas),cells=cells,dimensions=list(canvas.size),
                changedPixels12=changes,stats=survey['stats'])
    write_json(receipt,item)
    assert get(receipt)['sha256']==sha(target)
    assert all(p.parent==directory and p.resolve()==p and not p.is_symlink() and sha(p)==h for p,h in notes.items())
    remove_sources(directory,files)
    for note in notes:
        note.unlink()
    print('A526 paired exposures',changes,flush=True)


if __name__=='__main__':
    root,work=[Path(p).resolve() for p in sys.argv[1:]]
    assert __debug__ and root.name=='Forebody' and work==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    plate(root,work,json.loads(sys.stdin.buffer.read()))
