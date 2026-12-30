"""Local photographic review of three front assemblies. No source image is uploaded."""
from pathlib import Path
import sys,hashlib,json,os,base64
from io import BytesIO
from urllib.parse import quote
from PIL import Image
from forebody_planform_camera import FRONT,REGIONS,WORDS
HERE=Path(__file__).resolve().parent


def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def compact(o):return json.dumps(o,separators=(',',':'),ensure_ascii=False,allow_nan=False)


def publish(path,raw,signature):
    assert path.parent.is_dir() and path.resolve()==path and not path.is_symlink()
    if path.exists():
        saved=path.read_bytes()
        if saved==raw:return
        assert saved.startswith(signature)
    tmp=path.with_suffix('.pending')
    assert not tmp.exists() and not tmp.is_symlink()
    try:
        with tmp.open('xb')as f:f.write(raw)
        assert tmp.read_bytes()==raw
        tmp.replace(path)
    finally:
        if tmp.exists() and tmp.resolve()==tmp:tmp.unlink()


def lofts(root,audit):
    from forebody_planform_fit import baseline,verify,fingerprint
    from forebody_fitted_sections import rings
    from dataclasses import replace
    path=audit/'NoseLofts.js'
    data={}
    for c in FRONT:
        report=verify(root,c)
        car,old,new=baseline(root,c)
        assert fingerprint(new[0].data[0])==report['net']
        src=read(root/'Checks/FittedSections.json')[c]['profile']['new']
        rows=[rings(car,s[0],src)for s in (old,new)]
        # Section the identical control net with width and height exchanged.
        # This samples the plan view from the spline, including the underside.
        def plan(part):
            v,*density=part.data
            return rings(car,replace(part,data=(v[:,:,[0,2,1]],*density)),src)
        decks=[plan(a[0])for a in (old,new)]
        assert all(r['lip']==rows[0]['lip']for r in [*rows,*decks])
        cuts=[]
        for d in report['cuts']:
            i=d['marker']
            entry=dict(mm=d['mm'],x=d['station'],error=round(d['reopened'],6))
            for j,key in enumerate(('old','new')):
                record=rows[j]['sections'][i]
                across=decks[j]['sections'][i]
                assert (record['x'],record['w'],record['h'])==(across['x'],across['h'],across['w'])
                assert d['station']==record['x'] and d[key]['width']==record['w'] and d[key]['depth']==record['h']
                assert d[key]['top']==record['high'] and d[key]['floor']==record['low']
                entry[key]=dict(d[key],path=record['edge'].tolist())
            cuts.append(entry)
        assert len(cuts)==59
        data[c]=dict(cuts=cuts,plan=[r['profile'].tolist()for r in decks],
                     side=[r['profile'].tolist()for r in rows],lip=rows[0]['lip'],
                     ledger=sha(root/'Checks'/(c+'-Planform.json')))
        print('Sections',c,len(cuts),flush=True)
    prefix=b'window.PaddockNoseSections='
    publish(path,prefix+compact(data).encode()+b';\n',prefix)


def thumbnail(folder,i,study):
    rec=study['refs'][str(i)]
    path=folder/rec['name']
    assert path.parent==folder and sha(path)==rec['sha256']
    raw=Image.open(path).convert('RGB')
    if i==2:raw=raw.transpose(Image.Transpose.ROTATE_90)
    region=REGIONS[i]if i!=3 else (18,537,1030,965)
    out=BytesIO()
    raw.crop(region).save(out,'WEBP',method=5,quality=95)
    return dict(image='data:image/webp;base64,'+base64.b64encode(out.getvalue()).decode(),rect=region,i=i)


def readouts(data,side=False):
    """Retain signed per-line residuals so a local miss cannot hide in the mean."""
    from bisect import bisect_left
    def at(line,x):
        j=bisect_left(line,x,key=lambda p:p[0])
        assert 0<j<len(line)
        a,b=line[j-1];c,d=line[j]
        assert a<=x<=c and c>a
        return b+(x-a)*(d-b)/(c-a)
    sites=data['trace'if side else 'points']
    rows={}
    for mode in ('raw','local'):
        errors=[]
        for face in ('before','after'):
            rim=data[face]
            if side:
                dy=data['bias'] if mode=='local' else 0.
                values=[at(rim['line'],x)-y-dy for x,y in sites]
            else:
                values=[v-(r-l)/2 if v is not None else None
                        for (_,l,r,_),v in zip(sites,rim[mode],strict=True)]
            errors.append(values)
        cutoff=3 if side and mode=='local' else 0
        pairs=[list(line) for line in zip(*errors,strict=True)]
        valid=[pair for pair in pairs[:len(sites)-cutoff]if None not in pair]
        for i,face in enumerate(('before','after')):
            metric=data[face][mode if side else mode+'Error']
            assert len(valid)==metric['n']
            assert abs(sum(abs(q[i]) for q in valid)/len(valid)-metric['mean'])<(.003 if side else 1.e-7)
        rows[mode]=pairs
    return rows


def alpine_clearance(cuts,calibration):
    """A necessary condition at each section, in the fixed photo camera only.

    Raise the top as far as the project's interpolated crown allows. Keep
    the actual section depth. Even at this optimistic height each low point
    must fit above the observed nose tip. X and camera remain unchanged.
    """
    import numpy as np
    from track_nose_volume import XC,GROUND
    from forebody_planform_survey import project
    q=calibration['camera']
    target=calibration['base']
    x=np.array([r['station'] for r in cuts])
    depth=np.array([r['new']['depth'] for r in cuts])
    # Same installed datum as track_nose_check.margins, millimetres.
    cap=np.sqrt(5500.**2-(x-XC+1000.)**2)-4853.+GROUND
    def pixel(height):
        return project(q,np.stack((x,height,np.zeros_like(x)),1))[:,1]
    # Use only front sections inside the calibrated nose envelope.
    valid=np.array([0.<r['mm']<=450. for r in cuts])
    assert np.all(cap[valid]>=np.array([r['new']['top'] for r in cuts])[valid]-.001)
    optimistic=cap-depth
    assert np.all(pixel(optimistic)>pixel(optimistic+1.))
    error=pixel(optimistic)-target
    k=int(np.argmax(np.where(valid,error,-np.inf)))
    if error[k]<=0.:return None
    lo=np.zeros_like(x)-500.
    hi=np.zeros_like(x)+1300.
    for _ in range(36):
        mid=(lo+hi)*.5
        above=pixel(mid)<target
        hi=np.where(above,mid,hi)
        lo=np.where(above,lo,mid)
    assert abs(pixel(lo)[k]-target)<1.e-6
    r=cuts[k]
    assert r['new']['depth']>r['old']['depth']>cap[k]-lo[k]>0.
    return dict(index=k,mm=r['mm'],cap=float(cap[k]),bottom=float(lo[k]),
                room=float(cap[k]-lo[k]),depth=r['new']['depth'],old=r['old']['depth'],
                minimum=float(error[k]))


def compare(root,latest,folder,c,study,strict):
    kit=read(root/'Checks'/(c+'-Planform.json'))
    book=read(root/'Checks'/(c+'-PlanformStudio.json'))
    whole=read(root/'Checks'/(c+'-PlanformComplete.json'))
    assert kit['sha256']==sha(root/kit['file']) and book['sha256']==sha(root/book['file'])
    assert kit['net']==book['sources']['net']==whole['nose']['net']
    assert whole['script']==sha(HERE/'forebody_planform_join.py')
    assert whole['source'][kit['file']]==kit['sha256']
    returns=[]
    if c=='A526':
        returns=[r['shoeToMainMM']for r in whole['webSeats']if 'shoeToMainMM' in r]
        assert len(returns)==2 and all(1.4<x<2. for x in returns)
    assert len(whole['planformFits'])==len(kit['seats'])+len(returns)
    assert book['sources']['survey']==sha(root/'Checks/NoseStudies.json')
    case=study['cars'][c]
    fields={}
    for i in (*map(str,FRONT[c]),'Side','Shoulder','Clay','Zebra','Wire'):
        label=c+'-Nose-'+i
        sheet=latest/'audit'/(label+'.webp')
        info=latest/'checks'/(label+'.json')
        if not strict and not sheet.exists():continue
        item=read(info)
        assert item['source']['library']==book['sha256'] and sha(sheet)==item['sha256']
        assert item['label']==i and item['code']==c
        assert item['difference']>.00012 and len(item['frames'])==2
        pose=item['pose']
        if strict:
            assert item['quality']=='print'
            assert all(sha(HERE/file)==h for file,h in item['source']['scripts'].items())
        with Image.open(sheet) as photo:
            assert photo.format=='WEBP' and photo.size==(pose['width']*2,pose['height'])
            photo.verify()
        name=WORDS.get(i,{'Zebra':'斑马纹','Wire':'线框'}.get(i)).split(' · ')[0]
        if i=='5':name='俯角'
        entry=dict(label=name,file=sheet.name,width=pose['width'],height=pose['height'],
                   samples=pose['samples'],quality=item['quality'],hash=item['sha256'][:10])
        if i.isdigit():
            row=case['front'][i]
            entry.update(thumbnail(folder,int(i),study))
            if c=='A526':
                entry['clearance']=alpine_clearance(kit['cuts'],row)
            entry.update(metrics={k:[round(row[j][k]['mean'],2)for j in ('before','after')]
                                  for k in ('rawError','localError','tipError')},
                         offset=[round(row[j]['vertical'],1)for j in ('before','after')],
                         samplesLocal=row['after']['localError']['n'],samplesRaw=row['after']['rawError']['n'],
                         marks=row['points'],axis=row['axis'],errors=readouts(row),
                         overlays=[row[j]['line']for j in ('before','after')])
        if c=='A526' and i=='Side':
            entry.update(thumbnail(folder,3,study))
            side=case['flank']
            entry['ridge']=[round(side[j]['local']['mean'],2)for j in ('before','after')]
            entry['ridgeRaw']=[round(side[j]['raw']['mean'],2)for j in ('before','after')]
            entry['ridgePoints']=side['trace']
            entry['errors']=readouts(side,True)
            entry['ridgeShift']=round(-side['bias'],3)
            limits=side['trace'][-1][0]
            entry['overlays']=[[(x,y)for x,y in side[j]['line'] if x<=limits+1.]
                                for j in ('before','after')]
        fields[i]=entry
    history=[]
    for name in case['previousViews'][0]:
        old,new=(a[name]for a in case['previousViews'])
        if 'chord'in old and 'chord'in new:
            assert old['chord']['n']==new['chord']['n']
            history.append([name,*[round(a['chord']['mean'],2)for a in (old,new)],
                            old['chord']['n'],len(new.get('skipped',[]))])
    changes=kit['cuts']
    if strict:
        assert len(fields)==len(FRONT[c])+5
        for v in fields.values():
            if 'metrics' in v:assert all(b<a for a,b in v['metrics'].values())
    return dict(views=fields,ledger=sha(root/'Checks'/(c+'-Planform.json')),history=history,
                solids=whole['solids'],width=whole['width'],axle=whole['wheelbase'],ground=whole['contact'],
                delta=max(t['new']['depth']-t['old']['depth'] for t in changes),
                assembly=len(whole['planformFits']),shoes=returns,poses=kit['validation']['travel']['poses'],
                error=max(t['reopened']for t in changes),net=kit['net'][:12])


def coating(root,latest,data):
    """Add the optional linked finish only once all ten views match their base pairs."""
    path=root/'Checks/NoseFilm.json'
    if not path.is_file():return
    film=read(path)
    assert sha(root/'NoseFilm.blend')==film['sha256'] and len(film['views'])==10
    tasks=[(c,k)for c in FRONT for k in [*map(str,FRONT[c]),'Side','Shoulder']]
    notes=[latest/'checks'/f'{c}-Film-{k}.json' for c,k in tasks]
    if not all(p.is_file() and read(p)['mode']=='print'for p in notes):return
    for c,k in tasks:
        stamp=film['parents'][c]
        book=read(root/'Checks'/(c+'-PlanformStudio.json'))
        assert stamp['stamp']==book['sha256'] and stamp['net']==book['sources']['net']
        assert all(sha(HERE/s)==v for s,v in stamp['scripts'].items())
        assert sha(root/(c+'-NosePrint.png'))==stamp['print']
        name=f'{c}-Film-{k}'
        receipt=read(latest/'checks'/(name+'.json'))
        assert receipt['mode']=='print'
        assert receipt['source']==dict(stamp,book=film['sha256'])
        img=latest/'audit'/(name+'.webp')
        assert receipt['sha256']==sha(img) and receipt['changed']>100
        item=data[c]['views'][k]
        prior=read(latest/'checks'/(c+'-Nose-'+k+'.json'))
        assert prior['pose']==receipt['pose'] and prior['sha256']==receipt['reference']
        with Image.open(img) as f:
            assert f.size==(item['width'],item['height']) and f.format=='WEBP'
            f.verify()
        item['coat']=dict(file=img.name,sha=receipt['sha256'][:10])


def run(root,latest,photos,mode):
    assert root.name=='Forebody' and latest==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    audit=latest/'audit'
    if mode=='lofts':
        lofts(root,audit)
        return
    assert mode in ('draft','publish','verify')
    atlas=audit/'NoseLofts.js'
    study=read(root/'Checks/NoseStudies.json')
    data={c:compare(root,latest,photos,c,study,mode!='draft') for c in FRONT}
    assert all(len(row['views']) for row in data.values())
    if mode!='draft':coating(root,latest,data)
    metal=latest/'checks/NativeNoses.json'
    if metal.exists():
        from forebody_planform_phone import check
        live=read(metal)
        check(root,latest,live)
        for c,details in live['pairs'].items():
            data[c]['views']['Metal']=dict(label='iPhone 模拟器',file=details['file'],
                width=details['width'],height=details['height'],quality='native',
                run=live['run'],commit=live['commit'][:9],hash=details['sha256'][:10])
    base=quote(Path(os.path.relpath(audit,root)).as_posix()+'/')
    html=(HERE/'forebody-noses.html.in').read_text(encoding='utf8')
    assert len(html)>6000
    raw=compact(data)
    assert '<'not in raw
    result=html.replace('@@DATA@@',raw).replace('@@BASE@@',base).replace('@@FILES@@',sha(atlas)[:10]).encode()
    target=root/'Noses.html'
    if mode!='verify':
        publish(target,result,b'<!doctype html>\n<html lang="zh-Hans" data-page="PaddockNoses">')
    assert target.read_bytes()==result
    print('Local comparison',len(data),sum(len(r['views']) for r in data.values()),len(result))


if __name__=='__main__':
    assert __debug__
    directory=Path(sys.argv[1]).resolve()
    sys.path.insert(0,str(directory/'Source'))
    run(directory,Path(os.environ['ATELIER_WORK_ROOT'])/'latest',Path(sys.argv[3]).resolve(),sys.argv[2])
