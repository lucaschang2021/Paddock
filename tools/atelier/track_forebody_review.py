"""Private latest/audit/FrontStudy.html from the retained profile strips.

Use only with the paired root-capture.json and hoop-capture.json records in
latest/checks. The two previous-period WebP crops live in latest/proof.
Reference photos and final profiles stay in their original locations.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
from urllib.parse import quote

from PIL import Image
from track_review import SHEETS, projected_bands

HERE=Path(__file__).parent
info={
    'W17': ('梅赛德斯', '#1bbcaa',
        '鼻尖保持窄肩，黑色下缘向翼面延伸，双脚位置保留',
        '双臂平滑抬升，上弓叠两道窄翼，前柱由圆角接入护罩',
        '前轴附近的双探头，管长接近'),
    'SF-26': ('法拉利', '#e10600',
        '后半段保持厚实，向前收腹，下缘绕过前翼支座',
        '上弓中央微拱，两道窄翼贴着上缘转入弯道，前柱向下展宽',
        '两支探头垂直错开，较长的上探头略向下倾斜'),
    'MCL40': ('迈凯伦', '#f3871d',
        '中段向下移，保留鼻尖两级转折和下方细开口，翼脚保持原位',
        '前端内弧收紧，两道窄翼沿上弓伸展，整流罩贴着前柱下弯',
        '下探头较短，上探头向前伸出更多'),
    'RB22': ('红牛', '#3553ac',
        '黄色鼻背下方保持饱满，两根碳纤维支柱的落脚点按侧照重新定位',
        '后脚到前弓均匀抬升，前柱上方的外缘走长弧，内侧弧线逐渐收紧',
        '单支短探头，支杆上端向前偏'),
    'AMR26': ('阿斯顿·马丁', '#007f66',
        '从驾驶舱向前先走一小段近水平的冠面，随后逐渐下弯，支座保持原位',
        '双层窄翼贴着弓顶，前柱向下弯得更早，内缘形成相连的圆角',
        '基座落在前轴后方，单探头略向车头倾斜'),
    'A526': ('阿尔派', '#448ad9',
        '后段保持饱满，前段主要抬高鼻背，肩部回弯接入黑色底缘',
        '压低前弓，延长内侧回弯。上方保留两层有开缝的小翼',
        '较高的单探头，细颈与加长底座相接'),
    'FW48': ('威廉姆斯', '#3070dd',
        '靠近前轮处上下展开，前部下缘更厚，鼻尖保留缓坡',
        '上弓略抬，叠两道窄翼，内缘从上环渐收至前柱',
        '单探头低而长，管口向下偏'),
    'VCARB-03': ('小红牛', '#658bea',
        '前端鼻背与底面同时上抬，中段保留折线，底面到后段逐渐降低',
        '前弓横截面较饱满，内缘更陡，向下接到前柱根部',
        '改为一支细高的弯折探头，保留短套筒'),
    'VF-26': ('哈斯', '#ae373d',
        '前轮到鼻尖这一段保留下侧体量，翼脚与上层襟翼之间的空隙收窄',
        '上环向前略降，前柱接头内侧的回弯半径逐渐减小',
        '两根长探头上下错层，支杆向前倾'),
    'R26': ('奥迪', '#e32922',
        '前端肩部保留折角，后段从下缘扩展，前翼支柱向壳体下方收口',
        '弓顶至前柱的转折较短，外侧唇缘向前延伸',
        '前倾幅度最大的单支支杆，上端接长探头'),
    'MAC-26': ('凯迪拉克', '#968c72',
        '前轮前方下缘变厚，截面向鼻尖收缩，低位的黑色底面随脚座上挑',
        '双层窄翼下方的内弧较长，前弓与前柱相接处下探较深',
        '单管位于前轴后方，前伸量较小'),
}


def feed(p):
    return json.loads(p.read_bytes())


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def avg(items):
    return sum(abs(v) for v in items)/len(items)


def write(real,current,ref,art):
    study=current/'checks'
    work=current/'audit'
    def here(p):
        assert p.is_file(),p
        return quote(Path(os.path.relpath(p,work)).as_posix())
    page=work/'FrontStudy.html'
    if page.resolve().is_relative_to(real) or work.is_symlink() or page.is_symlink():
        raise ValueError('Private review belongs outside Track')
    template=(HERE/'track_forebody_review.html').read_text(encoding='utf8')
    guide=feed(HERE/'bahrain.json')
    cams={s['id']:s for s in guide['studies']}
    d=feed(real/'Checks'/'Forebody.json')
    survey_data={item['code'].replace(' ','-'):item for item in feed(real/'Checks'/'Nose.json')['cars']}
    measures=feed(real/'White'/'Measurements.json')
    assert measures['mesh']==d['mesh']
    dims={item['code']:item for item in measures['cars']}
    detected=feed(HERE/'nose_transitions.json')
    p=feed(study/'root-capture.json')
    q=feed(study/'hoop-capture.json')
    r=feed(HERE/'forebody_points.json')
    assert r['mesh']==d['previousMesh']==p['mesh']==q['mesh']
    assert sha(art/'Atelier.mesh')==d['mesh']!=p['mesh']
    assert list(p['assets'])==list(q['cars'])==list(d['cars'])==list(r['cars'])
    assert len(info)==len(d['cars'])==11
    side=current/'proof'/'Root-sides.webp'
    bow=current/'proof'/'Hoop-side.webp'
    assert sha(side)==p['sides'] and sha(bow)==q['side']
    assert Image.open(side).size==(1260,495*11) and Image.open(bow).size==(864,370*11)
    links={name:here(real/'White'/(k+'.jpg')) for name,k in zip(['rootSheet','bowSheet','pitotSheet'],['Roots','Halos','Pitots'])}
    links.update(grid=here(work/'GridMatch.webp'),article=guide['source'],
                 seatSheet=here(real/'White'/'Seats.jpg'))
    # Direct links only. Wait for the new pages to match the same cars.
    white=real/'White/Index.html'
    if white.is_file():
        content=white.read_text(encoding='utf-8')
        if 'Seats.jpg' in content:
            frames=json.loads(content.split('<script id="records" type="application/json">',1)[1].split('</script>',1)[0])
            if ([u['code'] for u in frames]==list(d['cars']) and
                    all(u.get('sleeveExposed')==d['cars'][u['code']]['sleeveExposed']
                        and u.get('focusStudy')==[[v['depth'][4],v['upper']['meanPx'],v['halo']['meanPx'],len(v['probes'])]
                            for v in (d['cars'][u['code']][k] for k in ('prior','current'))]
                        for u in frames)):
                links['white']=here(white)
    review=current/'preview/Review.html'
    if review.is_file():
        data=review.read_text(encoding='utf8')
        if 'function shellTrace(' in data and d['mesh'] in data:
            match=json.loads(data.split('<script id="data" type="application/json">',1)[1].split('</script>',1)[0])
            if (match['private'] and not match['draft'] and
                    match['outlines']==feed(real/'Checks'/'Outlines.json')):
                links['review']=here(review)
    for key,file in [('silver','W17-Mounts.webp'),('edges','A526-Edges.webp')]:
        if (work/file).is_file():
            links[key]=here(work/file)
    keel=work/'Keel.html'
    if keel.is_file() and d['mesh'] in keel.read_text(encoding='utf8'):
        links['keel']=here(keel)
    payload=dict(mesh=d['mesh'],links=links,cars=[],sections=d['sections'],side=here(side),bow=here(bow))
    for code,entry in d['cars'].items():
        m=r['cars'][code]
        n=p['assets'][code];h=q['cars'][code]
        name,color,*notes=info[code]
        assert h['png']==n['png'] and n['assembly']==entry['priorHash']==m['full']
        s=cams[m['id']];plate=s['plate'];height=s['frame'][1]
        photo=ref/f'test-{plate}.jpg'
        assert sha(photo)==SHEETS[plate-1][1]
        old,new=entry['prior'],entry['current']
        signal=m['signal']
        band=projected_bands(entry,m,r['bowX'],s)
        dots=[band[k]['points'] for k in ('upper','halo','pitot')]
        x,y,X,Y=h['box']
        ox=780;oy=n['imageY']
        px=max(ox,min(1200-152,int(signal[0])-56))
        py=max(oy,min(oy+165-98,int(signal[4])-27))
        boxes=[[ox,oy,420,165],[x/3,y/3,(X-x)/3,(Y-y)/3],[px,py,152,98]]
        for j,(points,box) in enumerate(zip(dots,boxes)):
            x,y,w,g=box
            assert x>=0 and y>=0 and x+w<=1200.01 and y+g<=height+.01
            for triple in points:
                for k,point in enumerate(triple):
                    if point and k==2:
                        assert x<=point[0]<=x+w and y<=point[1]<=y+g, (code,j,box,point)
        img=real/'Profiles'/f'{code}.png'
        sp=feed(img.with_suffix('.json'))
        assert sp['code'].replace(' ','-')==code and sp['team']==m['id'] and sp['scene']=='profile'
        assert list(Image.open(img).size)==[3600,3*height]
        assert sp['glb']==entry['glb']==sha(real/'GLB'/f'{code}.glb')!=h['glb']
        assert sp['png']==sha(img)!=n['png']
        survey=survey_data[code]
        assert survey['edges']['current']['upper']==new['upper']['deltaPx']
        columns=detected['cars'][code].copy()
        columns.update(gap=survey['columnGapPx'],stats=[
            avg(survey['earlySideOffsetsPx']),avg(survey['sideOffsetsPx']),
            avg(survey['edges']['early']['half']),avg(survey['edges']['current']['half'])])
        hero=real/'Studio'/f'{code}-hero.png'
        master=feed(hero.with_suffix('.json'))
        if master['team']!=m['id'] or master['png']!=sha(hero) or master['glb']!=sp['glb']:
            raise ValueError('Different studio revision '+code)
        spec=dims[code]
        assert spec['step']==sha(real/'STEP'/f'{code}.step')
        assert spec['whiteGeometry']==feed(real/'White'/f'{code}.json')['source']
        assert len(spec['contactsMM'])==4 and max(map(abs,spec['contactsMM']))<.0001
        assert spec['widthMM']<=1900 and spec['axleMM']<=3400
        paths=[real/'Studio'/f'{code}-hero.blend',real/'White'/f'{code}.blend',
               real/'STEP'/f'{code}.step',real/'GLB'/f'{code}.glb']
        assert all(file.is_file() for file in paths) and sha(paths[0])==master['blend']
        specs=dict(width=spec['widthMM'],wheelbase=spec['axleMM'],paths=list(map(str,paths)),
                   angle=survey['currentPx'],parts=spec['parts'])
        payload['cars'].append(dict(code=code,team=m['id'],specs=specs,hero=here(hero),photo=here(photo),png=here(img),height=height,offset=height*(s['row']-1),prior=old,current=new,gain=entry['gain'],boxes=boxes,points=dots,columns=columns,name=name,color=color,notes=notes))
    assert template.count('__PAYLOAD__')==1
    content=template.replace('__PAYLOAD__',json.dumps(payload,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c'))
    page.write_text(content,encoding='utf8')
    return page


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('track',type=Path)
    ap.add_argument('latest',type=Path)
    ap.add_argument('reference',type=Path)
    ap.add_argument('--assets',type=Path,default=HERE.parents[1]/'Paddock/Resources/Track')
    args=ap.parse_args()
    print(write(args.track.resolve(),args.latest.resolve(),args.reference.resolve(),args.assets.resolve()))
