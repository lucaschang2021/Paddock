"""Local, paired photographic registration. Reference crops stay in latest/audit."""
import json
from hashlib import sha256
from argparse import ArgumentParser
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
import white_audit as wa
from white_wall import typeface
from track_body import race_parts
from assembly import specific
from track_nose_check import depths,prior_keel,sequence,BEFORE_KEEL
from track_bridge_check import VISIBLE,NOSE,FITTINGS,CAMERAS
from track_projection import lens as qlens,side_lens as lens
from geometry import sample,unit
from grid import GRID


def read(p):
    return json.loads(Path(p).read_bytes())


here=Path(__file__).parent
sides={s['id']:s for s in read(here/'bahrain.json')['studies']}
refs0=read(here.parents[1]/'assets_ref'/'index.json')['teams']
TRIM=(131,43,13,38)


def image_path(c,ref,side):
    data=refs0[c.id]
    if side:
        info=data['profile']
    else:
        info=next(r for r in data['photographs'] if r['usage']=='oblique')
    path=ref/info['file']
    assert sha256(path.read_bytes()).hexdigest()==info['sha256']
    return path,info


def photograph(c,ref,w,side,span=138.):
    path,info=image_path(c,ref,side)
    with Image.open(path) as raw:
        if side:
            fw,h=info['frame']
            x,y=sides[c.id]['points'][0]
            y+=h*(info['row']-1)
            a,b,d,e=TRIM
            assert fw==1200 and (a+d)*9==(b+e)*16
            box=x-a,y-b,x+d,y+e
        else:
            box=tuple(i*raw.width/768. for i in qregion(c,span))
        return raw.convert('RGB').resize((w,w*9//16),Image.Resampling.LANCZOS,box=box)


def jig(c,parts,style,extent=TRIM):
    rig=[p for p in parts if p.name in VISIBLE|FITTINGS|{'Central flap housing','Actuator collar'} and p.group in (0,1)]
    obj=wa.assembly(c,parts=rig)
    scaff,coords,normals,faces,col,ids,stats,info=obj
    assert not any(s[-1] or s[-2] for s in stats)
    mask=np.max(np.abs(coords[faces,2]),axis=1)<304.
    f=faces[mask];m=wa.make_scene((scaff,coords,normals,f,col[mask],ids[mask],stats,info),False)
    side=sides[c.id]
    left,t,right,b=extent
    centre=np.array(side['points'][0])+[(right-left)*.5,(b-t)*.5]
    U,o,back,k=lens(c,side)
    to=U.T@(centre-o)/k**2
    span=(left+right)/k
    ratio=(left+right)/(b+t)
    tip=sample(next(p for p in rig if p.name==NOSE))[0][:,:,0].min()
    if style=='side':
        def cam(_,w):
            return to.astype('f'),(U[0]/k).astype('f'), (U[1]/k).astype('f'),back.astype('f'),round(w/ratio),span/w
        return m,cam
    x0=float(tip)+({'chin':90.,'quarter':135.,'low':156.,'frontal':75.}[style])
    axis={'chin':(-.58,-.32,-.94),'quarter':(-.85,.3,-.87),'low':(-.27,.111,-1.),'frontal':(-1.,0.,-.15)}[style]
    eye=unit(np.array(axis,'f'))
    u=unit(np.cross(np.array([0.,1.,0.],'f'),eye))
    down=unit(np.cross(u,eye))
    y0={'chin':162.,'quarter':172.,'low':187.,'frontal':167.}[style]
    scale={'chin':447.,'quarter':520.,'low':528.,'frontal':460.}[style]
    def cam(_,w):return np.array([x0,y0,0.],'f'),u,down,eye,round(w/ratio),scale/w
    return m,cam
def cut(c,parts,style,w=464,n=12,ext=TRIM,zebra=False):
    scene,new=jig(c,parts,style,ext)
    old=wa.camera
    wa.camera=new
    try:return wa.draw(scene,'tip',w,n,zebra)
    finally:wa.camera=old


def qscene(c,parts):
    chosen=[p for p in parts if p.name in VISIBLE|FITTINGS|{'Central flap housing','Actuator collar','Front separator blade'} and p.group in (0,1)]
    body=wa.assembly(c,parts=chosen)
    assert not any(q[-2] or q[-1] for q in body[6])
    return wa.make_scene(body,False)


def qregion(c,span):
    x,y=CAMERAS[c.id]['nose']
    return (x-span*.5,y-span*.242,x+span*.5,y+span*(.5625-.242))


def qdraw(car,parts,w=420,n=10,span=138.):
    target,frame,b,d,k,centre=qlens(CAMERAS[car.id]['lens'])
    u,down=frame
    l,t,_,_=qregion(car,span)
    scene,holder,v,normals,f,colors=qscene(car,parts)
    sun=unit(b*.73-.64*u-1.4*down).astype('f')
    rng=np.random.default_rng(20261220)
    h=round(w*.5625)
    im=np.full((h,w,3),202,'uint8')
    for y0 in range(0,h,72):
        y1=min(h,y0+72)
        y,x=np.mgrid[y0:y1,:w].reshape(2,-1)
        uv=np.column_stack((x,y))+.5
        dirs=(uv*span/w+[l,t]-centre)@frame/k-d*b
        dirs=unit(dirs).astype('f')
        rays=np.broadcast_to(target+d*b,dirs.shape).astype('f')
        hit=scene.run(rays,dirs,output=1)
        ix=hit['primID'];mask=ix>=0; j=ix[mask];tri=f[j]
        a,e=hit['u'][mask,None],hit['v'][mask,None]
        bary=np.concatenate((1.-a-e,a,e),axis=1)
        normal=unit(np.einsum('ij,ijk->ik',bary,normals[tri]))
        eye=-(normal*dirs[mask]).sum(1)
        normal[eye<0]*=-1.
        pp=rays[mask]+hit['tfar'][mask,None]*dirs[mask]
        tone=wa.shadow(scene,pp,normal,sun,b.astype('f'),n,rng)
        shade=wa.PALETTE[colors[j]]*(.95*np.sqrt(np.maximum(tone,0.))+.084)[:,None]+13.*(1.-np.abs(eye))[:,None]**3
        im[y[mask],x[mask]]=np.clip(shade,0,255).astype('uint8')
    return Image.fromarray(im)


INK='#172021'
GRAY='#526161'
GREEN='#006851'
PAPER='#efeee9'


def label(pic,x,y,text,pt,bold=False,color=INK,edge=None):
    draw=ImageDraw.Draw(pic)
    font=typeface(pt,bold)
    box=draw.textbbox((x,y),text,font=font,anchor='lt')
    assert 0<=box[0] and box[2]<(edge or pic.width) and box[3]<pic.height,(text,box)
    draw.text((x,y),text,font=font,fill=color,anchor='lt')


class Plate:
    def __init__(self,head,scope,titles,width,foot,caption='车型   /   截面厚度变化',ratio=(9,16)):
        self.w=width
        self.h=width*ratio[0]//ratio[1]
        self.pitch=self.h+39
        self.meta=307
        self.page=Image.new('RGB',(self.meta+len(titles)*(width+9)+29,345+self.pitch*11),PAPER)
        self.draw=ImageDraw.Draw(self.page)
        label(self.page,41,31,'PADDOCK     /     ATELIER          2026     +     FORM STUDY',22,True,GREEN)
        label(self.page,38,73,head,55,True)
        label(self.page,39,154,scope,26,False,GRAY)
        label(self.page,41,219,caption,21,True)
        for j,title in enumerate(titles):
            label(self.page,self.meta+(width+9)*j,215,title,25,True)
        label(self.page,41,self.page.height-61,foot,23,False,GRAY)

    def row(self,k,c,margin):
        y=262+k*self.pitch
        self.y=y
        self.draw.line((40,y-14,self.page.width-39,y-14),fill='#adbbb9',width=1)
        label(self.page,40,y+5,'%02d  /  11'%(k+1),19,False,GRAY)
        label(self.page,39,y+42,c.code,39,True,INK,300)
        if margin is None:return
        label(self.page,42,y+120,'距鼻尖       中心纵剖',20,False,GRAY,300)
        for j,(x,v) in enumerate(zip((35,70,160),margin,strict=True)):
            label(self.page,41,y+162+j*35,str(x)+' mm',21,False,GRAY)
            label(self.page,151,y+162+j*35,'%+.1f mm'%v,21,True,GREEN,300)

    def put(self,j,im):
        self.page.paste(im.resize((self.w,self.h),Image.Resampling.LANCZOS),
                        (self.meta+(self.w+9)*j,self.y))

    def save(self,folder,name):
        file=folder/('Keel-'+name+'.webp')
        self.page.save(file,format='WEBP',quality=95,method=4)
        with Image.open(file) as img:
            assert img.size==self.page.size
            img.load()
        print(file.name,self.page.size,file.stat().st_size,flush=True)


def build(folder,ref):
    assert folder.is_dir() and ref.is_dir()
    names=('实拍局部','调整前','本轮白模')
    side=Plate('鼻尖下缘与前翼支架    /    正侧',
               '以两轴为基准，保持每辆车的相机与裁切不变。白模只保留前翼中央和鼻锥，外端板暂时隐藏，便于检查支架前缘。',
               names,752,'图中厚度来自模型外轮廓。实拍受车身俯仰、轮胎载荷和镜头透视影响，不能据此反推实车制造尺寸。')
    angle=Plate('鼻底开口与内肩    /    迎风面',
               '实拍与渲染按同一组车轮位置配准。两版白模使用同一镜头、布光与曝光，可直接比较开口、下颌圆角和翼面接合处。',
               names,752,'支架间距、可见净高、支架中段宽度和向内收拢量另以独立的斜前方轮廓检查。原图仅供本地复审。')
    surface=Plate('支架回转与鼻锥曲面    /    仰视',
               '固定仰角观察鼻尖至安装面的转折。反射条纹随曲面法线变化。线框来自实际三角面，仅用于检查轮廓细分与拼合位置。',
               ('原白模','本轮白模','原反射','新反射','原线框','新线框'),496,
               '前翼外侧截去一部分以露出支架。白模保留装配边界，曲面连续性判断只在单个连续件之内进行。')
    for i,c in enumerate(GRID):
        code=c.code.replace(' ','-')
        v=prior_keel(c),specific(c)
        assert sequence(v[0])[1].hexdigest()==BEFORE_KEEL[code]
        a,b=[depths(next(p for p in parts if p.name==NOSE).data[0]) for parts in v]
        for plate in (side,angle,surface):
            plate.row(i,c,(b-a)[[2,3,5],0])
        side.put(0,photograph(c,ref,side.w,True))
        angle.put(0,photograph(c,ref,angle.w,False))
        for j,parts in enumerate(v):
            side.put(j+1,cut(c,parts,'side',912,16)['clay'])
            angle.put(j+1,qdraw(c,parts,912,18))
            plates=cut(c,parts,'chin',848,20,zebra=True)
            for l,mode in enumerate(('clay','zebra','wire')):
                surface.put(2*l+j,plates[mode])
        print(code,flush=True)
    for key,plate in [('Sides',side),('Front',angle),('Surface',surface)]:
        plate.save(folder,key)


def halo_view(c,parts,mode,quality):
    from track_halo import RAIL
    objects=[p for p in parts if p.name in {'Halo','Halo post','Halo fairing',RAIL}]
    obj=wa.assembly(c,parts=objects)
    assert not any(q[-1] or q[-2] for q in obj[6])
    # Isolate the carbon rails on a light neutral study model.
    obj[4][:]=np.array([int(p.name==RAIL) for p in objects])[obj[5]]
    m=wa.make_scene(obj,False)
    old=wa.camera
    if mode=='registered':
        s=sides[c.id]
        frame,o,b,k=lens(c,s)
        centre=np.array(s['points'][7])+[-13.,19.]
        origin=frame.T@(centre-o)/k**2
        def registered(_,w):
            return (origin.astype('f'),(frame[0]/k).astype('f'),(frame[1]/k).astype('f'),
                    b.astype('f'),round(w*9/16),176./(k*w))
        wa.camera=registered
    try:
        return wa.draw(m,mode,quality,14,mode=='turn')
    finally:
        wa.camera=old


def cockpit(folder,ref):
    from track_root_check import survey,REFERENCE
    from track_halo import RAIL
    side=Plate('驾驶舱前弓    /    实拍与模型',
               '左图为实拍局部。新旧白模共用车轮配准的相机。深色为独立薄片，飞翼和横弓之间保留前后开口，中段与横弓接合。',
               ('实拍局部','调整前','本轮白模'),752,
               '左栏为侧照选定测点处的平均绝对偏差，单位为原始图像像素。照片参与拟合，数值只描述外轮廓。',
               caption='车型   /   侧照偏差')
    seam=Plate('Halo 前柱    /    罩面与短唇',
               '前柱向上展开，形成托住横弓的弧面。末端绕过内侧短唇并收进横弓。相邻独立件保留装配边界。',
               ('原罩面','新罩面','原反射','新反射','原线框','新线框'),496,
               '白模、条纹、线框均取自实装曲面。相机对准调整前的前弓中点，两版不重新取景。仅复原可见外形。',
               caption='车型   /   侧照偏差')
    for idx,c in enumerate(GRID):
        code=c.code.replace(' ','-')
        parts=prior_keel(c),specific(c)
        assert sequence(parts[0])[1].hexdigest()==BEFORE_KEEL[code]
        baseline=next(p for p in parts[0] if p.name=='Halo')
        rings=sample(baseline)[0]
        centre=rings[len(rings)//2].mean(axis=0)
        wa.PLATES['turn']=((-.91,.20,.58),centre+[-28.,-26.,0.],454.,16/9)
        before,after=[survey(c,p,REFERENCE['cars'][code])['halo'] for p in parts]
        assert after['meanPx']<before['meanPx']
        count=sum(p.name==RAIL for p in parts[1])
        for page in (side,seam):
            page.row(idx,c,None)
            for j,(prefix,value) in enumerate((('原轮廓',before['meanPx']),('新轮廓',after['meanPx']))):
                label(page.page,41,page.y+118+41*j,prefix,22,False,GRAY)
                label(page.page,152,page.y+118+41*j,'%.2f px'%value,24,True,GREEN if j else GRAY,300)
            label(page.page,41,page.y+225,'带分体薄片' if count else '连续上弧',21,False,GRAY)
        path,row=image_path(c,ref,True)
        x,y=sides[c.id]['points'][7]
        y+=row['frame'][1]*(row['row']-1)
        with Image.open(path) as raw:
            box=(x-101,y-30.5,x+75,y+68.5)
            assert box[1]>=(row['row']-1)*row['frame'][1]
            side.put(0,raw.convert('RGB').resize((side.w,side.h),Image.Resampling.LANCZOS,box=box))
        for j,p in enumerate(parts):
            side.put(j+1,halo_view(c,p,'registered',976)['clay'])
            local=halo_view(c,p,'turn',864)
            for k,mode in enumerate(('clay','zebra','wire')):
                seam.put(j+2*k,local[mode])
        print(code,round(before['meanPx'],3),round(after['meanPx'],3),flush=True)
    side.save(folder,'Cockpit')
    seam.save(folder,'Junction')


# Compare the **existing** colour masters, not a re-lit approximation to
# the old model. One compressed contact sheet is enough for the whole grid.
SETTINGS=('scene','camera','rotation','lensMm','orthoMetres','resolution',
          'samples','exposure','viewTransform','look','steeringDeg')
STATIONS=(('',1168,292),('-cockpit',816,510),('-front',816,510))
NOTES=(
    ('铝银鼻锥','黑色树脂 · 蓝绿边带'),
    ('跃马红','白色背板 · 黄色盾徽'),
    ('木瓜橙','半哑光碳纤维'),
    ('深蓝透明清漆','下缘编织层 · 红黄油墨'),
    ('英伦绿','黄绿带 · 进气口下切'),
    ('蓝色底漆','粉色肩部 · 铝色孔圈'),
    ('钴蓝底漆','白色下缘 · 浅蓝嵌条'),
    ('珍珠白','深蓝侧厢 · 黑色鼻端'),
    ('中性白','红色贴花 · 黑色题字'),
    ('钛银表面','红色后段 · 黑色字膜'),
    ('黑白双侧','冷灰饰面 · 裸碳底板'),
)


def fit_ratio(im,w,h):
    height=round(w*im.height/im.width)
    assert height<=h
    tile=Image.new('RGB',(w,h),PAPER)
    tile.paste(im.convert('RGB').resize((w,height),Image.Resampling.LANCZOS),(0,(h-height)//2))
    return tile


def colour_tile(root,code,slot):
    suffix,w,h=STATIONS[slot]
    path=root/('Studio' if suffix else 'Profiles')/(code+suffix+'.png')
    receipt=read(path.with_suffix('.json'))
    assert receipt['png']==sha256(path.read_bytes()).hexdigest(),(code,suffix)
    with Image.open(path) as im:
        assert list(im.size)==receipt['resolution']
        tile=fit_ratio(im,w,h)
    return tile,{k:receipt.get(k) for k in SETTINGS},receipt['glb']


def colour_strip(root):
    width=sum(w for _,w,_ in STATIONS)
    height=max(h for _,_,h in STATIONS)
    strip=Image.new('RGB',(width,height*len(GRID)),PAPER)
    poses={}
    for k,c in enumerate(GRID):
        code=c.code.replace(' ','-')
        poses[c.id]=[]
        left=0
        for j in range(len(STATIONS)):
            tile,settings,mesh=colour_tile(root,code,j)
            strip.paste(tile,(left,k*height))
            left+=tile.width
            poses[c.id].append([settings,mesh])
        print(code,flush=True)
    return strip,poses


def colour(folder,ref,root,before):
    file=folder/'Keel-contact.webp'
    manifest=file.with_suffix('.json')
    if before:
        if file.exists() or manifest.exists():raise FileExistsError(file)
        sheet,poses=colour_strip(root)
        sheet.save(file,format='WEBP',quality=97,method=4)
        manifest.write_text(json.dumps(dict(sha256=sha256(file.read_bytes()).hexdigest(),
                                           views=poses),indent=1),encoding='utf8')
        return
    baseline=read(manifest)
    assert baseline['sha256']==sha256(file.read_bytes()).hexdigest()
    old=Image.open(file).convert('RGB')
    new,poses=colour_strip(root)
    assert old.size==new.size
    # Encode both sides once, with identical settings, before the final plate.
    import io
    buf=io.BytesIO()
    new.save(buf,format='WEBP',quality=97,method=4)
    buf.seek(0)
    new=Image.open(buf).convert('RGB')
    race=Plate('车身轮廓与涂装    /    赛道侧照',
               '实拍只作为外形和漆面参考。中、右两列沿用同一台相机和环境，驾驶员、车辆姿态和曝光可能与左栏有差异。',
               ('实拍参考','精修前','精修后'),STATIONS[0][1],
               '真实车辆照片仅供本机核对。几何校核另见局部配准图。底色与罩面为外观估计，未取得原厂涂层数据。',
               caption='车型   /   表面分区',ratio=(1,4))
    print_plate=Plate('罩面与结构    /    固定机位',
              '从上方观察肩部、进气口与驾驶舱反光。从正前方观察鼻锥、碳纤翼面和轮胎。每辆车的旧版和新版保持相同机位与采样设置。',
              ('原驾驶舱','新驾驶舱','原正面','新正面'),STATIONS[1][1],
              '奔驰的正面和座舱照片同时更新了反射卡与灯光。只看材料变化请查看鼻尖、侧箱的同灯校样。',
              caption='车型   /   表面分区',ratio=(5,8))
    for k,c in enumerate(GRID):
        for plate in (race,print_plate):
            plate.row(k,c,None)
            for a,note in enumerate(NOTES[k]):
                label(plate.page,41,plate.y+124+43*a,note,23,a==0,GREEN if a==0 else GRAY,303)
        path,row=image_path(c,ref,True)
        with Image.open(path) as im:
            w,h=row['frame']
            top=h*(row['row']-1)
            assert w>=4*h and top+h<=im.height
            race.put(0,fit_ratio(im.crop((0,top,w,top+h)),race.w,race.h))
        left=0
        top=k*STATIONS[1][2]
        for j,(_,w,h) in enumerate(STATIONS):
            orig,mesh=baseline['views'][c.id][j]
            latest,model=poses[c.id][j]
            assert model!=mesh,(c.code,j,'stale material')
            for key,v in orig.items():
                if isinstance(v,(float,int,list)) and v is not None:
                    assert np.allclose(v,latest[key],atol=1.e-5,rtol=0),(c.code,key,v,latest[key])
                else:assert latest[key]==v,(c.code,key,v,latest[key])
            box=left,top,left+w,top+h
            for m,picture in enumerate((old,new)):
                (print_plate if j else race).put(2*(j-1)+m if j else m+1,picture.crop(box))
            left+=w
    race.save(folder,'Race')
    print_plate.save(folder,'Finishes')
    proofs={p.name:sha256(p.read_bytes()).hexdigest() for p in (
        folder/'Keel-Race.webp',folder/'Keel-Finishes.webp')}
    targets={c.code.replace(' ','-'):poses[c.id][0][1] for c in GRID}
    assert all(all(sha==targets[c.code.replace(' ','-')] for _,sha in poses[c.id]) for c in GRID)
    (folder/'Keel-Colour.json').write_text(json.dumps(dict(sheets=proofs,targets=targets),indent=1)+'\n')


def paired(folder,root,proofs,baseline):
    """Seal the two-up Cycles contact sheets before retiring the intermediary PNG files."""
    def digest(p):
        # Do not keep large project or model copies in memory.
        with p.open('rb') as f:
            h=sha256()
            for block in iter(lambda:f.read(1<<20),b''):
                h.update(block)
        return h.hexdigest()
    volume=read(root/'Checks'/'NoseVolume.json')['cars']
    records={}
    for c in GRID:
        code=c.code.replace(' ','-')
        row=read(proofs/('Review-'+code+'.json'))
        assert row['code']==code and row['source']==digest(baseline/(code+'-hero.blend'))
        assert row['target']==digest(root/'GLB'/(code+'.glb'))
        assert set(row['views'])=={'flank','keel'}
        records[code]=row
    plans=[
        ('keel','Turn','鼻锥下缘与翼面    /    固定灯光',
         '同一机位比较鼻尖截面、下颌、支架和贴花转角。左侧列出距鼻尖 35、70、160 mm 处的模型中心纵剖厚度变化。',
         '车型   /   截面厚度变化','厚度来自两版模型的外包络，不含内部开孔。投影变化受视角影响，精确的侧向对比见正侧白模图。'),
        ('flank','Skin','侧箱肩线与漆面    /    固定灯光',
         '沿进气口、侧箱肩线和底板观察高光宽度。两列共用透视镜头、柔光箱、环境和曝光，保留原色，不作逐图调色。',
         '车型   /   表面分区','每辆车独立设置底漆、贴花和裸露的碳纤维。反射来自同一套摄影棚灯光，表面参数为外观估计。'),
    ]
    report=dict(cars=records,plates={},inspection=digest(Path(__file__).with_name('track_finish_pair.py')))
    for mode,name,title,sub,caption,foot in plans:
        plate=Plate(title,sub,('精修前','精修后'),1248,foot,caption=caption)
        for i,c in enumerate(GRID):
            code=c.code.replace(' ','-')
            values=volume[code]['underside']
            assert values['stationsMM'][2:6]==[35,70,100,160]
            change=np.array(values['afterMM'])-np.array(values['beforeMM'])
            plate.row(i,c,change[[2,3,5],0] if mode=='keel' else None)
            if mode=='flank':
                for a,note in enumerate(NOTES[i]):
                    label(plate.page,41,plate.y+124+43*a,note,23,a==0,GREEN if a==0 else GRAY,303)
            v=records[code]['views'][mode]
            rig=v['setup']
            assert rig['pixels']==[1440,810] and rig['samples']==64 and len(rig['lights'])>0
            assert rig['film']=='AgX' and rig['device']=='GPU'
            assert v['old']!=v['new']
            label(plate.page,41,plate.y+plate.h-76,'CYCLES   /   %d spp'%rig['samples'],19,True,GRAY)
            label(plate.page,41,plate.y+plate.h-41,'%.1f mm    ·    %+.1f EV'%(rig['lens'],rig['ev']),19,False,GRAY)
            for j,side in enumerate(('old','new')):
                p=proofs/('Review-'+code+'-'+mode+'-'+side+'.png')
                assert digest(p)==v[side],p
                with Image.open(p) as im:
                    assert list(im.size)==rig['pixels']
                    plate.put(j,im.convert('RGB'))
        plate.save(folder,name)
        dest=folder/('Keel-'+name+'.webp')
        report['plates'][dest.name]=digest(dest)
        del plate
    (folder/'Keel-Pairs.json').write_text(json.dumps(report,indent=1)+'\n',encoding='utf8')


def viewer(folder,root):
    """Build an offline single-car light table. It only links the existing boards."""
    from track_halo import RAILS
    from track_forebody_review import info
    from urllib.parse import quote
    import os
    folder=folder.resolve()
    if folder.is_relative_to(root.resolve()) or folder.name!='audit':
        raise ValueError('Keep the private light table in latest/audit')
    seal=read(folder/'Keel-Pairs.json')
    measurements=read(root/'Checks/NoseVolume.json')
    def digest(file):
        with file.open('rb') as src:
            import hashlib
            return hashlib.file_digest(src,'sha256').hexdigest()
    def url(file):
        return quote(Path(os.path.relpath(file,folder)).as_posix())
    boards={}
    plans=dict(Turn=(1248,702,2),Skin=(1248,702,2),Sides=(752,423,3),
               Front=(752,423,3),Surface=(496,279,6),Cockpit=(752,423,3),Junction=(496,279,6))
    published=folder/'Keel-Colour.json'
    if published.is_file():
        links=read(published)
        if links['targets']=={k:v['target'] for k,v in seal['cars'].items()}:
            for name,checksum in links['sheets'].items():
                assert digest(folder/name)==checksum
            plans.update(Race=(1168,292,3),Finishes=(816,510,4))
    for name,(width,height,n) in plans.items():
        source=folder/('Keel-'+name+'.webp')
        with Image.open(source) as im:
            assert im.size==(336+n*(width+9),345+11*(height+39)),source
            boards[name]=dict(w=width,h=height,full=im.size,url=url(source))
        if name in ('Turn','Skin'):
            assert digest(source)==seal['plates'][source.name]
    cars=[]
    for i,c in enumerate(GRID):
        code=c.code.replace(' ','-')
        glb=root/'GLB'/(code+'.glb')
        assert digest(glb)==seal['cars'][code]['target']
        row=measurements['cars'][code]['underside']
        assert row['previous']==BEFORE_KEEL[code]
        rec=read(folder/'after'/(code+'.json'))
        cars.append(dict(code=code,name=info[code][0],colour=info[code][1],halo=info[code][3],
                         finish=NOTES[i],rail=c.id in RAILS,parts=rec['parts'],
                         span=rec['widthMM'],axle=rec['wheelbaseMM'],values=row))
    from track_review import include_sections
    source=include_sections((here/'track_keel_review.html').read_text(encoding='utf8'))
    record=dict(mesh=measurements['mesh'],cars=cars,boards=boards)
    other=folder/'Alternate.html'
    if other.is_file() and measurements['mesh'] in other.read_text(encoding='utf8'):
        record['alternate']=other.name
    if (root/'Longitudinal.html').is_file():
        record['longitudinal']=url(root/'Longitudinal.html')
    if (root/'White/Travel.html').is_file():
        record['motion']=url(root/'White/Travel.html')
    gauge=folder/'Instruments.json'
    if gauge.is_file():
        bench=read(gauge)
        library=folder.parents[1]/'shared/Studio/Instruments.blend'
        assert digest(library)==bench['blend']
        assert digest(here/'test_frames.py')==bench['source'] and digest(here/'instruments.py')==bench['rig']
        assert bench['width']>=1920 and bench['samples']>=108
        assert set(bench['cars'])=={'W17','R26','VF-26'}
        for code,item in bench['cars'].items():
            assert digest(root/'Studio'/(code+'-hero.blend'))==item['ref']
            for mode,field in [('rack','image'),('probe','macro')]:
                picture=folder/(code+'-'+mode+'.png')
                assert digest(picture)==item[field]
                with Image.open(picture)as image:assert image.width==bench['width']
                item[mode]=url(picture)
        record['instruments']=dict(project=url(library),cars=bench['cars'])
    if (folder/'FrontStudy.html').is_file() and 'Race' in boards:
        data=(folder/'FrontStudy.html').read_text(encoding='utf8')
        if measurements['mesh'] in data:
            record['stations']='FrontStudy.html'
    assert source.count('__DATA__')==1
    content=source.replace('__DATA__',json.dumps(record,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c'))
    output=folder/'Keel.html'
    output.write_text(content,encoding='utf8')
    print(output,output.stat().st_size,flush=True)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('reference',type=Path)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--halo',action='store_true')
    group.add_argument('--capture',type=Path,metavar='TRACK')
    group.add_argument('--colour',type=Path,metavar='TRACK')
    group.add_argument('--paired',type=Path,nargs=3,metavar=('TRACK','PROOFS','BASELINE'))
    group.add_argument('--viewer',type=Path,metavar='TRACK')
    args=parser.parse_args()
    if args.viewer:viewer(args.folder,args.viewer)
    elif args.paired:paired(args.folder,*args.paired)
    elif args.capture or args.colour:
        colour(args.folder,args.reference,args.capture or args.colour,bool(args.capture))
    else:(cockpit if args.halo else build)(args.folder,args.reference)
