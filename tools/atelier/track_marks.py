"""Make the independent 4096×3072 circuit printing plates and manifest.

ATELIER_SERIES=track. All source impressions and artwork are local. The tyre
patch is the only translucent region. Every other frame uses sRGB pigments.
"""
from argparse import ArgumentParser
from pathlib import Path
import json
import math
import numpy as np
from PIL import Image,ImageDraw
from edition import ASSETS, TRACK
from grid import GRID
from print_layout import record
from press import source, check, PRINTED, CATALOGUE
from flanks import flank
from nose_print import nose
from wing_print import front,rear,halo,mirror,front_panel,wake,CARBON
from print_frame import Board,K,W,rgb


def tyre():
    # The printed rubber uses a white mask; the compound colour is applied
    # after lookup so it can vary independently of the sidewall substrate.
    n=1536
    q=n/768
    y,x=np.mgrid[:n,:n].astype('f')/q+.25-384.
    r=np.hypot(x,y)
    theta=np.arctan2(x,-y)
    plate=Image.new('RGBA',(n,n))
    d=ImageDraw.Draw(plate)

    def band(image,centre,span,height,radius,shade):
        t=(theta-math.radians(centre)+math.pi)%(2*math.pi)-math.pi
        u=.5+t/math.radians(span)
        v=.5-(r-radius)/height
        keep=(u>=0)&(v>=0)&(u<1)&(v<1)
        stamp=image.resize((int(math.radians(span)*radius*q),int(height*q)),Image.Resampling.LANCZOS)
        column=(u[keep]*stamp.width).astype('i')
        row=(v[keep]*stamp.height).astype('i')
        buf=np.zeros(r.shape,dtype='uint8')
        buf[keep]=np.asarray(stamp.getchannel('A'))[row,column]
        plate.paste((*rgb(shade),255),(0,0,n,n),Image.fromarray(buf))

    def type_arc(label,angle,span,h,rad,ink='c7c6bf'):
        b=Board(642,91)
        b.text(label,0,0,630,87,W,'bi')
        band(b.finish(),angle,span,h,rad,ink)

    # 2026 sidewall. Two opposing logos, each followed by a long taper
    # resolving into two staggered rows of blocks. No full circumference
    # stripes. The sizing follows the stationary wheel on car 43 at Suzuka.
    band(source('pirelli',W),0,44,45,320,W)
    band(source('pzero',W),180,52,43,318,W)
    a=(np.degrees(theta)+360.)%180.
    t=np.clip((a-34.)/103.,0,1)
    centre=314.+11.*np.sin(t*math.pi)-4.*t
    h=4.+19.*np.sin(t*.59*math.pi)
    edge=(r-centre)/h
    outline=(a>34.)&(a<138.)&(abs(edge)<1.)
    # The point of each flag trails in the direction of the rotation.
    coord=a-1.18*edge
    banding=(edge>-.025)&(coord<101.)
    squares=(np.floor((coord-99.)/5.48)+(edge<-.025))%2<1
    squares&=(coord>99.)|((coord>54.)&(edge<-.16))
    flag=outline&(banding|squares)
    plate.paste((*rgb(W),255),(0,0,n,n),Image.fromarray(flag.astype('uint8')*255))
    type_arc('ROTATION',27,11,8,316,'e5e5e0')
    type_arc('18',211,6,13,312,'e5e5e0')
    for side in (-1,1):
        # Mould reference dot and release registration marks.
        u=math.radians(143)+(math.pi if side<0 else 0)
        px,py=768+626*math.sin(u),768-626*math.cos(u)
        d.ellipse((px-6,py-6,px+6,py+6),fill='#fffef7')
    for j in range(17):
        ang=60.2+j*.63
        d.arc((106,106,n-106,n-106),ang,ang+(.23 if j%4 else .52),
              fill='#cfcabd',width=38)
    return plate.resize((768,768),Image.Resampling.LANCZOS)


def cover(c):
    # Top-down mapping on an engine cover bends the type less than a
    # side projection near the air inlet. z = 0..0.38 m, x = -0.01..0.99 m.
    b=Board(696,776,CARBON)
    if c.id=='mercedes':
        # Three isolated vinyl patches in the outer 72 rows on each side.
        b.art('mbword',-172,37,319,41,W)
        b.art('signify',171,37,262,61,W)
        b.art('ineos',-231,-351,165,39,W)
        # The reader stands at the outer side of each shoulder. The safety
        # marker always stays forward, but the Windows glyph must precede
        # the wordmark on *both* shoulders. Split the unused half of the tile.
        for side in (1,-1):
            def at(x):return side*(x-490)*.696
            def level(z):return (388 if side>0 else 0)-z
            def place(name,x,z,w,h):
                b.art(name,at(x),level(z),w*.696,h,W,angle=side*(1 if name=='ms' else 0))
            place('ms',474+side*58,122,347,38)
            b.badge('windows',at(474-side*161),level(122+6),62,50)
            place('solera',632,195,364,28)
            place('teamviewer',379,301,526,36)
            xx=at(379)
            yy=level(243)
            b.oval('f8eee6',xx,yy,46,64)
            b.oval('171418',xx,yy,41,57)
            b.text('E',xx,yy,23,44,'ff452c','r')
            xx=at(214)
            b.poly('fb4428',(xx-side*19,yy-25),(xx,yy-17),(xx+side*19,yy-25),
                   (xx+side*3,yy-8),(xx,yy+30),(xx-side*3,yy-8))
    elif c.id=='williams':
        b.art('fwa',0,198,636,206,W)
    return b.finish()


def shoulder(c):
    b=Board(472,408,CARBON)
    if c.id=='mercedes':
        b.art('g42',0,-3,205,79,W)
        b.art('amd',0,-138,246,77,W)
    elif c.id=='williams':
        # One repeated, unwrapped arc per half revolution.
        b.box('07090e',0,0,484,412)
        b.art('betway',-108,0,205,207,W)
        b.art('scores',118,0,205,149)
    elif c.id=='aston_martin':
        b.box(c.base,0,0,496,439)
        b.art('valvolineicon',0,4,312,98)
        b.art('valvoline',0,-67,321,21,W)
    return b.finish()


def cheek(c):
    # 117 x 104 mm of lettering on the front face of each head restraint.
    # The small panel is sampled in physical y and z, never by camera angle.
    blue='1547ae'
    bg={'mercedes':K,'ferrari':W,'mclaren':'101116','redbull':'0e1934',
        'aston_martin':c.base,'alpine':blue,'williams':c.base,'rb':W,
        'haas':W,'audi':'262629','cadillac':K}[c.id]
    b=Board(512,120,bg)
    key={'mercedes':'g42','ferrari':'raybanplain','redbull':'gate',
         'williams':'atlassian','rb':'mobil','haas':'orion',
         'audi':'braun'}
    if c.id=='mclaren':
        b.badge('gemini',0,-5,242,58)
    elif c.id=='cadillac':
        b.text('BEST ENJOYED',0,4,331,12,W,'n')
        b.text('RESPONSIBLY',0,-12,359,12,W,'n')
    elif c.id=='aston_martin':
        b.art('valvolineicon',0,4,276,46)
        b.art('valvoline',0,-25,314,11,W)
    elif c.id=='alpine':
        b.art('bwtfull',0,-3,354,61,c.second)
    else:
        col={'ferrari':K,'rb':None,'haas':K}.get(c.id,W)
        height={'mercedes':23,'redbull':26,'williams':49,'rb':18,'audi':32,
                'haas':24,'ferrari':37}[c.id]
        b.art(key[c.id],0,-4,246 if c.id in ('williams','mercedes') else 359,height,col)
    if c.id=='mercedes':
        # Separate patch to the left of the G42 window. The mirror blade
        # has its own orientation in plan, independent of the side graphic.
        b.art('nu',-193,0,95,63,W)
    return b.finish()


def plate(c,t):
    dst=Image.new('RGBA',(4096,3072),rgb(CARBON))
    dst.paste(flank(c,False),(0,0))
    dst.paste(flank(c,True),(0,832))
    dst.paste(nose(c),(0,1664))
    dst.paste(front(c),(2560,1664))
    dst.paste(t,(0,2296))
    dst.paste(rear(c,False),(784,2280))
    dst.paste(rear(c,True),(784,2512))
    dst.paste(halo(c),(784,2744))
    dst.paste(mirror(c),(784,2944))
    dst.paste(cheek(c),(1548,2944))
    dst.paste(front_panel(c,False),(2072,2280))
    dst.paste(front_panel(c,True),(2736,2280))
    dst.paste(wake(c),(2072,2656))
    dst.paste(cover(c),(3400,2280))
    dst.paste(shoulder(c),(2920,2656))
    return dst


def generate(picks,target,report):
    assert TRACK,'Select ATELIER_SERIES=track before generating circuit plates'
    target.mkdir(parents=True,exist_ok=True)
    sources=check()
    used={}
    manifest=[]
    t=tyre()
    for i,c in enumerate(GRID):
        filename=c.code.replace(' ','-')+'.png'
        manifest.append(dict(record(i,c),plate=filename))
        if picks and c.id not in picks:continue
        PRINTED.clear()
        PRINTED.update(('pirelli','pzero'))
        img=plate(c,t)
        img.save(target/filename,compress_level=6)
        used[c.id]=sorted(PRINTED)
        print(c.code,len(PRINTED),'impressions',round((target/filename).stat().st_size/1024),'KiB',flush=True)
    if not picks or not (target/'Atelier.json').exists():
        (target/'Atelier.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf8',newline='\n')
    issue(used,report,sources)


def issue(used,report,sources):
    keys=sorted(set().union(*used.values()))
    if report:
        report.parent.mkdir(exist_ok=True,parents=True)
        report.write_text(json.dumps(dict(vehicles=used,artwork={k:CATALOGUE[k] for k in keys}),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(len(keys),'marks from',len(set(CATALOGUE[k]['url'] for k in keys)),'of',sources,'reference files')


def inspect(target,report):
    """Read installed plates after local edits. Write only the source list."""
    from track_resource_check import check_plate
    if not TRACK:raise ValueError('Select ATELIER_SERIES=track')
    sources=check()
    t=tyre()
    used={}
    for c in GRID:
        file=target/(c.code.replace(' ','-')+'.png')
        used[c.id]=check_plate(c,file,t)['marks']
        print('Verified',c.code,len(used[c.id]),flush=True)
    issue(used,report,sources)


if __name__=='__main__':
    cli=ArgumentParser()
    cli.add_argument('--team',choices=[c.id for c in GRID],nargs='+')
    cli.add_argument('--output',type=Path,default=ASSETS)
    cli.add_argument('--report',type=Path)
    cli.add_argument('--report-only',action='store_true',
                     help='Check all installed prints without writing any texture or car manifest')
    args=cli.parse_args()
    if args.report_only:
        if args.team or not args.report or args.report.suffix!='.json':
            cli.error('--report-only needs --report <file.json> and checks the complete field')
        inspect(args.output,args.report)
    else:
        generate(args.team,args.output,args.report)
