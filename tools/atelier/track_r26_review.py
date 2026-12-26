"""Portable, offline split proof for the two R26 moulds. No photos packaged."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import argparse
import json
import math
import os



HERE=Path(__file__).resolve().parent
VIEWS=('angle','survey','rear','clay','zebra','wire')
BOXES={'angle':(994,868,910),'survey':(1354,867,1430),'rear':(1542,1322,1100)}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(file):
    return json.loads(file.read_bytes())


def statistics(kit,rear):
    marks=[]
    for k,title in zip(('angle-L','survey-L','survey-R'),('斜前','高机位左边缘','高机位右边缘')):
        q=kit['outline'][k]
        marks.append([title,len(q['marks']),*q['mae768']])
    marks.append(['斜后红银交界',9,*rear['poses'][0]['sideMAE']])
    turns=[pose['sideMAE'][1] for pose in rear['poses'][1:]]
    cuts=[]
    for old,new in zip(*(kit['skins'][stage]['cuts'] for stage in ('before','after')),strict=True):
        assert old['station']==new['station']
        cuts.append([old['station'],old['yz'],new['yz']])
    clearance=min(side['after'][16] for side in kit['mounts'].values())
    return dict(measurements=marks,range=[min(turns),max(turns)],cuts=cuts,clearance=clearance)


def stamp(path,expected,width,height):
    from PIL import Image,ImageStat
    assert digest(path)==expected
    with Image.open(path) as im:
        assert im.size==(width,height)
        im=im.convert('RGB')
        assert max(ImageStat.Stat(im).stddev)>6
        dst=BytesIO()
        im.save(dst,'WEBP',quality=94,method=5,exact=True)
        return 'data:image/webp;base64,'+b64encode(dst.getvalue()).decode(),im


def frame_sources(registry,rear):
    photos={p['usage']:p for p in registry['teams']['audi']['photographs']}
    frames={}
    for key,region in BOXES.items():
        width,height=(2700,1800) if key=='survey' else (3200,1800)
        if key=='rear':url,signature=rear['source'],rear['photo']
        else:
            record=photos['oblique' if key=='angle' else 'support']
            url,signature=record['url'],record['sha256']
        assert url.startswith('https://media.formula1.com/')
        frames[key]=dict(width=width,height=height,source=url,photo=signature,box=list(region))
    return frames


def local_grid(path,frames,photos,images):
    # This comparison page stays private. Use a single small contact sheet
    # instead of caching additional copies of reference photographs.
    from PIL import Image,ImageDraw,ImageFont
    edge=672
    h=round(edge*.625)
    page=Image.new('RGB',(edge*3+48,h*3+201),'#f5f4f0')
    draw=ImageDraw.Draw(page)
    fonts=Path(os.environ.get('WINDIR','.'))/'Fonts'
    font=ImageFont.truetype(str(fonts/'msyh.ttc'),23) if (fonts/'msyh.ttc').exists() else ImageFont.load_default(23)
    def title(y,x,title,colour='#171819'):
        draw.text((x,y),title,fill=colour,font=font)
    for j,label in enumerate(['实拍','原版','巴林试装']):
        title(10,17+j*(edge+8),label)
    for i,(key,txt) in enumerate(zip(BOXES,['斜前','高机位','后斜机位'])):
        y=56+i*(h+47)
        title(y,16,'R26    /    '+txt,'#b82519')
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
    proof=read(study/'R26-study.json')
    kit=read(track/'Checks/R26-Bahrain.json')
    rear=read(track/'Checks/R26-Rear.json')
    assert proof['glb']==kit['modelGLB'] and proof['step']==kit['step']
    assert proof['kit']==rear['kit']==digest(track/'Checks/R26-Bahrain.json')
    assert proof['station']==digest(track/'Checks/R26-Rear.json')
    assert all(digest(HERE/k)==v for k,v in proof['sources'].items())
    width,height=proof['width'],proof['height']
    registry=read(HERE.parent.parent/'assets_ref/index.json')
    frames=frame_sources(registry,rear)
    images={}
    local_pics={}
    for view in VIEWS:
        item=proof['views'][view]
        images[view]={}
        pair=[]
        for state in ('before','after'):
            source=study/f'R26-study-{view}-{state}.png'
            images[view][state],photo=stamp(source,item['images'][state],width,height)
            pair.append(photo)
        delta=ImageStat.Stat(ImageChops.difference(*pair)).mean
        score=round(sum(delta)/3,5)
        assert math.isfinite(score) and score>.08,(view,score)
        item['meanChange']=score
        if view in BOXES:local_pics[view]=pair
        print(view,score,flush=True)
    data=dict(width=width,height=height,images=images,frames=frames,proof=proof,**statistics(kit,rear))
    text=json.dumps(data,separators=(',',':'),ensure_ascii=False,allow_nan=False).replace('</','<\\/')
    page=(HERE/'track_r26_review.html').read_text(encoding='utf8').replace('@@DATA@@',text)
    dest=track/'R26-Bahrain.html'
    swap=dest.with_suffix('.pending')
    swap.write_bytes(page.encode())
    swap.replace(dest)
    if local:
        assert ref is not None and local.resolve().parent!=track.resolve()
        photos={'angle':ref/'gp-audi-4.webp','survey':ref/'bahrain-06-audi.webp','rear':ref/'gp-audi-6.webp'}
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
