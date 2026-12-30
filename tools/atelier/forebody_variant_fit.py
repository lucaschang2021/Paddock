"""Local re-cut of the SF-26 horizontal seats and VCARB-03 rolled inlet.

Check previously released tools, re-cut fresh stock and perform bilateral
clearance checks on the AP214 result. All dimensions in millimetres.
"""
from pathlib import Path
import json

from forebody_wall_fit import read, digest, setup

TAGS={'SF-26':'Span','VCARB-03':'Radius'}
KEYS={'SF-26':(194,251,253),'VCARB-03':(196,254,255)}
PRIOR={'SF-26':'Checks/SF-26-Vanes.json','VCARB-03':'Checks/VCARB-03-Induction.json'}
KIT=dict(study='Rollover details',modules={0:'Recessed surround',1:'Outer hardware'})


def authors(code):
    common=('forebody_variant_fit.py','forebody_rear_package.py','forebody_service_packet.py',
            'forebody_tcam.py','track_rollover.py','step.py','geometry.py','track_projection.py')
    extra={'SF-26':('forebody_sf_vane_fit.py','forebody_sf_fit.py','forebody_sf_pods.py',
                    'forebody_sf_pods_survey.py','bahrain.json'),
           'VCARB-03':('forebody_opening_fit.py','forebody_vc_radius.py',
                       'forebody_vc_radius_survey.py','support_views.json')}
    return {n:digest(Path(__file__).with_name(n))for n in common+extra[code]}


def parent(root,code):
    if code=='SF-26':
        from forebody_sf_vane_fit import verify
    else:
        from forebody_opening_fit import verify
    return verify(root,read(root/PRIOR[code]))


def models(car,stock):
    if car.code=='SF-26':
        from forebody_sf_arch import apply as arch
        from forebody_sf_vanes import apply as upper
        from forebody_sf_pods import apply
        before=upper(car,arch(car,stock))
    else:
        from forebody_opening import apply as entry
        from forebody_vc_radius import apply
        before=entry(car,stock)
    after=apply(car,before)
    changed=[i for i,p in enumerate(after)if p is not before[i]]
    expected=KEYS[car.code.replace(' ','-')][1:] if car.code=='SF-26' else KEYS[car.code.replace(' ','-')]
    assert changed==list(expected),(changed,expected)
    return before,after


def survey(code,old,now,work):
    if code=='SF-26':
        from forebody_sf_pods_survey import assess
    else:
        from forebody_vc_radius_survey import assess
    result=assess(old,now,work)
    for v in result:
        print(code,v['file'],'calibrated',v['before']['meanPx'],v['after']['meanPx'],flush=True)
    return result


def cut(root,car,previous,stock,now):
    from forebody_step_join import labels,identity,changes
    from forebody_machine import build
    from forebody_rear_package import reimport
    from assembly import shared
    parts=shared()+stock
    assert len(parts)-len(stock)==683
    code=car.code.replace(' ','-')
    keys=KEYS[code]
    lip=keys[0]
    index=list(identity(parts))
    path=root/(code+'.step')
    source=labels(path,car)
    assert set(index)==set(source)
    raw={i:build(now[i],0.) for i in keys}
    if code=='SF-26':
        from forebody_sf_arch import SEATS
        from forebody_sf_vane_fit import KIT as previous_kit
        from forebody_sf_fit import cut as machine
        upper=reimport(root/previous['file'],car,previous['items'],**previous_kit)
        assert set(upper)=={194,250,252}
        fixed={i:upper[i] if i in upper else source[index[i+683]] for i in SEATS[:-2]}
        assert SEATS[-2:]==keys[1:]
        # Use exactly the two upper solids already cut and reimported.
        bodies={i:raw[i] for i in keys[1:]}
        bodies[lip],volumes=machine(raw[lip],{**fixed,**bodies})
    else:
        from forebody_opening_fit import outside,tools,carve
        origins,swaps,_,_=changes(root,code,parts)
        assert origins[code+'-Rear.step']==previous['rear']
        assert {i for i in outside(code) if i+683 in swaps}=={lip-1}
        fixed={i:swaps[i+683] if i+683 in swaps else source[index[i+683]] for i in outside(code)}
        bodies,volumes={},{}
        for i,indices in tools(code).items():
            cutters={j:raw[j] if j in raw else fixed[j] for j in indices}
            bodies[i],volumes[i]=carve(raw[i],cutters,False)
    return bodies,fixed,volumes


def seats(code,active,fixed):
    if code=='SF-26':
        from forebody_sf_fit import interfaces
        return dict(seats=interfaces(active[194],{**fixed,**active}),clearance=[])
    from forebody_opening_fit import interfaces
    return interfaces(code,{**fixed,**active})


def produce(root,work,output,code):
    from forebody_machine import CARS,specific
    from forebody_rear_package import export,reimport
    from forebody_checks import static_pairs,mesh_verify,number
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    car=CARS[code]
    previous=parent(root,code)
    stock=specific(car)
    keys=KEYS[code]
    lip=keys[0]
    old,now=models(car,stock)
    assert all(stamp(old[item['local']])==item['net']for item in previous['items'])
    views=survey(code,old,now,work)
    moved=keys[1:] if code=='SF-26' else keys
    prior,n=static_pairs(car,old,moved)
    current,m=static_pairs(car,now,moved)
    assert current==prior,(current-prior,prior-current)
    if code=='SF-26':
        assert {tuple(int(x.split()[0])for x in p.split(' / '))for p in current}=={(lip,i)for i in moved}
    else:
        assert sorted(current)==previous['neighbours']
    bodies,fixed,volumes=cut(root,car,previous,stock,now)
    packet=dict(work=bodies,parts=now,original=len(stock),modes={i:(int(i!=lip),0) for i in keys})
    rows=export(output,car,packet,**KIT)
    active=reimport(output,car,rows,**KIT)
    joins=seats(code,active,fixed)
    for r in rows:
        i=r['local']
        body,_=finish(active[i],i==lip)
        assert not body['fallbackCount']
        r.update(parent=stamp(old[i]),net=stamp(now[i]),body=body,mesh=mesh_verify(now[i],True))
    tag=TAGS[code]
    report=dict(code=code,tag=tag,file=code+'-'+tag+'.step',sha256=digest(output),origin=previous['origin'],
                previous=digest(root/PRIOR[code]),items=rows,authors=authors(code),photos=views,**joins,
                stockMM3=volumes,neighbours=sorted(current),candidatePairs=n+m)
    return json.loads(json.dumps(report,default=number,allow_nan=False))

def verify(root,doc):
    code=doc['code']
    name=code+'-'+TAGS[code]
    assert doc['file']==name+'.step' and doc['tag']==TAGS[code]
    old=parent(root,code)
    assert doc['authors']==authors(code) and doc['previous']==digest(root/PRIOR[code])
    assert doc['sha256']==digest(root/doc['file']) and doc['origin']==old['origin']
    prior={r['local']:r for r in old['items']}
    assert [r['local'] for r in doc['items']]==list(KEYS[code])
    for r in doc['items']:
        i=r['local']
        assert r['replace'] and r['id']==i+683 and r['group']==5 and r['volume']>0
        assert (r['net']==r['parent'])==(code=='SF-26' and i==194)
        assert not r['body']['fallbackCount'] and r['body']['error']<.00155
        assert r['reopenVolumeDelta']<r['volume']*2.e-6
        if i in prior:
            assert r['parent']==prior[i]['net']
        if code=='VCARB-03':
            assert r['volume']==doc['stockMM3'][str(i)][-1]
        elif i==194:
            assert doc['stockMM3'][:5]==old['stockMM3'][:5]
            assert r['volume']==doc['stockMM3'][-1]
            assert abs(r['volume']-prior[i]['volume'])>1.
    assert [q['pair']for q in doc['seats']]==[q['pair']for q in old['seats']]
    assert len(doc['clearance'])==len(old.get('clearance',[]))
    for q in doc['seats']:
        assert max(abs(q['forward']),abs(q['reverse']))<.001 and q['gap']<.005
    assert len(doc['photos'])==(4 if code=='SF-26' else 3)
    valid=[v for v in doc['photos']if v.get('scored',True)]
    assert len(valid)==3
    for v in valid:
        assert v['after']['meanPx']<v['before']['meanPx'],v['file']
    return doc


def install(root,code,parts,files,swaps,targets):
    from forebody_machine import CARS
    from forebody_tcam import stamp
    from forebody_rear_package import reimport
    note='Checks/'+code+'-'+TAGS[code]+'.json'
    doc=verify(root,read(root/note))
    assert files[PRIOR[code]]==doc['previous'] and files[code+'.step']==doc['origin']
    bodies=reimport(root/doc['file'],CARS[code],doc['items'],**KIT)
    for r in doc['items']:
        i,j=r['id'],r['local']
        assert (i in swaps)==(code=='VCARB-03' or j==194)
        if i not in swaps:
            assert stamp(parts[i])==r['parent']
        swaps[i]=bodies[j]
        targets[i]=r['volume']
    files[doc['file']]=doc['sha256']
    files[note]=digest(root/note)
    return dict(ids=[r['id']for r in doc['items']],seats=len(doc['seats']),
                clearance=len(doc['clearance']),net=doc['items'][0]['net'])



def run(root, work, code, trial):
    tag=TAGS[code]
    target=code+'-'+tag
    dest=root/(target+'.step')
    receipt=root/'Checks'/(target+'.json')
    output=work.parent/'shared/exchange'/(target+'.pending.step')
    mark=receipt.with_suffix('.pending')
    assert all(not p.is_symlink() and p.resolve()==p for p in (dest, receipt, mark, output))
    assert not mark.exists() and not output.exists()
    if receipt.is_file():
        verify(root,read(receipt))
        print('Checked',tag,flush=True)
        return
    assert not dest.exists()
    try:
        with output.open('xb'):
            pass
        data=produce(root,work,output,code)
        if trial:
            return
        with mark.open('x',encoding='utf8') as f:
            json.dump(data,f,ensure_ascii=False,indent=1,allow_nan=False)
        assert read(mark)==data and not dest.exists()
        output.rename(dest)
        try:
            verify(root,data)
            mark.rename(receipt)
        except BaseException:
            if not receipt.exists() and digest(dest)==data['sha256']:
                dest.rename(output)
            raise
    finally:
        for tmp in (output,mark):
            if tmp.is_file() and tmp.resolve()==tmp and not tmp.is_symlink():
                tmp.unlink()


if __name__ == '__main__':
    from argparse import ArgumentParser
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('work',type=Path)
    parser.add_argument('code',choices=TAGS)
    parser.add_argument('--trial',action='store_true')
    options=parser.parse_args()
    setup(options.root)
    run(options.root.resolve(),options.work.resolve(),options.code,options.trial)
