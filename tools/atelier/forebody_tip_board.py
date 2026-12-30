"""Bind two Cycles exposures per lens to a traceable front-end contact sheet.

Photos are kept at their original aspect ratio and are used only as a third
panel for comparison. Reference photography stays out of the materials and lighting.
"""
import sys
from pathlib import Path
from PIL import Image,ImageDraw,ImageChops
from forebody_joint_plate import INK,SWATCH,GREY,LIGHT,style,write_json,publish,get,sha,remove_sources

LABELS={
    'SF-26': {
        'chin':('支腿弧线与横向开口','从肩部到翼座逐段看支腿的曲率。红黑边界在开口上方，开口的内深为估计值。'),
        'shield':('从厂徽到 44 号','看矩形厂徽和碳纤鼻唇之间的红漆，再沿白字、Shell 和 44 号看到 Halo 前脚。')},
    'RB22': {
        'back':('俯视排版与检修盖','6 号车用于对照贴花位置和黄色检修盖，模型保留 3 号车的号码和字标。'),
        'sun':('红牛图案与下缘','比较肩部的牛角、白边和向下包覆的红色图案。灯光下的蓝色清漆应保留较暗的织纹。')}}
INTRO={'SF-26':'鼻尖与前翼支腿','RB22':'鼻梁涂装与碳纤底色'}
END={'SF-26':'正面照片的开口只占约 15 个像素。内深 15 mm 是造型取值，不能据此推定真实流道。',
     'RB22':'第一行实拍为 6 号车，模型为 3 号。不同场次的车号、赞助贴花和头盔均有差异。'}


# For each of the other cars the row order is the original oblique camera,
# followed by the independently registered second photograph.
MORE={
    'W17':(
        '银漆与鼻尖徽标',
        '星徽和检查环',
        '对照星徽、荧光环和 SAP 之间的间距。两条青绿色肩线在接近单体壳时逐渐分开。',
        '银色鼻脊',
        '观察阳光下银漆与哑光字标的反差，以及侧面镀镍线条与黑色底边的衔接。',
        '银漆的明暗来自曲率和光源，实拍环境的冷暖会改变观感。'),
    'MCL40':(
        '黑色鼻尖与木瓜橙',
        '肩部折角',
        '对照黑色下切的起点和木瓜橙向两侧收拢的转折。侧面赞助贴花随比赛变化。',
        '检修扣与彩色星形',
        '看彩色星形和橙色速度标相对扣件的位置，留意黑色织物和橙色实色漆的高光宽度。',
        '模型沿用巴林侧面版本。斜前方参考车在同一位置采用另一款侧贴。'),
    'AMR26':(
        '翠绿底漆与荧光黄细线',
        '鼻尖与双翼',
        '从黑色鼻唇看到双翼上的细线，然后检查 V 形标记与白字之间的间隔。',
        '俯看肩线与车号',
        '核对绿色上表面、黄色肩线和 Honda、Ma’aden 标记的顺序。',
        '模型是 14 号车，俯视实拍为 18 号车。车号与头盔以模型对应的车手为准。'),
    'A526':(
        '粉色中脊与蓝色鼻端',
        '蓝色回边',
        '对照白色 A 与粉色带前端的距离。粉色带的细暗边应连贯，不能切进蓝色侧壁。',
        '俯视粉色中线',
        '检查 Eni、MSC、Pirelli 和 BWT 的顺序以及后方留白。注意中线的弯曲和宽度。',
        '粉漆和侧面蓝色的清漆参数分别设定，光斑的形状会随相机和太阳方向改变。'),
    'FW48':(
        '鼻端双细线与蓝色金属漆',
        '从 W 到 Gulf',
        '检查白字在蓝色上表面的纵向留白，再看红线和外围白线能否绕过鼻端圆角。',
        '掠射光与蓝色侧缘',
        '车轮遮住了部分鼻尖。此处只对照可见的肩线、深蓝侧缘和相邻的银白反光带。',
        '第二张图的鼻尖被车轮遮挡，不能用它单独判断前端厚度。'),
    'VCARB-03':(
        '黄色鼻脊与白色肩部',
        '黄色与黑色回边',
        '看 Ford 字标和黑碳纤维的分界。两侧红色图案应当顺着上表面折到侧壁。',
        '鼻肩上的红色图案',
        '对照黄色与白色的边界和翼面投影。检查 Pirelli 到 Visa 的排版与器件位置。',
        '保留 41 号。另一场次的号码和 RAISE IT UP 贴纸不作为车手身份依据。'),
    'VF-26':(
        '红色回边与巴林字标',
        '雨中鼻尖轮廓',
        '可见白色鼻面和两侧细红边。雨雾让小字失焦，字标位置以另一张清晰的实拍为主。',
        '巴林 31 号车',
        '沿中线从 Play’n GO 到 IC、HAAS 和旗帜看贴花顺序，核对快拆扣前后的留白。',
        '采用巴林 31 号车的排列。CommScope 下方的小字无法可靠辨认，未补写。'),
    'R26':(
        '钛灰鼻梁与红色四环',
        '低角度灰色漆层',
        '比较四环、R 和 Libertex 的距离。强光下，肩部反光比中间的钛灰面更集中。',
        '前视安装位',
        '看检修扣两侧、鼻上仪器和红色号码的相对位置。灰色基漆与黑色转印层的反光不同。',
        '对照照片为 5 号。模型保留 27 号，使用与本车相符的双位号码。'),
    'MAC-26':(
        '白色鼻脊与石墨色渐变',
        '白漆与黑色侧缘',
        '看盾标前的白色余量以及两侧黑线的宽度，检查深色支柱周边的过渡。',
        '贴花与渐变',
        '比较 TWG 与 Tommy 标记之间的留白，观察从白色鼻梁向深色车号底板的渐变。',
        '模型保留 11 号。斜前照为 11 号，另一角度为 77 号。'),
}
for key,(head,a,b,c,d,end)in MORE.items():
    LABELS[key]={'crest':(a,b),'pad':(c,d)}
    INTRO[key]=head
    END[key]=end
LABELS['R26']['throat']=('鼻端进气口的五片隔片',
    '微距以中间隔片对齐，焦距与倾角沿用上方照片。看五条亮边、喉口暗部与两侧留缝。隔片深度按现有内衬推定。')


HOOP={
    'W17':'从中央星徽沿弧顶看两侧隼形图案和白色字标。青绿色细线贴着黑色弓梁回转。',
    'SF-26':'看 HP 标志下沿与立柱的间距，再沿黑色整流罩检查两臂过渡和白色 DXC 字样。',
    'MCL40':'沿双圆图案下沿看弓梁与立柱的交界，再看深色护面如何接到木瓜橙单体壳。',
    'RB22':'弓顶中央保留深蓝碳纤。沿外弧看 DAMAC 到 VISA 的间隔和侧向缩短。',
    'AMR26':'从白色翼徽沿金属绿弓梁看百年灵的 B 标和字样，再看前脚与外覆件之间的阴影。',
    'A526':'检查粉色前弧和立柱内弯。中央小贴花只按两张实拍能辨认的边框和斜纹绘制，细字留空。',
    'FW48':'看 Atlassian 图案与下方的小字，再看两侧 airia 字样怎样沿弧顶铺开。',
    'VCARB-03':'对照中央双牛图案、两侧白字及深蓝下缘。注意立柱向弓梁两侧展开的宽度。',
    'VF-26':'检查狮形图案和 SINGHA 字样能否跨过底漆分界，再看白色弓背收进深色前脚的位置。',
    'R26':'从中央 R 标沿银灰弓梁看两侧 Gillette 字样。比较外侧亮面和内侧深色碳纤。',
    'MAC-26':'沿弧顶下缘看浅色面漆与深色碳纤的分界，再看立柱收口的两条斜缝。',
}
LABELS['AMR26']['port']=('左侧前柱的绿色与黑色分界',
    '斯特罗尔 2 月 11 日的左侧近照。比较绿色上段的 NexGen 与黑色底座上的 Aramco。相机沿用整车配准。')
LABELS['AMR26']['starboard']=('同车右侧的独立字标',
    '同日从车身右上方观察。绿色上段同样有 NexGen，黑色底座换成浅色 Valvoline 标记。')
LABELS['MAC-26']['inkblack']=('黑色侧面与浅色手写体',
    '从大写 C 的回勾看到末尾的 c。字母下沿直接汇进浅色漆带，检查两个 l 中间的留白。')
LABELS['MAC-26']['inkwhite']=('白色侧面与反色漆线',
    '换到另一侧看笔画。两面使用相反的底色和字色，阅读方向相同。两张实拍的测试车号不同。')
for key,text in HOOP.items():
    LABELS[key]['halo']=('Halo 前弧与支座',text)
    LABELS[key]['under']=('前柱内弧与下罩','按前后轮心配准侧照。看弓梁下的深色斜面和前柱内弧。侧照可辨外轮廓，罩件横向宽度为估计值。')

LABELS['SF-26']['under']=('前柱脚与弓梁下缘',
    '这组机位对两版同时隐藏巴林测试测压架，便于观察后视镜前方的立柱收口。原场景保留测试设备。')
LABELS['W17']['under']=('立柱脚与 Nu 字标',
    '观察银白色 Nu 的圆弧与下方碳纤盖板的间距，再检查弓梁下朝向驾驶员的小罩件。')
LABELS['A526']['under']=('粉色立柱与深色贴花',
    '对照 OAK 字标下方的间隙。车身上沿在这个机位仍偏高，贴花按实有外露面积排布。')


def clip(panel,name,size):
    if name!='back':return panel['crop']
    # One registration was made at the downsampled image size.
    assert size==(3200,1800)
    return [round(x*new/old) for x,new,old in zip(panel['crop'],size*2,(1142,642)*2,strict=True)]


def compose(work,code):
    assert work.name=='latest'and work.resolve()==work and not work.is_symlink()
    study=work/'checks'
    ref=work.parent/'shared'/'reference'
    pending=study/'Front.pending.json'
    before=sha(pending)
    assert not pending.is_symlink()
    job=get(pending)
    assert job['code']==code and job['incoming']!=job['current']
    assert list(job['panels'])==list(LABELS[code])and job['board']==sha(Path(__file__))
    out=work/'audit'/(code+'-NoseHalo.webp')
    meta=study/(code+'-Front.json')
    old=get(meta)if meta.exists()else None
    frames=work/'profile'
    pad=52;w=1344;gap=14;head=205
    heights=[]
    for panel in job['panels'].values():
        a,b=panel['view']['dims']
        assert a==1800 and panel['view']['samples']==96
        heights.append(round(w*b/a))
    sheet=Image.new('RGB',(2*pad+3*w+2*gap,head+sum(heights)+len(heights)*86+143),INK)
    g=ImageDraw.Draw(sheet)
    end=sheet.width-pad
    tint=SWATCH[code]
    g.text((pad,25),code+'    /    '+INTRO[code],font=style(52,'bold'),fill=LIGHT)
    g.text((end,42),'PADDOCK     /     ATELIER     2026',font=style(32,'mono'),fill=tint,anchor='rt')
    g.line((pad,121,end,121),fill='#505258',width=2)
    for j,label in enumerate(['实拍参考','本次局部精修前','本次局部精修后']):
        g.text((pad+j*(w+gap),148),label,font=style(36,'bold'),fill=tint if j==2 else LIGHT)
    y=head
    trash={};notes={}
    for i,(name,panel)in enumerate(job['panels'].items()):
        h=heights[i]
        title,detail=LABELS[code][name]
        photo=ref/panel['photo']
        assert ref in photo.resolve().parents and sha(photo)==panel['hash']
        with Image.open(photo)as im:
            box=clip(panel,name,im.size)
            x0,y0,x1,y1=box
            assert 0<=x0<x1<=im.width and 0<=y0<y1<=im.height
            material=[im.crop(box).convert('RGB')]
            panel.update(original=list(im.size),box=box)
        assert len(panel['plates'])==2
        proofs=[]
        for j,plate in enumerate(panel['plates']):
            filename='Front-'+name+'-'+str(j)+'.png'
            shot=frames/filename
            assert plate['file']==filename and sha(shot)==plate['sha256']
            rec=shot.with_suffix('.json')
            content=get(rec)
            p=content['sources']
            assert content['sha256']==plate['sha256'] and p['script']==job['script']
            assert p['camera']==panel['view'] and p['after']==j and p['code']==code
            assert p['quality']=='print'and p['edition']==job['current']
            assert p['authors']==job['authors']
            with Image.open(shot)as im:
                assert list(im.size)==panel['view']['dims']
                material.append(im.convert('RGB'))
            trash[filename]=plate['sha256']
            notes[rec]=sha(rec)
            proofs.append(p)
        assert set(k for k in proofs[0]if proofs[0][k]!=proofs[1][k])=={'after'}
        diff=ImageChops.difference(*material[1:]).convert('L').histogram()
        changed=sum(diff[9:])
        assert changed>400
        g.text((pad,y+20),'0'+str(i+1)+'    '+title,font=style(33),fill=GREY)
        g.text((end,y+25),photo.name,font=style(27,'mono'),fill=GREY,anchor='rt')
        y+=86
        cells=[]
        for j,im in enumerate(material):
            scale=min(w/im.width,h/im.height)
            u,v=round(scale*im.width),round(scale*im.height)
            assert abs(w-u)<=5 and abs(h-v)<=5
            x0=pad+j*(w+gap)+(w-u)//2
            y0=y+(h-v)//2
            sheet.paste(im.resize((u,v),Image.Resampling.LANCZOS),(x0,y0))
            cells.append([x0,y0,u,v])
        panel.update(title=title,detail=detail,cells=cells,changedPixels8=changed)
        y+=h
    g.line((pad,y+28,end,y+28),fill='#505258',width=2)
    g.text((pad,y+62),END[code],font=style(30),fill=GREY)
    g.text((end,y+64),'两次渲染的机位、布光、种子与曝光一致。',font=style(29),fill=tint,anchor='rt')
    job.update(sha256=publish(out,sheet,old['sha256']if old else None),file=out.name,dimensions=sheet.size)
    write_json(meta,job)
    assert get(meta)['sha256']==sha(out)and sha(pending)==before
    remove_sources(frames,trash)
    for q,digest in notes.items():
        assert q.parent==frames and not q.is_symlink()and sha(q)==digest
        q.unlink()
    pending.unlink()
    print('Front',code,sheet.size,[p['changedPixels8']for p in job['panels'].values()],flush=True)


if __name__=='__main__':
    assert __debug__
    compose(Path(sys.argv[1]),sys.argv[2])
