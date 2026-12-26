"""Matched AMR26 shoulder plates and physical shell sections, without packaged photos."""
from pathlib import Path
import argparse
import json
import math
import os

from track_r26_review import digest,read,stamp


HERE=Path(__file__).resolve().parent
VIEWS=('survey','opposite','rear','clay','zebra','wire')
BOXES={'survey':(959,816,1060),'opposite':(2090,718,1120)}


def frame_sources(kit):
    out={}
    for key,region in BOXES.items():
        d=kit[key]
        assert d['url'].startswith('https://media.formula1.com/')
        out[key]=dict(width=d['frame'][0],height=d['frame'][1],
                      box=list(region),source=d['url'],photo=d['sha256'])
    return out


def statistics(kit):
    turns=[]
    for (x,a),(y,b),(z,c),(w,d) in zip(kit['sections']['before'],kit['sections']['after'],
            kit['returns']['before'],kit['returns']['after'],strict=True):
        assert x==y==z==w and len(a)==len(b)==len(c)==len(d)==192
        turns.append([x,a,b,c,d])
    curve=kit['survey']
    opp=kit['opposite']
    data=[['百叶两端',16,curve,'mae'],['远侧超出量',9,curve,'meanOver'],
          ['对侧轮廓',8,opp,'maePx'],['下沿缺口',2,opp,'lowerBoundPx']]
    measurements=[[label,n,d['before'][key],d['after'][key]] for label,n,d,key in data]
    clear=min(min(d['bladeGaps'])for d in kit['mounts'].values())
    errors=[abs(a['after']-a['y' if a['mode']=='yMin' else 'x'])
            for a in opp['anchors'] if a['mode']!='xAtLeast']
    return dict(cuts=turns,measurements=measurements,clearance=clear,residual=max(errors))


def local_grid(path,frames,photos,images):
    # This comparison page stays private. Use a single small contact sheet
    # instead of caching additional copies of reference photographs.
    from PIL import Image,ImageDraw,ImageFont
    edge=672
    h=round(edge*.625)
    page=Image.new('RGB',(edge*3+48,h*2+144),'#f5f4f0')
    draw=ImageDraw.Draw(page)
    fonts=Path(os.environ.get('WINDIR','.'))/'Fonts'
    font=ImageFont.truetype(str(fonts/'msyh.ttc'),23) if (fonts/'msyh.ttc').exists() else ImageFont.load_default(23)
    def title(y,x,title,colour='#171819'):
        draw.text((x,y),title,fill=colour,font=font)
    for j,label in enumerate(['实拍','原版','巴林试装']):
        title(10,17+j*(edge+8),label)
    for i,(key,txt) in enumerate(zip(BOXES,['高机位    /    俯视肩部与百叶','对侧    /    仅核对轮廓'])):
        y=56+i*(h+47)
        title(y,16,'AMR26    /    '+txt,'#00675d')
        info=frames[key]
        source=photos[key]
        assert digest(source)==info['photo']
        with Image.open(source) as im:
            cx,cy,width=info['box'];height=width*.625
            region=(cx-width/2,cy-height/2,cx+width/2,cy+height/2)
            image=im.convert('RGB').resize((edge,h),Image.Resampling.LANCZOS,box=region)
        page.paste(image,(16,y+36))
        for j,photo in enumerate(images[key]):
            page.paste(photo.resize((edge,h),Image.Resampling.LANCZOS),(16+(j+1)*(edge+8),y+36))
    page.save(path,'WEBP',quality=93,method=5)


def build(track,study,local=None,ref=None):
    from PIL import ImageChops,ImageStat
    proof=read(study/'AMR26-study.json')
    kit=read(track/'Checks/AMR26-Vents.json')
    assert proof['glb']==kit['modelGLB'] and proof['step']==kit['step']
    assert proof['kit']==digest(track/'Checks/AMR26-Vents.json')
    assert all(digest(HERE/k)==v for k,v in proof['sources'].items())
    width,height=proof['width'],proof['height']
    frames=frame_sources(kit)
    images={}
    local_pics={}
    for view in VIEWS:
        item=proof['views'][view]
        images[view]={}
        pair=[]
        for state in ('before','after'):
            source=study/f'AMR26-study-{view}-{state}.png'
            images[view][state],photo=stamp(source,item['images'][state],width,height)
            pair.append(photo)
        delta=ImageStat.Stat(ImageChops.difference(*pair)).mean
        score=round(sum(delta)/3,5)
        assert math.isfinite(score) and score>.08,(view,score)
        item['meanChange']=score
        if view in BOXES:
            assert item['calibration']['crop']==frames[view]['box']
            assert item['calibration']['lens']==kit[view]['lens']
            local_pics[view]=pair
        print(view,score,flush=True)
    data=dict(width=width,height=height,images=images,frames=frames,proof=proof,**statistics(kit))
    text=json.dumps(data,separators=(',',':'),ensure_ascii=False,allow_nan=False).replace('</','<\\/')
    page=(HERE/'track_amr_review.html').read_text(encoding='utf8').replace('@@DATA@@',text)
    dest=track/'AMR26-Vents.html'
    swap=dest.with_suffix('.pending')
    swap.write_bytes(page.encode())
    swap.replace(dest)
    if local:
        assert ref is not None and local.resolve().parent!=track.resolve()
        photos={key:ref/kit[key]['photo'] for key in BOXES}
        local_grid(local,frames,photos,local_pics)
    print(dest,dest.stat().st_size,'bytes')


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('track',type=Path)
    cli.add_argument('study',type=Path)
    cli.add_argument('--local',type=Path)
    cli.add_argument('--reference',type=Path)
    opt=cli.parse_args()
    build(opt.track,opt.study,opt.local,opt.reference)
