"""Publish compact, inspectable matched livery triptychs. No colour matching
of output frames, blurring, local grades or retouching of the photographs.
Scores below are relative image statistics. They are not reflectance data.
"""
import os,sys,json
from pathlib import Path
from PIL import Image,ImageDraw
import numpy as np
from forebody_joint_plate import INK,SWATCH,GREY,LIGHT,style,write_json,publish,get,sha,remove_sources
import forebody_paint_review as meter
from forebody_paint_review import images,ref,profile,study,entries,grid
FOCUS={
 "W17": "银色鼻脊、青绿包边与 AMG 黑字",
 "SF-26": "鼻尖的红黑收口、矩形厂徽与侧面白字",
 "MCL40": "橙黑分色、DP World 标志与澳洲站侧标",
 "RB22": "蓝色碳纤底、红牛图案与黄色鼻尖",
 "AMR26": "绿色金属漆的上缘、黄绿细线和翼徽",
 "A526": "蓝色鼻尖、粉色中心区和 Halo 包边",
 "FW48": "蓝色底漆、红白细线和分行字标",
 "VCARB-03": "进气口的碳纤唇边、Ford 椭圆标与细字",
 "VF-26": "白色鼻脊、红色回边与 Orion180 字标",
 "R26": "银灰金属漆、黑色下切与 NEXO 字标",
 "MAC-26": "黑白反色、侧面手写体与 Gainbridge 字标"
}
# Registered race-camera projections on the chassis millimetre datum.
# Use only the projected frame centre and magnitude of the X axis. Do
# not warp one camera image into another or mask out differences.
VIEWS={"W17":[[[-0.21028108812565416,-0.003966223551323394,0.034589403464781426],[0.002109877527934529,-0.2128187727246064,-0.011576362875579494]],[566.0658321691626,261.34975783094944]],"SF-26":[[[-0.21048916639242737,-0.003022654303936006,0.02784031053167445],[0.002020312132271351,-0.21219227005674188,-0.0077632058568011565]],[574.7038070482037,259.9975033407912]],"MCL40":[[[-0.21393244465009764,-0.002020471895224639,-0.020891921305846127],[0.002782422408420993,-0.21480301172152355,-0.007718149868994911]],[568.8981127801766,265.606426380543]],"RB22":[[[-0.20990752071313667,-0.002244380205353314,0.02950801102798249],[0.0012771881903129215,-0.21186290439279665,-0.007028921812401541]],[569.0268448954037,257.39168253818855]],"AMR26":[[[-0.19875637900862156,-0.0029692893024485063,-0.020031708916026954],[0.0035539869475579074,-0.1996733722068067,-0.005665496096152978]],[538.4844263626768,236.74209754831324]],"A526":[[[-0.20617058370827698,-0.0025346446039595815,0.013325969866516784],[0.0020346125565670705,-0.20645937780163817,-0.007791094420453633]],[551.0572713209426,230.1513802085092]],"FW48":[[[-0.20028389072266323,-0.0012748308043243686,-0.027469605718539916],[0.002579639377645531,-0.20192603671339063,-0.009437291604222268]],[562.0662817169033,231.62671654412708]],"VCARB-03":[[[-0.20233645176304996,-0.0026491325977537187,0.02206512903255877],[0.0019925046741345424,-0.20345042016572243,-0.006154997507679715]],[593.9822506570695,230.3515208253092]],"VF-26":[[[-0.20670764022027496,-0.005232893928055728,0.01531693270584252],[0.004585979730032086,-0.20710005113376126,-0.00886440872937656]],[568.1578908106849,253.1363545878003]],"R26":[[[-0.1969483775842983,-0.0027094827983505,0.009790511815906575],[0.0024703676050691174,-0.19713477659916903,-0.004861686007018872]],[543.85154229044,232.44096286331782]],"MAC-26":[[[-0.1978282091817486,-0.001114108082047291,-0.009928671145852648],[0.0013704560267079784,-0.19801025584667642,-0.005087290576648694]],[560.1022118833434,229.41084024152812]]}

def crop(code,size,centre,length,ratio,scale):
    a,b=map(np.array,VIEWS[code])
    x,y=a@np.array(centre)+b
    w=length*np.linalg.norm(a[:,0])
    h=w*ratio
    x,y=np.clip((x,y),(w*.5,h*.5),np.array(size)-[w*.5,h*.5])
    return tuple(float(v)*scale for v in (x-.5*w,y-.5*h,x+.5*w,y+.5*h))


def read_pairs(code,work,job):
    frames={};temp={};notes=[]
    for k in (1,2):
        pair=job['views'][str(k)]
        imgs=[]
        for n,item in enumerate(pair['views']):
            p=profile/item['file']
            check=p.with_suffix('.json')
            assert p.name==f'Coat-{k}-{n}.png'and not p.is_symlink()and not check.is_symlink()
            register=get(check)
            assert sha(p)==register['sha256']==item['sha256']
            q=register['identity']
            assert q['code']==code and q['rig']==pair['rig'] and q['side']==n and q['view']==k
            assert q['sources']==job['sources'] and q['samples']==pair['samples']
            with Image.open(p)as im:
                assert im.width==q['width']
                imgs.append(im.convert('RGB'))
            temp[p.name]=item['sha256']
            notes.append((check,sha(check)))
        assert imgs[0].size==imgs[1].size
        before,after=imgs
        region=job['sources']['camera'] if k==2 else (0,0,3200,1800)
        def sample(im):
            roi=im.crop(tuple(round(v*im.width/3200)for v in region)) if k==2 else im
            return np.asarray(roi,dtype=np.int16)
        a,b=map(sample,imgs)
        assert min(a.std(),b.std())>9.,(code,k,a.std(),b.std())
        d=np.max(np.abs(a-b),axis=2)
        pair.update(size=before.size,changed=int((d>8).sum()),pixels=int(d.size),peak=int(d.max()))
        assert pair['changed']>120 and pair['peak']>20,(code,k,pair['changed'],pair['peak'])
        frames[k]=imgs
    return frames,temp,notes


def meter_pair(code,group):
    mask=profile/(code+'-course-index.npz')
    with np.load(mask,allow_pickle=False)as f:bands={k:f[k].astype('i')for k in meter.FIELDS}
    rows={k:meter.measure(v.resize(group[0].size,Image.Resampling.LANCZOS),bands)
          for k,v in zip(['photo','base','edition'],group)}
    error={k:meter.delta(rows['photo'],rows[k])for k in ('base','edition')}
    return dict(mask=sha(mask),states=rows,error=error)


def grade(work,code):
    assert work==profile.parent and work.name=='latest'
    pending=study/'Coat.pending.json'
    job=get(pending)
    assert not pending.is_symlink()and code==job['code']and job['sources']['board']==sha(Path(__file__))
    test=job['sources']['test']
    base='Coat-proof'if test else code+'-Surface'
    meta=study/(base+'.json')
    out=(profile if test else work/'audit')/(base+'.webp')
    frames,trash,notes=read_pairs(code,work,job)
    t=entries[grid[code]]
    photo,_,_=images(code)
    angle,=[p for p in t['photographs']if p['usage']=='oblique']
    assert sha(ref/angle['file'])==angle['sha256']
    oblique=Image.open(ref/angle['file']).convert('RGB')
    job.update(photos=[t['profile'],angle],measure=meter_pair(code,[photo]+frames[1]))
    width=1032;gap=14;pad=52
    ratio=photo.height/photo.width
    boxes=[
        ('01    整车侧影',None,round(width*ratio)),
        ('02    鼻锥下沿与前翼',((-2310,315,-85),1275),426),
        ('03    前悬架上方与座舱前缘',((-1075,503,-207),1240),401),
        ('04    Halo 弧线与前支座',((-340,768,-130),1300),389),
        ('05    鼻尖色块与印花',None,788)]
    head=215;line=73
    sheet=Image.new('RGB',(pad*2+3*width+gap*2,head+sum(h+line for _,_,h in boxes)+134),INK)
    g=ImageDraw.Draw(sheet)
    tone=SWATCH[code]
    end=sheet.width-pad
    g.text((pad,27),code+'    /    赛道光线下的涂装与材质',fill=LIGHT,font=style(49,'bold'))
    g.text((pad,105),FOCUS[code],fill=GREY,font=style(31))
    g.text((end,47),'PADDOCK     /     ATELIER     2026',fill=tone,font=style(28,'mono'),anchor='rt')
    g.line((pad,156,end,156),fill='#4a4d51',width=2)
    labels=('实拍参考','调整前','调整后')
    for j,label in enumerate(labels):
        g.text((pad+j*(width+gap),170),label,font=style(32,'bold'),fill=tone if j==2 else LIGHT)
    y=head
    checks=[]
    for i,(name,info,h)in enumerate(boxes):
        g.text((pad,y+16),name,fill=GREY,font=style(28))
        units=[photo]+frames[1]if i<4 else [oblique]+frames[2]
        source=angle['file']if i==4 else t['profile']['file']
        g.text((end,y+19),source,fill=GREY,font=style(22,'mono'),anchor='rt')
        y+=line
        for j,im in enumerate(units):
            if i==4:
                bounds=job['sources']['camera']
                x0,y0,x1,y1=tuple(round(z*im.width/3200.)for z in bounds)
                box=(x0,y0,x1,y1)
            elif info:
                box=crop(code,photo.size,info[0],info[1],h/width,im.width/photo.width)
                box=(max(0,box[0]),max(0,box[1]),min(im.width,box[2]),min(im.height,box[3]))
            else:box=(0,0,*im.size)
            frame=im.crop(box)
            scale=min(width/frame.width,h/frame.height)
            unit=frame.resize((round(scale*frame.width),round(scale*frame.height)),Image.Resampling.LANCZOS)
            sheet.paste(unit,(pad+j*(width+gap)+(width-unit.width)//2,y+(h-unit.height)//2))
            checks.append(dict(row=i,column=j,box=list(box),size=list(im.size)))
        y+=h
    g.line((pad,y+26,end,y+26),fill='#4a4d51',width=2)
    g.text((pad,y+49),'两次渲染沿用同一机位、灯光和曝光。实拍来自不同赛段，天气、车手、车号和赞助贴花可能有差异。',fill=GREY,font=style(26))
    g.text((end,y+56),code,anchor='rt',font=style(23,'mono'),fill=tone)
    if test:sheet.thumbnail((1560,1960),Image.Resampling.LANCZOS)
    expected=get(meta)['sha256']if meta.is_file()else None
    job.update(sha256=publish(out,sheet,expected),file=out.name,dimensions=sheet.size,crops=checks)
    write_json(meta,job)
    assert sha(out)==get(meta)['sha256']
    remove_sources(profile,trash)
    for q,h in notes:
        assert q.parent==profile and not q.is_symlink()and sha(q)==h
        q.unlink()
    pending.unlink()
    print('Track paint',code,out.name,job['dimensions'],flush=True)


if __name__=='__main__':
    assert __debug__
    grade(Path(sys.argv[1]),sys.argv[2])
