"""Inspection plates evaluated directly on the real cubic surfaces.

The viewing rays are orthographic, the sky is a periodic angular field.
All surfaces use one fixed field. The section grid is analytical and is
not a substitute for the separate rendered mesh wireframe inspection.
"""
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from forebody_joint_plate import SWATCH,INK,LIGHT,GREY,style,sha,publish,write_json,get


def image_field(net,span,top):
    from tip_pair_study import exterior
    from geometry import periodic
    w,h=1120,676
    s=2
    m,n=(w-20)*s,h*s
    ds=np.linspace(span,.025,m)
    axis=np.linspace(top,top-h*span/(w-20),n)
    # Keep the same orthographic zoom for every car. Only vertical
    # centering can change across cars, never across states.
    base=np.zeros((n,w*s,3),np.uint8)+[29,32,37]
    base=base.astype(np.uint8)
    flags=np.zeros((n,w*s),bool)
    grid=base.copy()
    a,b=periodic(32,20)
    off=0
    # Render only visible columns. Unlit vertical guide rays remain outside the cap.
    for cols in np.array_split(np.arange(m),14):
        rings,along=exterior(net,ds[cols])
        xyz=a@rings
        tangent=a@along
        norm=np.cross(tangent,b@rings)
        length=np.linalg.norm(norm,axis=2)
        assert np.isfinite(length).all()and length.min()>1.e-7
        norm/=length[:,:,None]
        # Reflection of the vector from the surface to the camera.
        ray=norm*(2*norm[:,:,2:])-[0.,0.,1.]
        phase=(ray@[.42,.804,.414])*19.3
        # Interpolate the reflection phase before applying the stripe threshold.
        diffuse=.97-.25*(1-abs(norm[:,:,2]))
        mint=48.+89.*abs(norm[:,:,2])
        for j,i in enumerate(cols):
            front=xyz[j,:,2]>=-1.e-6
            vis=np.flatnonzero(front)
            idx=vis[np.argsort(xyz[j,front,1])]
            z=xyz[j,idx,1]
            assert min(z)>axis[-1] and max(z)<axis[0],(z.min(),z.max(),axis[0],axis[-1])
            mask=(axis>z[0])&(axis<z[-1])
            v=axis[mask]
            if not len(v):continue
            r=np.interp(v,z,phase[j,idx])
            gray=np.interp(v,z,diffuse[j,idx])*(28.+209.*np.clip(.5+np.sin(r)*8.,0.,1.))
            base[mask,i]=np.column_stack((gray*.981,gray*.991,gray+1))
            flags[mask,i]=True
            gray=np.interp(v,z,mint[j,idx])
            flanks=xyz[j,::20]
            line=(np.abs(v[:,None]-flanks[flanks[:,2]>=-1.e-6,1]).min(1)<.248)
            if abs(ds[i]/20-round(ds[i]/20))*20<.215:line[:]=True
            tone=np.column_stack((gray*.87,gray*.945,gray))
            tone[line]=[205.,220.,230.]
            grid[mask,i]=tone
            off+=len(v)
    assert off>.18*m*n and not flags[[0,-1]].any()
    return tuple(Image.fromarray(p).resize((w,h),Image.Resampling.LANCZOS)for p in (base,grid))


def graph(canvas,c,old,now,accent):
    from tip_pair_study import exterior
    from geometry import periodic
    # Explicitly distinguish real contours from an amplified deviation.
    x0,y0=1162,1668
    w,h=1120,330
    draw=ImageDraw.Draw(canvas)
    draw.rectangle((x0,y0,x0+w-1,y0+h-1),fill='#1d2025')
    ds=np.linspace(.03,710.,1040)
    a,b=(periodic(32,6)[0]@exterior(part.data[0],ds)[0]for part in (old,now))
    upper=b[:,:,1].max(1)-a[:,:,1].max(1)
    lower=b[:,:,1].min(1)-a[:,:,1].min(1)
    extra=upper-lower
    num=max(.2,np.ceil(np.abs(extra).max()*10)/10)
    x=x0+103+(710.-ds)*.971
    middle=y0+170
    for y in (middle-99,middle,middle+99):
        draw.line((x0+103,y,x0+795,y),fill='#6a7179'if y==middle else '#42474e',width=1)
    for v in (-num,0.,num):
        draw.text((x0+86,middle-v*99/num),('%+.1f'%v if v else '0'),font=style(24,'mono'),fill=GREY,anchor='rm')
    for p in (700,500,300,150,0):
        u=x0+103+(710-p)*.971
        draw.line((u,middle-99,u,middle+99),fill='#404750')
        draw.text((u,y0+302),str(p),font=style(22,'mono'),fill=GREY,anchor='mm')
    draw.text((x0+22,y0+28),'厚度变化  /  mm',font=style(25,'bold'),fill=LIGHT,anchor='lm')
    draw.text((x0+800,y0+28),'距鼻尖  /  mm',font=style(24),fill=GREY,anchor='rm')
    draw.line(list(zip(x,middle-extra*99/num)),fill=accent,width=4,joint='curve')
    for j,(label,arr)in enumerate((('最大增厚',extra.max()),('最大减薄',extra.min()))):
        draw.text((x0+882,y0+58+135*j),label,font=style(26),fill=GREY,anchor='lm')
        draw.text((x0+876,y0+115+135*j),'%+.2f'%arr,font=style(48,'mono'),fill=LIGHT,anchor='lm')

def chart(stage,c,code,plan,before,after,survey,display,authors):
    from geometry import periodic
    from tip_pair_study import exterior
    from forebody_contour import convert
    import json
    dest=stage/'audit'/(code+'-Stations.webp')
    note=stage/'checks'/(code+'-Stations.json')
    prior=get(note)if note.is_file()else{}
    if prior:assert prior['code']==code and prior['before']['net']==plan['parent']
    accent=SWATCH[code]
    sheet=Image.new('RGB',(2324,2114),INK)
    draw=ImageDraw.Draw(sheet)
    draw.rectangle((42,32,53,101),fill=accent)
    draw.text((83,64),code+'   /   鼻尖曲面',font=style(52,'bold'),fill=LIGHT,anchor='lm')
    draw.text((2282,48),'ATELIER    /    2026      +      FOREBODY',font=style(29,'mono'),fill=accent,anchor='rm')
    draw.text((2282,90),'侧向平行投影   ·   同一反射场   ·   距鼻尖  0 – 440 mm',font=style(25),fill=GREY,anchor='rm')
    span=440.
    rings=periodic(32,10)[0]@exterior(before.data[0],np.linspace(.01,span,150))[0]
    low=rings[:,:,1].min();high=rings[:,:,1].max()
    top=(low+high)*.5+676.*span/2200.
    if high+4>=top:raise ValueError((code,low,high,top))
    for j,part in enumerate((before,after)):
        x=(42,1162)[j]
        draw.text((x+8,153),'01    精修前'if not j else'02    精修后',font=style(33,'bold'),fill=LIGHT,anchor='lm')
        stripes,grid=image_field(part.data[0],span,top)
        sheet.paste(stripes,(x,196))
        # Same axes as above. Switch to section lines on a shallow grey field.
        draw.text((x+8,920),'截面网格     /     轴向间距 20 mm',font=style(26),fill=GREY,anchor='lm')
        sheet.paste(grid,(x,959))
    draw.rectangle((1158,196,1165,871),fill=INK)
    draw.rectangle((1158,959,1165,1634),fill=INK)
    graph(sheet,c,before,after,accent)
    draw.text((46,1702),'实拍测厚    /    平均绝对误差',font=style(32,'bold'),fill=LIGHT,anchor='lm')
    draw.text((1108,1704),'原图像素',font=style(26),fill=GREY,anchor='rm')
    a=survey['before']['paired'];b=survey['after']['paired']
    for j,k in enumerate(a):
        y=1784+76*j
        label={'side':'侧视','gp':'赛道斜视','bahrain':'巴林','profile':'侧视','japan':'日本'}.get(k,Path(k).stem)
        n=a[k]['all']['n']
        draw.text((48,y),label,font=style(32),fill=LIGHT,anchor='lm')
        draw.text((574,y),f'{n} 列',font=style(25),fill=GREY,anchor='rm')
        draw.text((830,y),'%.3f'%a[k]['all']['mae'],font=style(42,'mono'),fill=GREY,anchor='rm')
        draw.text((899,y),'→',font=style(33),fill=GREY,anchor='mm')
        draw.text((1108,y),'%.3f'%b[k]['all']['mae'],font=style(42,'mono'),fill=accent,anchor='rm')
    draw.line((42,2028,2282,2028),fill='#4a4f55',width=1)
    draw.text((42,2068),'同列上下轮廓的投影间距仅供机位内比较。右图为模型截面变化，正值表示增厚。',font=style(24),fill=GREY,anchor='lm')
    draw.text((2282,2067),'B-SPLINE    /    '+survey['after']['net'][:12].upper(),font=style(25,'mono'),fill=GREY,anchor='rm')
    h=publish(dest,sheet,prior.get('sha256'))
    raw=dict(code=code,file=dest.name,sha256=h,authors=authors,plan=plan,
             before=survey['before'],after=survey['after'],display=display['sha256'],script=sha(Path(__file__)))
    write_json(note,json.loads(json.dumps(raw,allow_nan=False,default=convert)))
    print('Review',code,dest.name,h,flush=True)
