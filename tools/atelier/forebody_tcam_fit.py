"""Round-trip the removable A526 camera package as 39 independent solids."""
from pathlib import Path
import json
import numpy as np
from forebody_tcam_tip import HOUSING,form

from forebody_wall_fit import setup, read, digest
from forebody_tcam import CODE, TOWER, PAIR, LEAD, RIGID, IDS, RISE, FORE, AFT, apply, stamp

KIT = dict(study='A526 overhead telemetry', modules={
    0:'Pedestal',1:'Optical assembly',2:'Forward aerials',3:'Trailing aerial'})


def authors():
    return {name:digest(Path(__file__).with_name(name)) for name in (
        'forebody_tcam.py','forebody_tcam_tip.py','forebody_tcam_fit.py','forebody_checks.py',
        'forebody_rear_package.py','track_fittings.py')}


def produce(root, tmp):
    from forebody_checks import number, mesh_verify, static_pairs, validate_solid
    from forebody_rear_package import export, reimport
    from forebody_machine import CARS, build, specific
    from step import check

    car=CARS[CODE]
    original=specific(car)
    new=apply(car,original)
    before,n=static_pairs(car,original,IDS)
    after,m=static_pairs(car,new,IDS)
    assert before==after and n==m,(before-after,after-before)
    print('Camera pair test',n,m,len(after),flush=True)
    def group(i):
        if i==TOWER:return 0
        if i<290 or i==314:return 1
        return 2 if i<306 else 3
    bodies={i:build(new[i],0.) for i in IDS}
    packet=dict(work=bodies,parts=new,original=len(original),modes={i:(group(i),0) for i in IDS})
    rows=export(tmp,car,packet,**KIT)
    parts=reimport(tmp,car,rows,**KIT)
    for row in rows:
        i=row['local']
        check(parts[i])
        q,p=original[i],new[i]
        mesh=mesh_verify(p)
        validate_solid(car,p)
        row.update(parent=stamp(q),net=stamp(p),mesh=mesh)
        if i in RIGID:
            count=2 if p.kind=='rod' else 1
            for j in range(count):
                assert np.allclose(p.data[j]-q.data[j],[0.,RISE,0.],atol=1.e-11,rtol=0.)
            assert q.data[count:]==p.data[count:]
        elif i==HOUSING:
            placed=q.data[0]+[0.,RISE,0.]
            assert np.array_equal(form(placed),p.data[0])
            assert np.array_equal(placed[3:-3],p.data[0][3:-3])
            row['endSections']=6
        elif i==TOWER:
            assert np.array_equal(q.data[0][:3],p.data[0][:3])
        else:
            assert i in (*PAIR,LEAD)
            assert np.array_equal(q.data[0][:2]+[0.,RISE,0.],p.data[0][:2])
    report=dict(code=CODE,file=CODE+'-Tower.step',sha256=digest(tmp),authors=authors(),
                pairCounts=[n,m],contacts=sorted(after),items=rows,heightsMM=[RISE,FORE,AFT],
                origin={CODE+'.step':digest(root/(CODE+'.step'))})
    clean=json.loads(json.dumps(report,default=number,allow_nan=False))
    validate(clean)
    print('Round-trip',len(rows),'solids, largest volume drift',
          max(r['reopenVolumeDelta'] for r in rows),flush=True)
    return clean


def validate(report):
    assert report['code']==CODE and report['authors']==authors()
    assert [r['local'] for r in report['items']]==list(IDS)
    assert all(r['replace'] and r['id']==r['local']+683 and r['parent']!=r['net']
               and r['group']==5 and r['volume']>0. for r in report['items'])
    assert [r['local'] for r in report['items'] if r.get('endSections')==6]==[HOUSING]
    assert report['heightsMM']==[RISE,FORE,AFT]
    assert len(report['contacts'])==52 and report['pairCounts']==[57,57]


def verify(root, report):
    validate(report)
    assert report['file']==CODE+'-Tower.step' and digest(root/report['file'])==report['sha256']
    assert all(digest(root/f)==h for f,h in report['origin'].items())


def run(root, work, trial):
    dest = root/'A526-Tower.step'
    receipt = root/'Checks/A526-Tower.json'
    output = work.parent/'shared'/'exchange'/'A526-Tower.pending.step'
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
        data = produce(root, output)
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
