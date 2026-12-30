"""Independent visibility checks near the three tips obscured in the pit-wall views.

The left and middle panels use the unchanged lens. The right panel registers
only the port or terminal point, with the offset explicitly retained. Tests
of cross-section thickness are local and never extrapolate past a plate.
"""
from pathlib import Path
import json
import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull
from forebody_joint_plate import sha, style, publish, write_json, LIGHT, GREY, INK, SWATCH
from forebody_bridge_sight import oblique, orthographic, rays, trace
from forebody_mounted_outline import contour, statistics
from forebody_vcarb_survey import views, BANDS, HASH
from forebody_sakhir_survey import SIDE, HASH as TESTS
from registration import parts
from ray_tree import read_block
from grid import GRID

FERRARI='MoreViews/australia-4.webp'
CALIBRATION=[-.819765219,1.18184956,-.796174981,190.,.436667979,464.9494466,403.5013994]
PHOTOS={FERRARI:'876c258741d13d40020b494a890369533f14aa489da3c9235932efb07934443f',
        **HASH,SIDE['RB22'][0]:TESTS[SIDE['RB22'][0]]}
WINDOWS={FERRARI:(264,412,376,188),'gp-rb-9.webp':(732,1340,442,221),
         'gp-rb-6.webp':(2140,1360,442,221),'bahrain-07-redbull.webp':(2220,1023,374,187)}
SHADES=np.array([[31,36,43],[84,91,101],[85,148,170],[248,183,62],[24,59,78],[192,128,45],[33,38,47]],'u1')


def body(raw,car):
    v,f,tags=parts(raw,car)
    panels=np.vstack([read_block(raw,i)[0] for i in (0,GRID.index(car)+1)])
    g,m=divmod(panels[f[:,0],6],32)
    group=np.ones(len(f),'u1')
    group[tags['plane']]=2
    group[(g==1)&(m==0)]=4
    # The rear monocoque shares the paint of the nose. Seeing it through
    # the aperture does not mean that the tip is physically filled in.
    group[tags['nose'] & (v[f,0].mean(1)<-1760.)]=3
    group[(g==0)&(m==0)&(v[f[:,0],0]<-2800.)]=5
    group[(g==0)&(m==8)&(v[f[:,0],0]<-2800.)]=6
    use=tags['car']
    return v,f[tags['nose']],rays(v,f[use],group[use])


def viewpoint(t):
    return oblique(dict(lens=list(t),size=[1],width=1))


def windows(fore,raw):
    for code in ('SF-26','VCARB-03','RB22'):
        car,=[c for c in GRID if c.code.replace(' ','-')==code]
        v,faces,cast=body(raw,car)
        if code=='SF-26':
            lens=viewpoint(CALIBRATION)
            centre=lens[0](np.array([[-2858.35,196.0625,0.]]))[0]
            yield car,FERRARI,lens,cast,centre,np.array([444.5,510.5]),(196,698)
        elif code=='VCARB-03':
            port=json.loads((fore/'Checks/VCARB-03-Struts.json').read_bytes())['photo']
            for key,t in views(car):
                lens=viewpoint(t)
                assert np.allclose(port[key]['pose'],t) and port[key]['image']==HASH[key]
                yield car,key,lens,cast,np.array(port[key]['port']),np.array(BANDS[key][0]),(0,0)
        else:
            key,az,el,a,b=SIDE[code]
            lens=orthographic(car,dict(azimuth=az,elevation=el),
                              dict(probes=dict(front=dict(fitted=a),rear=dict(fitted=b))))
            projected=lens[0](v[np.unique(faces)])
            yield car,key,lens,cast,projected[projected[:,0].argmax()],np.array([2535.,1158.5]),(0,0)


def diameter(image,mark,cast,lens,key):
    # Inner dark run on the central scan line. Vary the photometric threshold,
    # report its interval separately from the CAD visibility measurement.
    x,y=np.floor(mark).astype(int)
    spread=20 if key==FERRARI else 40
    row=np.asarray(image.convert('L'))[y,x-spread:x+spread]
    def width(mask):
        at=len(mask)//2
        assert mask[at]
        a=np.flatnonzero(~mask[:at])[-1]+1
        b=at+np.flatnonzero(~mask[at:])[0]
        return float(b-a)
    measured=[width(row<th) for th in (24,36,48)]
    span=2*spread
    mask,=trace([cast],lens,x-spread,y,span,1,8)
    outside=width(mask[4]!=3)/8.
    bore=width(mask[4]==6)/8.
    assert bore<=outside and bore>=measured[0]-.08*outside
    return dict(observed=measured,borePx=bore,outerPx=outside,
                inside=bool(bore<=measured[1]<=outside),rimIncludedPx=outside-bore)


def nose_profile(raw, car, lens, mark, point, image):
    v,f,tags=parts(raw,car)
    nose=v[np.unique(f[tags['nose']])]
    body=lens[0](v)[f[tags['nose']]]
    cols=np.arange(2523,2531)
    xs=cols+.5-mark[0]+point[0]
    _,stations=contour(body,2420,2568,xs)
    roi=np.asarray(image)[1121:1187,cols].astype('i2')
    samples=[]
    for i,x in enumerate(cols):
        side=roi[:,i,:]
        high=1121+int(np.flatnonzero((side[:,0]-side[:,2]>30)&(side[:,0]>150))[0])
        low=1122+int(np.flatnonzero(side[:,0]<91)[-1])
        a,b=stations[xs[i]]
        assert low>high
        samples.append(dict(x=int(x),photo=[high,low],model=[a,b],delta=(b-a)-(low-high)))
    # Test the focal ambiguity, fitting only the front tyre silhouettes and
    # the two hubs. Never include nose picks in the camera objective.
    key,az,el,front,rear=SIDE['RB22']
    common=read_block(raw,0)[0]
    wheels=[]
    for g in (8,9):
        wheel=common[common[:,6]==g*32+5,:3].astype(float)/8.
        wheel[:,0]+=3390-car.wheelbase
        wheels.append(wheel)
    x=np.arange(1830,2162)
    x=x[((x>1857)&(x<2028))|((x>2063)&(x<2121))]
    pick=np.asarray(image)[883:1067,x].astype('i2')
    top=((pick[:,:,2]-pick[:,:,0]<51)|(pick[:,:,2]<135)).argmax(0)+883
    def upper(pts):
        ring=pts[ConvexHull(pts).vertices]
        ring=np.roll(ring,-np.argmin(ring[:,0]),0)
        up=ring[:np.argmax(ring[:,0])+1]
        return np.interp(x+.5,up[:,0],up[:,1])
    def photo(angles,d):
        yaw,elev=angles
        back=np.array([-np.sin(yaw)*np.cos(elev),np.sin(elev),-np.cos(yaw)*np.cos(elev)])
        right=np.array([-np.cos(yaw),0.,np.sin(yaw)])
        r=np.stack((right,np.cross(right,back)))
        def screen(p):
            a=p-np.array([0.,400.,0.])
            return a@r.T/(1.-a@back[:,None]/d)
        a,b=screen(np.array([[1745.,355.,-932.],[car.front,353.,-930.]]))
        u,w=b-a
        U,W=np.subtract(front,rear)
        m=np.array([[U*u+W*w,U*w-W*u],[W*u-U*w,U*u+W*w]])/(u*u+w*w)
        return lambda p:(screen(p)-a)@m.T+np.asarray(rear)
    def cost(angles,d):
        proj=photo(angles,d)
        return np.minimum(*(upper(proj(w)) for w in wheels))-top
    poses=[]
    for distance in (35,45,55,70,95,120):
        fit=least_squares(cost,[az,el],args=(distance*1000.,),loss='soft_l1',f_scale=1.5)
        xy=photo(fit.x,distance*1000.)(nose)
        poses.append(dict(m=distance,tyre=float(abs(fit.fun).mean()),end=xy[np.argmax(xy[:,0])].tolist()))
    return dict(rows=samples,thicknessPx=statistics([r['delta'] for r in samples]),
                poseTests=poses,rangePx=np.ptp([p['end'] for p in poses],axis=0).tolist())


def edge_sheet(root,mesh,ref,work,*,test=False):
    raw=mesh.read_bytes()
    output=work/'audit'/('TerminalTrial.webp' if test else 'Terminal.webp')
    receipt=work/'checks'/(output.stem+'.json')
    assert output.exists()==receipt.exists()
    old=None
    if receipt.exists():
        prior=json.loads(receipt.read_bytes())
        assert prior['file']==output.name and prior['sha256']==sha(output)
        old=prior['sha256']
    source={p.name:sha(p) for p in (Path(__file__),Path(__file__).with_name('forebody_bridge_sight.py'),
            Path(__file__).with_name('forebody_vcarb_survey.py'),Path(__file__).with_name('forebody_sakhir_survey.py'))}
    doc=dict(file=output.name,mesh=sha(mesh),sources=source,photos=PHOTOS,
             registration=sha(root/'Checks/VCARB-03-Struts.json'),views=[])
    names=['墨尔本  ·  正前方','上海  ·  正前方','上海  ·  斜前方','巴林  ·  正侧面']
    cell=756
    sheet=Image.new('RGB',(2376,2214),INK)
    pen=ImageDraw.Draw(sheet)
    def caption(x,y,s,size,colour=GREY,weight='regular'):
        face=style(size,weight)
        assert pen.textlength(s,font=face)+x<sheet.width-12,(x,s)
        pen.text((x,y),s,font=face,fill=colour)
    caption(36,27,'鼻尖遮挡复核',46,LIGHT,'bold')
    caption(420,46,'前翼端板挡住的下缘不能靠色界推断。这里保留原始投影，再单独检查开口和鼻尖的局部厚度。',25)
    for j,label in enumerate(('实拍  /  原图裁切','模型  /  从镜头看见的第一个零件','局部对齐  /  只平移轮廓，不缩放')):
        caption(36+j*774,111,label,23,LIGHT,'bold')
    palette=np.array(SHADES,'u1')
    for i,(car,key,lens,cast,point,mark,shift) in enumerate(windows(root,raw)):
        code=car.code.replace(' ','-')
        assert sha(ref/key)==PHOTOS[key]
        im=Image.open(ref/key).convert('RGB')
        if any(shift):
            im=im.crop((*shift,im.width,im.height))
        a,b,w,h=WINDOWS[key]
        dt=point-mark
        pic=im.crop((a,b,a+w,b+h))
        mask,=trace([cast],lens,a,b,w,h,3)
        assert (mask==3).sum()>1000 and (mask==2).sum()>1000
        model=Image.fromarray(palette[mask])
        aligned=(lambda xyz:lens[0](xyz)-dt,lambda xy:lens[1](xy+dt))
        local,=trace([cast],aligned,a,b,w,h,3)
        spec=dict(code=code,source=key,bounds=[a+shift[0],b+shift[1],w,h],
                  projected=point.tolist(),landmark=mark.tolist(),modelMinusImagePx=dt.tolist(),
                  visible={str(k):int((mask==k).sum()) for k in range(len(SHADES))})
        if code=='RB22':
            metrics=nose_profile(raw,car,lens,mark,point,im)
            score=metrics['thicknessPx']['mae']
            evidence=f'末端 8 列可见截面  ·  厚度平均绝对差 {score:.2f} px'
        else:
            metrics=diameter(im,mark,cast,aligned,key)
            lower,_,upper=metrics['observed']
            limit=f'{lower:.0f}–{upper:.0f}' if lower!=upper else f'{lower:.0f}'
            evidence=f'暗部 {limit} px    模型内孔 {metrics["borePx"]:.1f} px    含外沿 {metrics["outerPx"]:.1f} px'
        spec['metrics']=metrics
        doc['views'].append(spec)
        row=164+458*i
        caption(36,row,code+'     '+names[i],24,SWATCH[code],'bold')
        caption(810,row,f'基准点偏差     X  {dt[0]:+.2f} px       Y  {dt[1]:+.2f} px',23)
        caption(1584,row,evidence,23,LIGHT)
        # Outline only visible returns. Do not fill gaps across an intervening panel.
        rgb=np.asarray(pic.resize(model.size,Image.Resampling.LANCZOS)).copy()
        from scipy.ndimage import binary_erosion
        for k,shade in ((4,(72,204,242)),(3,(255,187,55)),(6,(237,242,245))):
            flag=local==k
            rim=flag&~binary_erosion(flag,iterations=2,border_value=1)
            rgb[rim]=shade
        for j,img in enumerate((pic,model,Image.fromarray(rgb))):
            sheet.paste(img.resize((cell,cell//2),Image.Resampling.LANCZOS),(36+j*774,row+48))
        print(code,key,evidence,flush=True)
    for left,k,label in ((36,3,'前部鼻锥'),(338,2,'前翼及端板'),(667,4,'支柱等碳纤件'),(1056,1,'其余可见结构')):
        pen.rounded_rectangle((left,2023,left+32,2047),4,fill=tuple(SHADES[k]))
        caption(left+52,2017,label,23)
    caption(1584,2017,'白线为内孔，右栏以孔心或最前点为基准。',23)
    span=doc['views'][-1]['metrics']['rangePx'][0]
    caption(36,2079,f'红牛的侧照以前后轮心定标。改变假设拍摄距离后，鼻尖横向投影可相差 {span:.1f} 像素。只用这八列无法确定是否要改动鼻锥长度。',24,LIGHT)
    caption(36,2133,'测量单位为各张原图的像素。暗部宽度随反光和亮度阈值变化。小红牛两张图的读数都在内孔与外沿之间，保留孔径。',22)
    doc['sha256']=publish(output,sheet,old)
    write_json(receipt,doc)


if __name__=='__main__':
    from argparse import ArgumentParser
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('root',type=Path)
    ap.add_argument('mesh',type=Path)
    ap.add_argument('work',type=Path)
    ap.add_argument('--trial',action='store_true')
    args=ap.parse_args()
    edge_sheet(args.root,args.mesh,args.work.parent/'shared/reference',args.work,test=args.trial)
