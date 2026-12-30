"""Independent edge and duct surveys for cars without paired thickness readings.

An inlet-relative projection is not a measurement of the skin's thickness.
Preserve the installed side profile, transverse section widths and wheel
location, and re-check the actual assembled structure.
"""
import os,json
from pathlib import Path
from dataclasses import replace
from argparse import ArgumentParser
import numpy as np
from forebody_caps import get,digest,authors,source
from forebody_photograph import setup,mounted,rounded,review,cap,measure
from forebody_mould import cubic_station


def signatures():
    return {**authors(),Path(__file__).name:digest(Path(__file__))}


def duct(part,d):
    # Translate all throat rings by the same height.
    # Tangency travels through three more outer rows. Keep the plan view,
    # tube length and aperture dimensions, including the two wall returns.
    q=part.data[0].copy()
    q[:6,:,1]+=d[0]
    q[6:10,:,1]+=np.asarray(d[1:5])[:,None]
    for i,a in enumerate(d[5:]):
        y=q[8+i,:,1]
        low=np.maximum(0.,y[0]-y)
        y+=a*low/cubic_station(low).max()
    assert np.allclose(q[:6,:,1]-part.data[0][:6,:,1],d[0],rtol=0.,atol=1.e-9)
    return replace(part,data=(q,*part.data[1:]))


def aperture(c,part):
    from PIL import Image
    import nose_grid_b as b
    v=cap(part)
    q=part.data[0]
    code='VCARB-03'
    centre=q[3].mean(axis=0)
    centre[0]=q[7,0,0]
    result={}
    for key,name,cx,cy,offsets,start,end in b.front_views:
        if code!=key:continue
        if name==b.alternate[code]['file']:pose=b.camera(code,name)[0]
        else:
            pose=np.array(b.oblique[c.id],float)
            pose[4:]*=3200/768
        uv,sign=b.projection(c,pose)
        o=uv(centre[None,:])[0]
        first=(sign*uv(v.reshape(-1,3))[:,0]).min()
        x=sign*(o[0]+np.array(offsets))-first
        _,h=b.edges(v,uv,sign,x)
        with Image.open(b.ref/name)as im:
            measured=[]
            for dx in offsets:
                a=np.asarray(im.crop((cx+dx-2,cy+start,cx+dx+3,cy+end)),float)
                measured.append(int(start+np.diff(a.mean((1,2))).argmax()+1))
        residual=h[:,1]-o[1]-measured
        assert len(measured)==3
        result[name]=dict(all=measure(residual),alternate=measure(residual[1::2]),x=offsets,
                          photo=measured,y=rounded(o[1]-cy),station=rounded(h[:,3]))
    assert len(result)==2
    return result


def shoulders(part,d):
    q=part.data[0].copy()
    # Redistribute shoulder curvature. The crown, keel, +/-width and
    # silhouette sections stay fixed in space, as do all inlet datums.
    w=np.array([0.,.08,.41,.76,1.,.8,.45,0.,0.,0.,.45,.8,1.,.76,.41,.08])
    for n,a in enumerate(d):
        start=16 if n>=3 else 0
        q[n%3+1,start:start+16,1]+=a*w
    assert np.array_equal(q[:,::8],part.data[0][:,::8])
    return replace(part,data=(q,*part.data[1:]))


def traces(c,part):
    import tip_pair_study as t
    key='SF-26'
    hits=t.trace(key,c,part.data[0])
    points=[v for v in t.EDGE['rows'][key]['points'] if v.get('usable')]
    assert [r['index']for r in points]==[5,8,9]
    target=np.array([v['signed']for v in points])
    return {key:dict(all=measure(r['calc']-target),alternate=measure((r['calc']-target)[::2]),
                     camera=key,station=rounded(r['xf']),landmarks=[5,8,9],datum=rounded(target))
            for key,r in hits.items()}


def revise(code,before,plan):
    from forebody_checks import skin,changed_indices
    from forebody_front_package import fingerprint
    stock=skin(before)
    assert before[0]is stock and fingerprint(stock.data[0])==plan['parent']
    adjust={'VCARB-03':duct,'SF-26':shoulders}[code]
    assert adjust.__name__==plan['survey']
    result=before.copy()
    result[0]=adjust(stock,plan['moves'])
    assert changed_indices(before,result)==[0]
    return result


def survey(c,code,base,new):
    from geometry import periodic
    from tip_pair_study import exterior
    from tip_sweep import states
    from forebody_checks import mesh_verify,section_report,bridges,gauge
    def meter(pieces):
        part=pieces[0]
        rec=review(c,pieces)
        rec['flow']=rounded(states(part.data[0]))
        rec['landmarks']=(traces if code=='SF-26' else aperture)(c,part)
        if code=='VCARB-03':
            for k,v in rec['landmarks'].items():
                # The baseline lens places the port on the original nose.
                # On the replacement measure from the port that actually moved.
                rec['views'][k]['aperture']=v['all']
                rec['views'][k]['registration'][1]=v['y']
        return rec
    a,b=meter(base),meter(new)
    assert a['halo']==b['halo'] and a['net']!=b['net']
    assert b['upper']['meanPx']<=a['upper']['meanPx']+.0005
    for name,now in b['landmarks'].items():
        old=a['landmarks'][name]
        for key in ('all','alternate'):
            x,y=old[key],now[key]
            assert x['n']==y['n'] and y['mae']<x['mae'],(code,name,x,y)
            assert np.max(np.abs(y['delta'])-np.abs(x['delta']))<.001
        if code=='VCARB-03':assert abs(now['y'])<abs(old['y'])
    flow=np.subtract(b['flow'],a['flow'])
    assert min(b['flow'][-2:])>.08 and max(flow[:4])<=.381 and flow[4]<=0,(code,flow)
    cuts=np.r_[np.arange(2.,710.,2.),np.arange(710.,1851.,10.)]
    def wall(p):return periodic(32,4)[0]@exterior(p.data[0],cuts)[0]
    x,y=wall(base[0]),wall(new[0])
    delta=y-x
    assert abs(delta[:,:,[0,2]]).max()<1.e-7 and abs(delta[cuts>=710.]).max()<.0001
    thickness=np.ptp(y[:,:,1],axis=1)-np.ptp(x[:,:,1],axis=1)
    assert thickness.min()>=-1.501
    if code=='SF-26':assert abs(thickness).max()<.0001
    envelope=dict(cuts=len(cuts),firstProtected=710.,peak=rounded(abs(delta).max()),
                  longitudinalAndTransverse=0.,deepening=rounded(thickness.max()),thinning=rounded(thickness.min()))
    info=mesh_verify(new[0],True)
    assert min(info['rawArea'],info['mobileArea'])>0
    bound=section_report(c,new[0])
    guide=gauge(c,new[0])[0]
    pack=bridges(c,new)
    for q in pack.values():assert q['faces']['zero']==q['faces']['reversed']==0
    for entry in [bound,*[q['limits']for q in pack.values()]]:
        assert min(entry[k]for k in ('reach','clearanceFront','minimumCover','side','keel','crown'))>.25
    assert bound['radius950']>=20 and bound['radiusXA']>=45
    assert bound['minimumCurvaturePerM']>0 and bound['flankAngleDeg']<.0001
    assert min(guide[k]for k in ('Full','ground','roof','width','negative'))>0 and guide['radius']>45
    print('Sight lines',code,{k:[a['landmarks'][k]['all']['mae'],q['all']['mae']]for k,q in b['landmarks'].items()},
          envelope,flush=True)
    return dict(before=a,after=b,envelope=envelope,bound=bound,gauge=guide,bridges=pack)


def chart(stage,c,code,plan,before,after,survey,display,authors):
    from forebody_cap_charts import graph,image_field
    from forebody_joint_plate import SWATCH,INK,LIGHT,GREY,style,sha,publish,write_json
    from PIL import Image,ImageDraw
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
    sf=code=='SF-26'
    kind='斜前实拍   /   三处外缘'if sf else '正前实拍   /   进气口到下缘'
    units='768 宽画面 · 像素'if sf else '3200 宽画面 · 像素'
    draw.text((46,1702),kind,font=style(32,'bold'),fill=LIGHT,anchor='lm')
    draw.text((1108,1704),units,font=style(26),fill=GREY,anchor='rm')
    a=survey['before']['landmarks'];b=survey['after']['landmarks']
    for j,k in enumerate(a):
        y=1784+76*j
        label={'primary':'主机位','wheels':'按轮心对齐','contours':'按轮廓对齐'}.get(k,Path(k).stem)
        n=a[k]['all']['n']
        draw.text((48,y),label,font=style(32),fill=LIGHT,anchor='lm')
        draw.text((574,y),f'{n} 点',font=style(25),fill=GREY,anchor='rm')
        draw.text((830,y),'%.3f'%a[k]['all']['mae'],font=style(42,'mono'),fill=GREY,anchor='rm')
        draw.text((899,y),'→',font=style(33),fill=GREY,anchor='mm')
        draw.text((1108,y),'%.3f'%b[k]['all']['mae'],font=style(42,'mono'),fill=accent,anchor='rm')
    draw.line((42,2028,2282,2028),fill='#4a4f55',width=1)
    draw.text((42,2068),('同一照片三组配准。误差按边缘法线测量。肩部重新过渡，保留冠顶、底线和最大宽度。' if sf else '两张实拍独立配准。左表是开口中心到下缘的投影误差，右图才是实体厚度变化。'),font=style(24),fill=GREY,anchor='lm')
    draw.text((2282,2067),'B-SPLINE    /    '+survey['after']['net'][:12].upper(),font=style(25,'mono'),fill=GREY,anchor='rm')
    h=publish(dest,sheet,prior.get('sha256'))
    raw=dict(code=code,file=dest.name,sha256=h,authors=authors,plan=plan,
             before=survey['before'],after=survey['after'],display=display['sha256'],script=sha(Path(__file__)))
    write_json(note,json.loads(json.dumps(raw,allow_nan=False,default=convert)))
    print('Review',code,dest.name,h,flush=True)


def process(root,work,mode,code):
    from forebody_front_package import (series,specific,fingerprint,convert,build_module,links,use)
    from forebody_correction import setting
    plan=get(Path(__file__).with_name('forebody_cap_profiles.json'))[code]
    c,base=mounted(code)
    new=revise(code,base,plan)
    stem=code+'-Cap'
    book=root/'Checks'/(stem+'.json')
    geo=root/(stem+'.step')
    skin=root/(stem+'.gltf')
    dest=work/'audit'/(code+'-Stations.webp')
    inp=work/'checks'/(code+'-Stations.json')
    sources=source(root,code)
    sig=signatures()
    assert not any(p.is_symlink()for p in (book,geo,skin,dest,inp))
    if book.exists():
        record=get(book)
        assert record['authors']==sig and record['source']==sources and record['plan']==plan
        assert record['display']['sha256']==digest(skin) and record['step']['sha256']==digest(geo)
        assert record['step']['items'][0]['net']==fingerprint(new[0].data[0])
        assert record['chart']==digest(dest)
        print('Confirmed',code,flush=True)
        return
    with setting('fitted'),use('equipped'):stock=specific(c)
    data,display=series(c,code,root,stock,new)
    display['file']=skin.name
    test=survey(c,code,base,new)
    if mode=='proof':return chart(work,c,code,plan,base[0],new[0],test,display,sig)
    assert mode=='install'
    approval=get(inp)
    report=json.loads(json.dumps(test,default=convert,allow_nan=False))
    assert approval['before']==report['before'] and approval['after']==report['after']
    assert approval['plan']==plan and approval['authors']==sig and approval['code']==code
    assert approval['sha256']==digest(dest) and approval['display']==display['sha256']
    targets=[geo,skin,book]
    temps=[p.with_name('.'+p.name+'.pending')for p in targets]
    assert all(not p.exists()and not p.is_symlink()for p in targets+temps)
    try:
        joints=links(root,c,code,base,new,[0])
        spec=build_module(root,temps[0],c,code,base,new,[0])
        spec['file']=geo.name
        item,=spec['items']
        assert item['net']==report['after']['net'] and item['baseline']==plan['parent']
        lip=report['after']['lip']
        for check in item['sections']:
            if check['setback']in lip['station']:
                index=lip['station'].index(check['setback'])
                assert abs(check['new']-lip['depth'][index])<.008
        release=dict(code=code,plan=plan,source=sources,authors=sig,checks=joints,
                     display=display,step=spec,shift=-c.front*.001,chart=approval['sha256'],study=report)
        with temps[1].open('xb')as fp:fp.write(data)
        with temps[2].open('x',encoding='utf8')as fp:
            json.dump(release,fp,default=convert,allow_nan=False,indent=1,ensure_ascii=False)
        assert digest(temps[1])==display['sha256']and digest(temps[0])==spec['sha256']
        assert get(temps[2])['authors']==signatures() and sources==source(root,code)
        for stage,path in zip(temps,targets,strict=True):stage.rename(path)
        print('Released',code,item['id'],joints['travel']['poses'],item['net'],flush=True)
    finally:
        for file in temps:
            if file.parent in (root,root/'Checks') and file.is_file()and not file.is_symlink():file.unlink()


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('latest',type=Path)
    parser.add_argument('mode',choices=('proof','install'))
    parser.add_argument('codes',nargs='+',choices=('VCARB-03','SF-26'))
    opt=parser.parse_args()
    assert __debug__ and opt.root.name=='Forebody'
    assert opt.latest==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    setup(opt.root)
    for code in opt.codes:process(opt.root,opt.latest,opt.mode,code)
