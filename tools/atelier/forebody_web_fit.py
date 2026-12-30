"""Machine two A526 pillars and independent hollow shoe returns.

Only the two previous unaltered support blanks are superseded in the
terminal assembly. Keep the released shell and the main plane on file.
"""
from pathlib import Path
import json
import sys
if __name__=='__main__':
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))

from forebody_arch import CARS, fit, mass, trim
from forebody_chin_fit import KIT as PRIOR, verify as verify_chin, signature
from forebody_rear_package import export,reimport
from forebody_wall_fit import read,digest
from forebody_web import apply, CODE, LEGS, CUFFS, IDS
from step import build,check

HERE=Path(__file__).resolve().parent
BASE='Checks/A526-Chin.json'
NAME='A526-Web'
KIT=dict(study='A526 swept mounts',modules={0:'Blade webs',1:'Carbon collars'})


def authors():
    return {name:digest(HERE/name)for name in (
        'forebody_web.py','forebody_web_fit.py','forebody_web_survey.py','forebody_bridge_sight.py',
        'forebody_chin_fit.py','forebody_checks.py','forebody_service_packet.py','support_views.json')}


def interfaces(parts):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    def match(i,j):
        return fit(BRepBuilderAPI_Copy(parts[i]).Shape(),BRepBuilderAPI_Copy(parts[j]).Shape())
    for i in IDS:
        check(parts[i])
        test=BOPAlgo_CheckerSI()
        test.AddArgument(parts[i])
        test.SetLevelOfCheck(5)
        test.SetRunParallel(False)
        test.SetNonDestructive(True)
        test.Perform()
        assert not test.HasErrors() and test.DS().Interferences().Extent()==0
    rows=[]
    for leg,shoe in zip(LEGS,CUFFS,strict=True):
        a,d=match(shoe,964)
        assert 1.4<d<2. and abs(a)<.001,(shoe,d)
        for j in (0,964,shoe):
            u,w=match(leg,j)
            v,z=match(j,leg)
            assert max(w,z)<.005 and max(abs(u),abs(v))<.001,(leg,j,u,v,w,z)
            row=dict(pair=[leg,j],forward=u,reverse=v,gap=max(w,z))
            if j==shoe:
                row['shoeToMainMM']=d
            rows.append(row)
    return rows


def produce(root,work,temp,*,probe=False):
    from forebody_step_join import labels,identity
    from assembly import shared,specific
    from forebody_chin import apply as nose
    from forebody_datum_survey import surfaces
    from forebody_checks import static_pairs,travel,mesh_verify,number
    from forebody_web_survey import assess
    from forebody_service_packet import finish
    ledger=verify_chin(root,read(root/BASE))
    c,_,datum=surfaces(root)
    prior=nose(c,datum,pose=ledger['fit'])
    now=apply(c,prior)
    stamp={row['local']:row['net'] for row in ledger['items']}
    assert all(signature(prior[i])==stamp[i] for i in (0,*LEGS))
    old,m=static_pairs(c,prior,IDS)
    new,n=static_pairs(c,now,IDS)
    assert old==new and len(old)==6,(old,new)
    checks={i:mesh_verify(now[i],True)for i in IDS}
    notes=assess(c,prior,now,work)
    sweep=travel(c,now)
    assert sweep['poses']==25 and not sweep['newContacts']
    print('Validated complete travel',sweep['poses'],flush=True)
    path=root/(CODE+'.step')
    index=list(identity(shared()+specific(c)))
    original=labels(path,c)
    main=original[index[683+964]]
    del original
    head=reimport(root/ledger['file'],c,ledger['items'],**PRIOR)[0]
    raw={i:build(now[i],0.)for i in IDS}
    bodies={}
    for leg,shoe in zip(LEGS,CUFFS,strict=True):
        bodies[leg]=trim(raw[leg],[head,main])
        bodies[shoe]=trim(raw[shoe],[raw[leg]])
        assert .65<mass(bodies[leg])/mass(raw[leg])<1.
        assert .07<mass(bodies[shoe])/mass(raw[shoe])<.20
        print('Return',leg,shoe,mass(bodies[leg]),mass(bodies[shoe]),flush=True)
    packet=dict(work=bodies,parts=now,original=len(now),modes={i:(int(i in CUFFS),0)for i in IDS})
    rows=export(temp,c,packet,**KIT)
    actual=reimport(temp,c,rows,**KIT)
    joints=interfaces({0:head,964:main,**actual})
    for row in rows:
        i=row['local']
        info,_=finish(actual[i],i in LEGS)
        assert not info['fallbackCount'] and info['error']<.00155
        row.update(parent=signature(prior[i]),net=signature(now[i]),stockMM3=mass(raw[i]),
                   mesh=checks[i],body=info)
    for a,b in (LEGS,CUFFS):
        assert abs(mass(actual[a])-mass(actual[b]))<.03
    result=dict(code=CODE,file=NAME+'.step',sha256=digest(temp),origin=digest(path),
                parent=digest(root/BASE),items=rows,authors=authors(),photos=notes,
                seats=joints,neighbours=sorted(new),tested=m+n,sweep=sweep)
    return json.loads(json.dumps(result,default=number,allow_nan=False))


def verify(root,data,staged=None):
    assert data['code']==CODE and data['file']==NAME+'.step' and data['authors']==authors()
    assert digest(staged or root/data['file'])==data['sha256']
    assert data['origin']==digest(root/(CODE+'.step')) and data['parent']==digest(root/BASE)
    assert [r['local'] for r in data['items']]==list(IDS)
    parent={r['local']:r['net'] for r in read(root/BASE)['items']}
    for r in data['items']:
        i=r['local']
        if i in LEGS:
            assert r['parent']==parent[i]
        assert r['parent']!=r['net'] and r['replace'] and r['group']==1 and r['id']==683+i
        assert 0.<r['volume']<r['stockMM3'] and r['reopenVolumeDelta']<.000002*r['volume']
        assert r['body']['fallbackCount']==0 and r['body']['error']<.00155
    assert len(data['seats'])==6 and len(data['photos'])==3
    for q in data['seats']:
        assert max(abs(q['forward']),abs(q['reverse']))<.001 and q['gap']<.005
    for q in data['photos']:
        assert q['farWing'][1]<q['farWing'][0]*.55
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
        assert (i in swaps)==(j in LEGS)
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
