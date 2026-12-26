"""Portable paired plates from the two frozen inspection passes.

Build a contact print and two in-register WebP sheets per chassis. Each
row is generated from the original pair; do not retouch or register either
side independently. No third-party photographs or copies of the meshes.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from PIL import Image,ImageDraw,ImageFont
from pack_track import WHITE_DETAILS


# A per-team place to begin, followed by common views for direct comparison.
TEAMS={
    'mercedes':('梅赛德斯','roll','CAMERA POD'),
    'ferrari':('法拉利','roll','AIRBOX'),
    'mclaren':('迈凯伦','joint','BULKHEAD'),
    'redbull':('红牛','waist','COKE BOTTLE'),
    'aston_martin':('阿斯顿·马丁','cowl','SHOULDER'),
    'alpine':('Alpine','drive','ROCKER'),
    'williams':('威廉姆斯','nose','NOSE'),
    'rb':('小红牛','nose','NOSE'),
    'haas':('哈斯','nose','NOSE'),
    'audi':('奥迪','waist','WAIST'),
    'cadillac':('凯迪拉克','inlet','INLET'),
}
LABEL={'side':'正侧','fore45':'斜前','nose':'鼻锥','roll':'进气口与相机','inlet':'下切',
       'joint':'鼻梁接缝','caliper':'制动','drive':'尾翼摇臂','cowl':'机盖','waist':'腰线',
       'exit':'扩散器','beacon':'尾灯','front':'正前','rear45':'斜后','top':'正顶',
       'cockpit':'座舱','hinge':'尾翼铰链','hub':'轮毂','edge':'底板边缘','link':'悬架'}
# The same order enables direct comparisons without loading a second atlas row
# at an unrelated vertical offset. A sheet decodes to at most 16 megapixels.
FORM=('side','fore45','rear45','nose','joint','inlet','waist','cowl','roll','drive')
DETAIL=('front','top','cockpit','link','hub','caliper','edge','exit','hinge','beacon')
CUTS=('fore45','nose','joint','inlet','waist','cowl','roll','drive','cockpit','edge')
GROUPS=(('form',FORM,'clay'),('assembly',DETAIL,'clay'),
        ('lines',CUTS,'zebra'),('wire',CUTS,'wire'))
assert set(FORM).isdisjoint(DETAIL) and set(FORM+DETAIL)==set(LABEL)
assert set(CUTS)<=set(LABEL)
WIDTH=1160
RESIZE=Image.Resampling.LANCZOS


def getfont(size):
    for path in ('C:/Windows/Fonts/arialbd.ttf','DejaVuSans-Bold.ttf',
                 '/System/Library/Fonts/Helvetica.ttc'):
        try:return ImageFont.truetype(path,size)
        except OSError:pass
    return ImageFont.load_default(size=size)


def digest(file):
    h=sha256()
    with file.open('rb') as f:
        for block in iter(lambda:f.read(1<<20),b''):h.update(block)
    return h.hexdigest()


def pair(root,code,key,mode):
    plates=[]
    for state in ('before','after'):
        with Image.open(root/state/f'{code}-{key}-{mode}.webp') as src:
            plates.append(src.convert('RGB'))
    a,b=plates
    assert a.size==b.size and a.width>=WIDTH
    h=round(WIDTH*a.height/a.width)
    sheet=Image.new('RGB',(WIDTH*2,h))
    for i,image in enumerate(plates):sheet.paste(image.resize((WIDTH,h),RESIZE),(i*WIDTH,0))
    return sheet


def gather(root,dest,code,name,views):
    rows=[]
    top=0
    for key,mode in views:
        src=pair(root,code,key,mode)
        rows.append((key,mode,top,src))
        top+=src.height
    assert WIDTH*2*top<=16000000
    stack=Image.new('RGB',(WIDTH*2,top))
    cards=[]
    for key,mode,y,img in rows:
        stack.paste(img,(0,y))
        label=LABEL[key]
        cards.append(dict(label=label,k=key,mode=mode,y=y,h=img.height))
    filename=code+'-'+name+'.webp'
    stack.save(dest/filename,quality=93,method=4)
    return dict(file=filename,w=WIDTH,h=top,rows=cards)


def optics_sheet(dest):
    """One print from the actual orthographic stills. No zoom or output crop."""
    report=json.loads((dest/'Details.json').read_bytes())['cars']
    names={
        'W17':'Twin Pitot probes','SF-26':'Front caliper and bleed screw',
        'MCL40':'Wing hinge pin and thrust washer','RB22':'Sidewall mould marks',
        'AMR26':'Shoulder louvres','A526':'Rear flap rocker and bushing',
        'FW48':'Mirror and support','VCARB-03':'Nose pylon seat',
        'VF-26':'Quick-release catch','R26':'Camera lens bezel','MAC-26':'Rear centre lock'}
    if set(report)!=set(names):raise ValueError('Incomplete macro set')
    w,h,gap,margin,header,leading=780,468,24,64,166,575
    paper=Image.new('RGB',(2*margin+3*w+2*gap,header+4*leading+32),'#f3f2ef')
    ink='#191a1c'
    muted='#535655'
    draw=ImageDraw.Draw(paper)
    cjk=next((p for p in ('C:/Windows/Fonts/msyhbd.ttc','/System/Library/Fonts/PingFang.ttc',
                          '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc') if Path(p).is_file()),None)
    def label(x,y,text,size,col=ink,anchor='lm',zh=False):
        font=ImageFont.truetype(cjk,size) if cjk and zh else getfont(size)
        draw.text((x,y),text,font=font,anchor=anchor,fill=col)
    label(margin,82,'PADDOCK',61)
    label(margin+332,87,'机械微距' if cjk else 'ASSEMBLY',44,zh=True)
    label(paper.width-margin,89,'2026    /    ATELIER         11    CHASSIS',29,anchor='rm')
    for i,(code,en) in enumerate(names.items()):
        m=report[code]
        shot=m['shot']
        path=dest/m['image']
        if path.name!=code+'-micro.png' or digest(path)!=m['sha256']:raise ValueError(path)
        x=margin+(w+gap)*(i%3)
        y=header+leading*(i//3)
        with Image.open(path) as img:
            if img.width*h!=w*img.height:raise ValueError('Macro crop changed')
            paper.paste(img.convert('RGB').resize((w,h),RESIZE),(x,y))
        label(x,y+h+40,code,28)
        caption=shot['caption'] if cjk else en
        if shot.get('cutaway'):caption+=' *'
        label(x+158,y+h+40,caption,23,muted,zh=bool(cjk))
        span=shot['widthMM']
        # A single scale line at each image's native orthographic projection.
        mm=10 if span<120 else 15 if span<160 else 20 if span<260 else 30 if span<380 else 50
        length=round(w*mm/span)
        x1=x+w-1
        line=y+h+40
        label(x1-length-12,line+1,str(mm)+' mm',21,ink,'rm')
        draw.line((x1-length,line,x1,line),fill=ink,width=3)
        for tick in (x1-length,x1):draw.line((tick,line-8,tick,line+8),fill=ink,width=2)
    x=margin+2*(w+gap)
    draw.line((x,y,x+w,y),fill=ink,width=3)
    label(x,y+82,'正交投影' if cjk else 'ORTHOGRAPHIC VIEWS',38,zh=True)
    notes=(('各图下方标尺表示与成像面平行的长度。',
            '* 两处剖视仅临时隐藏遮挡件。',
            '法拉利移开左前轮的外侧组件。',
            '迈凯伦移开左前翼端板和第一襟翼外段。') if cjk else
           ('Each bar measures length parallel to its image plane.',
            '* Two cutaways hide parts only for this exposure.',
            'SF-26   Outer left front wheel assembly hidden.',
            'MCL40   Left endplate and outer flap segment hidden.'))
    for i,note in enumerate(notes):
        label(x,y+166+64*i,note,27,muted,zh=bool(cjk))
    label(x,y+451,'WHITE SERIES     /     BLENDER    5.2',23)
    paper.save(dest/'Details.jpg',quality=94,subsampling=0,optimize=True)


def print_sheet(dest,examples):
    # Two columns of registered pairs. Both halves always have the same crop.
    w,h=1400,416
    gutter,pad=52,86
    paper=Image.new('RGB',(2*w+gutter+2*pad,2*pad+130+6*h),'#F1F0EC')
    ink='#18191A'
    draw=ImageDraw.Draw(paper)
    def mark(x,y,txt,size,col=ink,align='la'):
        draw.text((x,y),txt,font=getfont(size),anchor=align,fill=col)
    mark(pad,69,'FORM STUDY    /    2026',56)
    mark(paper.width-pad,97,'PADDOCK     +     11 CHASSIS      /      WHITE SERIES',24,ink,'ra')
    for i,(code,label,src) in enumerate(examples):
        x=pad+(i%2)*(w+gutter)
        y=pad+114+(i//2)*h
        draw.line((x,y,x+w,y),fill=ink,width=2)
        mark(x,y+12,f'{i+1:02d}     {code}     /     {label}',28)
        mark(x+w//2-14,y+14,'BEFORE',24,ink,'ra')
        mark(x+w-14,y+14,'AFTER',24,ink,'ra')
        ww=(w-8)//2
        hh=round(src.height*ww/WIDTH)
        img=src.resize((2*ww,hh),RESIZE)
        hh=min(327,hh)
        sy=(img.height-hh)//2
        for side in range(2):
            paper.paste(img.crop((side*ww,sy,(side+1)*ww,sy+hh)),(x+side*(ww+8),y+60))
    x+=w+gutter
    draw.line((x,y,x+w,y),fill=ink,width=2)
    mark(x,y+27,'SAME CAMERA   /   SAME LIGHT',33)
    mark(x,y+102,'Open Index.html for the complete views and reflection lines.',29)
    mark(x,y+160,'Static model reconstructed from photographs. Dimensions in mm.',29)
    mark(x,y+286,'ATELIER     /     SURFACING',28,'#626664')
    paper.save(dest/'Comparison.jpg',quality=96,subsampling=0,optimize=True)


def build(audit,dest,proof):
    script=Path(__file__)
    record=json.loads(script.with_name('side_review.json').read_bytes())
    measured=json.loads((dest/'Measurements.json').read_bytes())
    metrics={t['code']:t for t in measured['cars']}
    refs=json.loads((script.resolve().parents[2]/'assets_ref/index.json').read_bytes())['teams']
    rows=[]
    examples=[]
    setups={}
    studies={} if proof else json.loads((dest/'Details.json').read_bytes())['cars']
    for identity,(label,focus,category) in TEAMS.items():
        code=refs[identity]['model']
        qa=metrics[code]
        tag,caption=WHITE_DETAILS[code]
        macro=code+'-'+tag+'.png'
        a,b=[json.loads((audit/state/(code+'.json')).read_bytes()) for state in ('before','after')]
        r=json.loads((dest/(code+'.json')).read_bytes())
        assert r['source']==b['meshHash']==qa['whiteGeometry'] and r['count']==b['parts']==qa['parts']
        assert r['nonManifold']==r['nonPositiveVolume']==0 and len(a['views'])==len(b['views'])==20
        for view,v in a['views'].items():
            setup=setups.setdefault(view,v['cameraAndLight'])
            assert b['views'][view]['cameraAndLight']==v['cameraAndLight']==setup
            assert all(model['views'][view]['geometry']==model['meshHash'] for model in (a,b))
        assert set(a['views'])==set(LABEL)
        assert focus in FORM
        layers=[]
        for stem,keys,mode in GROUPS:
            layer=gather(audit,dest,code,stem,[(k,mode) for k in keys])
            for row in layer['rows']:row['registration']=setups[row['k']]
            layers.append(layer)
        examples.append((code,category,pair(audit,code,focus,'clay')))
        hero=dest/(code+'.png')
        images=[s['file'] for s in layers]
        micro=studies.get(code,{})
        if not proof:
            with Image.open(hero) as image:
                assert image.width>=2880 and image.height>=1300
                image.verify()
            with Image.open(dest/macro) as image:
                assert image.width>=1920
                image.verify()
            image_name=code+'-micro.png'
            assert micro['image']==image_name and micro['source']==digest(dest/(code+'.blend'))
            assert digest(dest/image_name)==micro['sha256'] and micro['samples']>=96
            sight=micro['sight']
            assert 0<sight['visible']<=sight['probes'] and sight['visible']>=.12*sight['probes']
            assert bool(micro['shot'].get('cutaway'))==(code in ('SF-26','MCL40'))
            with Image.open(dest/image_name) as image:
                assert image.width>=1920 and list(image.size)==micro['shot']['pixels']
                image.verify()
            images.extend((hero.name,macro,code+'.blend',code+'.json',image_name))
        rows.append(dict(name=label,code=code,focus=LABEL[focus],team=identity,forms=layers,start=FORM.index(focus),
                         macro=macro,caption=caption,photo=qa['photo'],skins=qa['skins'],
                         optics=micro.get('shot'),tread=micro.get('tyres'),
                         probes=qa['curvatureProbes'],wing=qa['frontWingMM'],mirror=qa['bilateral'],
                         fore=qa['configuration']['movingFrontProfiles'],rod=qa['configuration']['frontRod'],
                         measured=dict(count=r['count'],quads=r['quads'],bevels=r['bevels'],
                                       width=round(b['widthMM'],2),axle=round(b['wheelbaseMM'],1)),
                         edits=record[identity]['changes'][-2:],
                         files={file:digest(dest/file) for file in images}))
        print(code,focus,[len(s['rows']) for s in layers],flush=True)
    print_sheet(dest,examples)
    if not proof:optics_sheet(dest)
    publish_index(rows,script,dest,proof)


def check_study(path,width,height,count):
    """Read the actual JPEG tiles without relying on file-origin canvas access."""
    from PIL import ImageChops,ImageStat
    with Image.open(path) as image:
        cols=[width]*3+([432] if count==4 else [])
        assert image.size==(369+sum(2*w+32 for w in cols),464+11*(height+22))
        for i in range(11):
            x,y=350,340+i*(height+22)
            for w in cols:
                left,right=[image.crop((u,y,u+w,y+height)).convert('L') for u in (x,x+w+4)]
                for tile in left,right:
                    lo,hi=tile.getextrema()
                    assert hi-lo>32,(path.name,i,x,'empty')
                change=ImageStat.Stat(ImageChops.difference(left,right)).mean[0]
                assert change>.05,(path.name,i,x,'identical tiles')
                x+=2*w+32


def publish_index(rows,script,dest,proof):
    if not proof:
        poses=json.loads((dest/'Actuation.json').read_bytes())['cars']
        assert set(poses)=={r['code'] for r in rows}
        for row in rows:
            code=row['code']
            p=poses[code]
            assert p['source']==row['files'][code+'.blend']
            links=p['links']
            row['rodAngle']=[links[i]['outwardDegrees'] for i in (0,2)]
            row['trimSpan']=p['activeSpanMM']['Trim flap']
            row['mast']=[p['cameraWidthMM'],p['intakeBodyWidthMM']]
    # These images already contain all eleven matched views. Keep one copy
    # of each on disk and expose only the requested pair in the browser.
    if not proof:
        fore=json.loads((dest.parent/'Checks'/'Forebody.json').read_bytes())
        assert list(fore['cars'])==[r['code'] for r in rows]
        assert fore['sections'][4]==-292
        for name,w,h,n in [('Roots',648,360,3),('Halos',648,270,4),('Pitots',552,366,3),('Seats',720,350,3)]:
            f=name+'.jpg'
            check_study(dest/f,w,h,n)
            assert digest(dest/f)==fore['sheets'][f]['sha256']
        for row in rows:
            r=fore['cars'][row['code']]
            row['sleeveExposed']=r['sleeveExposed']
            row['focusStudy']=[
                [s['depth'][4],s['upper']['meanPx'],s['halo']['meanPx'],len(s['probes'])]
                for s in (r['prior'],r['current'])]
    html=script.with_suffix('.html').read_text('utf8')
    data=json.dumps(rows,ensure_ascii=False,separators=(',',':'))
    (dest/'Index.html').write_text(html.replace('__CARS__',data).replace('__PROOF__',json.dumps(proof)),encoding='utf8')
    print('Chassis',len(rows),'pairs',sum(len(sheet['rows']) for r in rows for sheet in r['forms']))


if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('audit',type=Path)
    parser.add_argument('white',type=Path)
    parser.add_argument('--proof',action='store_true',help='Diagnostic preview before final Cycles stills')
    args=parser.parse_args()
    build(args.audit,args.white,args.proof)
