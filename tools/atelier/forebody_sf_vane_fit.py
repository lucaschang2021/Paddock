"""Re-machine SF-26 upper pockets, preserving the released intake surface."""
from pathlib import Path
import json
from forebody_wall_fit import read,digest,setup
from forebody_sf_arch import SEATS,apply as arch
from forebody_sf_fit import cut,interfaces,verify as verify_arch
from forebody_sf_vanes import CODE,LIP,TABS,IDS,apply

TAG='Vanes'
NAME=CODE+'-'+TAG
PRIOR='Checks/SF-26-Induction.json'
KIT=dict(study='Upper turning vanes',modules={0:'Intake and seats',1:'Turned endplates'})


def authors():
    return {n:digest(Path(__file__).with_name(n)) for n in (
        'forebody_sf_arch.py','forebody_sf_survey.py','forebody_sf_fit.py',
        'forebody_sf_vanes.py','forebody_sf_vane_fit.py','forebody_sf_vane_survey.py',
        'forebody_rear_package.py','forebody_service_packet.py','forebody_tcam.py',
        'track_rollover.py','step.py','geometry.py','oblique.json','track_projection.py')}


def produce(root,work,output,tag):
    from forebody_step_join import labels,identity
    from forebody_machine import CARS,specific,build
    from forebody_sf_vane_survey import assess
    from forebody_rear_package import export,reimport
    from forebody_checks import static_pairs,mesh_verify,number
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    from assembly import shared
    previous=verify_arch(root,read(root/PRIOR))
    car=CARS[CODE]
    stock=specific(car)
    old=arch(car,stock)
    now=apply(car,old)
    assert stamp(now[LIP])==previous['items'][0]['net']==stamp(old[LIP])
    assert [i for i,v in enumerate(now) if v is not old[i]]==list(TABS)
    views=assess(old,now,work)
    for view in views:
        print('Corners',view['file'],view['before']['meanPx'],view['after']['meanPx'],flush=True)
    prior,n=static_pairs(car,old,TABS)
    current,m=static_pairs(car,now,TABS)
    assert current==prior and len(current)==2
    assert {tuple(int(x.split()[0]) for x in pair.split(' / '))for pair in current}=={(LIP,i)for i in TABS}
    path=root/(CODE+'.step')
    index=list(identity(shared()+stock))
    source=labels(path,car)
    assert set(index)==set(source)
    tools={i:source[index[i+683]] for i in SEATS}
    del source
    workpieces={i:build(now[i],0.)for i in TABS}
    tools.update(workpieces)
    workpieces[LIP],history=cut(build(now[LIP],0.),tools)
    packet=dict(work=workpieces,parts=now,original=len(stock),modes={i:(int(i!=LIP),0)for i in IDS})
    rows=export(output,car,packet,**KIT)
    reopen=reimport(output,car,rows,**KIT)
    tools.update({i:reopen[i] for i in TABS})
    seats=interfaces(reopen[LIP],tools)
    for r in rows:
        i=r['local']
        body,_=finish(reopen[i],i==LIP)
        assert not body['fallbackCount']
        r.update(parent=stamp(old[i]),net=stamp(now[i]),body=body,mesh=mesh_verify(now[i],True))
    report=dict(code=CODE,tag=tag,file=NAME+'.step',sha256=digest(output),origin=digest(path),
                previous=digest(root/PRIOR),items=rows,authors=authors(),photos=views,
                seats=seats,stockMM3=history,neighbours=sorted(current),candidatePairs=n+m)
    return json.loads(json.dumps(report,default=number,allow_nan=False))


def verify(root,doc):
    assert doc['code']==CODE and doc['file']==NAME+'.step' and doc['tag']==TAG
    assert doc['authors']==authors() and doc['previous']==digest(root/PRIOR)
    assert digest(root/doc['file'])==doc['sha256'] and digest(root/(CODE+'.step'))==doc['origin']
    old=verify_arch(root,read(root/PRIOR))
    assert [r['local'] for r in doc['items']]==list(IDS)
    assert doc['stockMM3'][:5]==old['stockMM3'][:5]
    for r in doc['items']:
        i=r['local']
        assert r['replace'] and r['id']==683+i and r['group']==5
        assert (r['net']==r['parent'])==(i==LIP)
        if i==LIP:
            assert r['net']==old['items'][0]['net'] and r['volume']==doc['stockMM3'][-1]
            assert abs(old['items'][0]['volume']-r['volume'])>1.
        assert r['reopenVolumeDelta']<r['volume']*2.e-6 and r['volume']>0
        assert not r['body']['fallbackCount'] and r['body']['error']<.00085
    assert [v['pair']for v in doc['seats']]==[[LIP,i]for i in SEATS]
    for v in doc['seats']:
        assert max(abs(v['forward']),abs(v['reverse']))<.001 and v['gap']<.005
    assert len(doc['photos'])==3
    for v in doc['photos']:
        assert v['after']['meanPx']<v['before']['meanPx']*.62
    return doc


def install(root,parts,files,swaps,targets):
    from forebody_machine import CARS
    from forebody_tcam import stamp
    from forebody_rear_package import reimport
    note='Checks/'+NAME+'.json'
    doc=verify(root,read(root/note))
    assert files[PRIOR]==doc['previous'] and files[CODE+'.step']==doc['origin']
    bodies=reimport(root/doc['file'],CARS[CODE],doc['items'],**KIT)
    for r in doc['items']:
        i,j=r['id'],r['local']
        assert (i in swaps)==(j==LIP)
        if j!=LIP:
            assert stamp(parts[i])==r['parent']
        swaps[i]=bodies[j]
        targets[i]=r['volume']
    files[doc['file']]=doc['sha256']
    files[note]=digest(root/note)
    return dict(ids=[r['id']for r in doc['items']],seats=len(doc['seats']),net=doc['items'][0]['net'])


def run(root, work, tag, trial):
    target=CODE+'-'+tag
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
        data=produce(root,work,output,tag)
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
    parser.add_argument('--trial',action='store_true')
    options=parser.parse_args()
    setup(options.root)
    run(options.root.resolve(),options.work.resolve(),TAG,options.trial)
