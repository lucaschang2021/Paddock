"""Replace only the A526 front main plane, preserving all four released supports."""
from pathlib import Path
import json
import sys
if __name__=='__main__':
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))

from forebody_arch import CARS, mass
from forebody_web_fit import KIT as PRIOR, PRIOR as CHIN, BASE as CAP, interfaces, signature, verify as verify_web
from forebody_rear_package import export,reimport
from forebody_wall_fit import read,digest
from forebody_web import apply as web
from forebody_spoon import apply, CODE, PLANE, IDS
from step import build,check

HERE=Path(__file__).resolve().parent
BASE='Checks/A526-Web.json'
NAME='A526-Spoon'
KIT=dict(study='A526 centre crown',modules={0:'Main plane'})


def authors():
    return {name:digest(HERE/name)for name in (
        'forebody_spoon_solving.py','forebody_spoon.py','forebody_spoon_fit.py','forebody_spoon_survey.py','forebody_lift_trial.py',
        'forebody_web_fit.py','forebody_web_survey.py','forebody_bridge_sight.py',
        'forebody_chin_fit.py','forebody_checks.py','forebody_service_packet.py','support_views.json')}


def seats(main,head,legs):
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    check(main)
    tester=BOPAlgo_CheckerSI()
    tester.AddArgument(main)
    tester.SetLevelOfCheck(5)
    tester.SetRunParallel(False)
    tester.SetNonDestructive(True)
    tester.Perform()
    assert not tester.HasErrors() and tester.DS().Interferences().Extent()==0
    return interfaces({0:head,PLANE:main,**legs})


def produce(root,work,temp,*,probe=False):
    from forebody_chin import apply as nose
    from forebody_datum_survey import surfaces
    from forebody_checks import static_pairs,travel,mesh_verify,number
    from forebody_spoon_survey import assess
    from forebody_service_packet import finish
    from forebody_lift_trial import screen
    ledger=verify_web(root,read(root/BASE))
    top=read(root/CAP)
    c,_,datum=surfaces(root)
    cap=nose(c,datum,pose=top['fit'])
    prior=web(c,cap)
    from forebody_spoon_solving import solve
    fairing=solve(prior[PLANE])
    now=apply(c,prior)
    assert all(signature(prior[r['local']])==r['net'] for r in ledger['items'])
    old,m=static_pairs(c,prior,IDS)
    new,n=static_pairs(c,now,IDS)
    assert old==new and len(old)==12,(old,new)
    checks=mesh_verify(now[PLANE],True)
    notes=assess(c,cap,prior,now,work)
    trials=screen(root,work)
    sweep=travel(c,now)
    assert sweep['poses']==25 and not sweep['newContacts']
    print('Validated complete travel',sweep['poses'],flush=True)
    path=root/(CODE+'.step')
    head=reimport(root/top['file'],c,top['items'],**CHIN)[0]
    legs=reimport(root/ledger['file'],c,ledger['items'],**PRIOR)
    main=build(now[PLANE],0.)
    initial=seats(main,head,legs)
    print('Intact before export',len(initial),flush=True)
    packet=dict(work={PLANE:main},parts=now,original=len(now),modes={PLANE:(0,0)})
    rows=export(temp,c,packet,**KIT)
    actual=reimport(temp,c,rows,**KIT)[PLANE]
    joints=seats(actual,head,legs)
    info,_=finish(actual,True)
    print('Reopened',len(joints),info['error'],info['fallbackCount'],flush=True)
    rows[0].update(parent=signature(prior[PLANE]),net=signature(now[PLANE]),stockMM3=mass(main),
                   mesh=checks,body=info)
    result=dict(code=CODE,file=NAME+'.step',sha256=digest(temp),origin=digest(path),
                parent=digest(root/BASE),items=rows,authors=authors(),photos=notes,lift=trials,bending=fairing,
                seats=joints,blank=initial,neighbours=sorted(new),tested=m+n,sweep=sweep)
    return json.loads(json.dumps(result,default=number,allow_nan=False))


def verify(root,data,staged=None):
    assert data['code']==CODE and data['file']==NAME+'.step' and data['authors']==authors()
    assert digest(staged or root/data['file'])==data['sha256']
    assert data['origin']==digest(root/(CODE+'.step')) and data['parent']==digest(root/BASE)
    assert [r['local'] for r in data['items']]==list(IDS)
    for r in data['items']:
        assert r['parent']!=r['net'] and r['replace'] and r['group']==1 and r['id']==683+PLANE
        assert abs(r['volume']/r['stockMM3']-1.)<2.e-6 and r['reopenVolumeDelta']<.000002*r['volume']
        assert r['body']['fallbackCount']==0 and r['body']['error']<.00155
    assert len(data['blank'])==len(data['seats'])==6 and len(data['photos']['web'])==3
    for q in data['seats']+data['blank']:
        assert max(abs(q['forward']),abs(q['reverse']))<.001 and q['gap']<.005
    for q in data['photos']['web']:
        assert q['farWing'][1]<q['farWing'][0]*.55
    side,low=data['photos']['wing']
    assert len(side['cameras'])==1 and len(low['cameras'])==9
    for site in (side,low):
        for v in site['cameras']:
            a,b=v['before'],v['after']
            assert abs(b['gapError'])<abs(a['gapError'])
            assert b['thickness']['mae']<min(1.,a['thickness']['mae']*.3)
    assert data['sweep']['poses']==25 and data['sweep']['newContacts']==0
    return data


def install(root,parts,files,swaps,targets,nose):
    ledger='Checks/'+NAME+'.json'
    data=verify(root,read(root/ledger))
    assert files[BASE]==data['parent'] and files[CODE+'.step']==data['origin']
    assert 964+683 not in swaps and 683 in swaps and 'chinFit' in nose
    packet=reimport(root/data['file'],CARS[CODE],data['items'],**KIT)
    for r in data['items']:
        i,j=r['id'],r['local']
        assert i not in swaps and j==PLANE
        assert signature(parts[i])==r['parent']
        swaps[i]=packet[j]
        targets[i]=r['volume']
    files[data['file']]=data['sha256']
    files[ledger]=digest(root/ledger)
    return dict(ids=[q+683 for q in IDS],seats=len(data['seats']),poses=data['sweep']['poses'])


def run(root, work, mode):
    from forebody_photograph import setup
    setup(root)
    assert __debug__ and mode in ('probe','trial','issue','verify')
    dest = root/(NAME+'.step')
    note = root/'Checks'/(NAME+'.json')
    temp = work.parent/'shared/exchange'/(NAME+'.pending.step')
    stage = note.with_suffix('.pending')
    assert all(p.resolve()==p and not p.is_symlink() for p in (dest,note,temp,stage))
    assert not temp.exists() and not stage.exists()
    if note.exists():
        verify(root, read(note))
        print('Rechecked',note.name,flush=True)
        return
    assert not dest.exists() and mode != 'verify'
    try:
        with temp.open('xb'):
            pass
        result = produce(root,work,temp,probe=mode=='probe')
        if mode=='probe':
            return
        verify(root,result,temp)
        if mode=='trial':
            return
        with stage.open('x',encoding='utf8') as f:
            json.dump(result,f,indent=1,ensure_ascii=False,allow_nan=False)
        assert read(stage)==result and not dest.exists() and not note.exists()
        temp.rename(dest)
        try:
            verify(root,result)
            stage.rename(note)
        except BaseException:
            if not note.exists() and digest(dest)==result['sha256']:
                dest.rename(temp)
            raise
        print('Issued',dest,result['sha256'],flush=True)
    finally:
        for p in (temp,stage):
            if p.is_file() and not p.is_symlink() and p.resolve()==p:
                p.unlink()


if __name__ == '__main__':
    folder, target, task = sys.argv[1:]
    run(Path(folder).resolve(),Path(target).resolve(),task)
