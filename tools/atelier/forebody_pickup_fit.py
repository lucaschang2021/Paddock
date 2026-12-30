"""Cut and seat the R26 side fixture. Inspect the reopened saved solids."""
from itertools import combinations
from pathlib import Path
import json
import numpy as np
from forebody_wall_fit import setup,read,digest
from forebody_pickup import (ROOT,IDS,END,SHOE,ARM,CASE,LENS,PORTS,DEPTH,RADIUS,LAND,
                             CODE,blank,installed,stamp,drill)
from forebody_pickup_survey import survey

KIT=dict(study='R26 side attachment',modules={0:'Arm and base',1:'Cover and cap'})
JOINTS=((ROOT,SHOE),(SHOE,ARM),(CASE,ARM),(CASE,LENS),(ARM,LENS))


def authors():
    return {n:digest(Path(__file__).with_name(n))for n in (
        'forebody_pickup.py','forebody_pickup_fit.py','forebody_pickup_survey.py',
        'forebody_radio_survey.py','forebody_checks.py','forebody_rear_package.py',
        'track_projection.py','oblique.json','track_rollover.py')}


def mating(solids):
    from forebody_clevis import mass
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    records=[]
    for i,j in combinations(sorted(solids),2):
        a,b=solids[i],solids[j]
        test=BRepExtrema_DistShapeShape(a,b)
        assert test.IsDone()
        gap=test.Value()
        if (i,j) not in JOINTS:
            assert gap>.05,(i,j,gap)
            continue
        op=BRepAlgoAPI_Common(a,b)
        assert op.IsDone()
        common=mass(op.Shape())
        assert gap<.0005 and abs(common)<.00001,(i,j,gap,common)
        records.append(dict(parts=[i,j],gapMM=gap,commonMM3=common))
    assert len(records)==5
    return records


def control(s):
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN,TopAbs_OUT
    from step import point
    finder=BRepClass3d_SolidClassifier(s)
    checks=0
    for x,y in PORTS:
        for a in np.arange(24)*np.pi/12:
            for r,h,inside in [(RADIUS-.15,1.,False),(RADIUS+.15,1.,True),
                               (RADIUS-.15,DEPTH-.12,False),(RADIUS-.15,DEPTH+.12,True),
                               (RADIUS+.18,.24,False),(RADIUS+LAND+.11,.24,True)]:
                finder.Perform(point(x+r*np.cos(a),y+r*np.sin(a),END-h),.000001)
                assert finder.State()==(TopAbs_IN if inside else TopAbs_OUT),(x,a,r,h,inside)
                checks+=1
    return dict(estimatedDepthMM=DEPTH,modelRadiusMM=RADIUS,countersinkMM=LAND,
                centresMM=PORTS,insideOutsideTests=checks)


def produce(root,work,tmp):
    from forebody_checks import number,mesh_verify,static_pairs
    from forebody_rear_package import export,reimport
    from forebody_machine import CARS,build,specific
    from forebody_clevis import mass,cut
    from step import check
    car=CARS[CODE]
    old=specific(car)
    body=blank(car,old)
    live=installed(car,old)
    photo=survey(work,car,old,live)
    hits,tested=static_pairs(car,body,IDS)
    pairs={tuple(sorted(int(k.split()[0])for k in s.split(' / ')))for s in hits}
    assert pairs==set(JOINTS) and tested>=len(pairs),(hits,tested)
    parts={i:build(body[i],0.)for i in [ROOT,*IDS]}
    stock=mass(parts[ARM])
    parts[ARM]=drill(parts[ARM])
    expected=2.*np.pi*(DEPTH*RADIUS**2+LAND**2*RADIUS+LAND**3/3.)
    removed=stock-mass(parts[ARM])
    assert abs(removed-expected)<.002,(removed,expected)
    milling={}
    for i,j in ((SHOE,ROOT),(CASE,ARM),(LENS,ARM)):
        initial=mass(parts[i])
        parts[i]=cut(parts[i],parts[j],'matched seat')
        milling[str(i)]=initial-mass(parts[i])
        assert 0.<milling[str(i)]<.35*initial
    packet=dict(work={i:parts[i] for i in IDS},parts=body,original=len(old),
                modes={i:(int(i in (CASE,LENS)),0)for i in IDS})
    rows=export(tmp,car,packet,**KIT)
    recovered=reimport(tmp,car,rows,**KIT)
    joints=mating({ROOT:parts[ROOT],**recovered})
    sockets=control(recovered[ARM])
    for r in rows:
        i=r['local']
        check(recovered[i])
        r.update(parent=stamp(old[i]),net=stamp(live[i]),mesh=mesh_verify(live[i],closed=True))
        assert r['mesh']['faces']==r['mesh']['mobileFaces']
    report=dict(code=CODE,file='R26-Pickup.step',sha256=digest(tmp),authors=authors(),
                contacts=joints,items=rows,photo=photo,countersinks=sockets,
                blankSeatPairs=tested,trimsMM3=milling,pocketsMM3=removed,
                origin={CODE+'.step':digest(root/(CODE+'.step'))})
    clean=json.loads(json.dumps(report,default=number,allow_nan=False))
    validate(clean)
    print('R26 STEP contacts',len(joints),'bore samples',sockets['insideOutsideTests'],
          'removed volume',removed,'reopen error',max(r['reopenVolumeDelta']for r in rows))
    return clean


def validate(data):
    assert data['code']==CODE and data['authors']==authors()
    assert [r['local']for r in data['items']]==list(IDS)
    assert all(r['replace']and r['id']==r['local']+683 and r['parent']!=r['net']
               and r['group']==5 and r['volume']>0. for r in data['items'])
    assert [tuple(r['parts']) for r in data['contacts']]==list(JOINTS)
    assert all(r['gapMM']<.0005 and abs(r['commonMM3'])<.00001 for r in data['contacts'])
    assert data['countersinks']['insideOutsideTests']==288
    assert len(data['photo']['views'])==2 and max(data['photo']['views']['barca']['centresPx'])<1.7
    for r in data['photo']['views'].values():
        assert r['after']['meanPx']<3.1 and r['after']['meanPx']<.35*r['before']['meanPx']


def verify(root,data):
    validate(data)
    assert data['file']=='R26-Pickup.step' and digest(root/data['file'])==data['sha256']
    assert all(digest(root/name)==h for name,h in data['origin'].items())


def run(root, work, trial):
    dest = root/'R26-Pickup.step'
    receipt = root/'Checks/R26-Pickup.json'
    output = work.parent/'shared'/'exchange'/'R26-Pickup.pending.step'
    mark = receipt.with_suffix('.pending')
    assert all(not p.is_symlink() and p.resolve() == p for p in (dest, receipt, mark, output))
    assert not mark.exists() and not output.exists()
    if receipt.is_file():
        verify(root, read(receipt))
        return
    assert not dest.exists()
    try:
        with output.open('xb'):
            pass
        data = produce(root, work, output)
        if trial:
            return
        with mark.open('x', encoding='utf8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1, allow_nan=False)
        assert read(mark)==data and not dest.exists()
        output.rename(dest)
        try:
            verify(root, data)
            assert not receipt.exists()
            mark.rename(receipt)
        except BaseException:
            if not receipt.exists() and digest(dest)==data['sha256']:
                dest.rename(output)
            raise
    finally:
        for temp in (output, mark):
            if temp.is_file() and temp.resolve() == temp and not temp.is_symlink():
                temp.unlink()


if __name__ == '__main__':
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('--trial', action='store_true')
    opts = parser.parse_args()
    root, work = opts.root.resolve(), opts.work.resolve()
    assert root.name == 'Forebody' and work.name == 'latest' and __debug__
    setup(root)
    run(root, work, opts.trial)
