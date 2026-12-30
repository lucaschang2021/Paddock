"""R26 telemetry feet. Reopen all 24 independent STEP bodies and keep the seal contacts."""
from pathlib import Path
import json
import numpy as np
from forebody_wall_fit import setup, read, digest
from forebody_radio import CODE, IDS, RIGID, STEMS, OFFSETS, STRETCH, apply, stamp
from forebody_radio_survey import survey

KIT=dict(study='R26 camera telemetry',modules={
    0:'First aerial',1:'Second aerial',2:'Rear lead'})


def authors():
    return {name:digest(Path(__file__).with_name(name)) for name in (
        'forebody_radio.py','forebody_radio_fit.py','forebody_radio_survey.py',
        'forebody_checks.py','forebody_rear_package.py','track_fittings.py',
        'track_mast_check.py','track_projection.py','oblique.json','support_views.json')}


def produce(root, work, tmp):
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
    optical=survey(work,original,new)
    for key,v in optical['views'].items():
        print('Camera',key,v['before']['meanPx'],v['after']['meanPx'],flush=True)
    bodies={i:build(new[i],0.) for i in IDS}
    packet=dict(work=bodies,parts=new,original=len(original),modes={i:((i-IDS[0])//8,0) for i in IDS})
    rows=export(tmp,car,packet,**KIT)
    parts=reimport(tmp,car,rows,**KIT)
    for row in rows:
        i=row['local']
        check(parts[i])
        q,p=original[i],new[i]
        mesh=mesh_verify(p)
        validate_solid(car,p)
        row.update(parent=stamp(q),net=stamp(p),mesh=mesh)
        station=(i-IDS[0])//8
        count=2 if p.kind=='rod' else 1
        assert q.data[count:]==p.data[count:]
        shift=OFFSETS[station]
        if i in RIGID:
            for j in range(count):
                assert np.allclose(p.data[j]-q.data[j],shift,atol=1.e-11,rtol=0.)
        else:
            assert i in STEMS
            assert np.array_equal(q.data[0][:2]+shift,p.data[0][:2])
            row['extension']=STRETCH[station]
        row['translation']=shift
    report=dict(code=CODE,file=CODE+'-Radio.step',sha256=digest(tmp),authors=authors(),
                pairCounts=[n,m],contacts=sorted(after),items=rows,photo=optical,heightsMM=STRETCH,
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
    assert [r['local'] for r in report['items'] if 'extension' in r]==list(STEMS)
    assert report['heightsMM']==list(STRETCH)
    assert len(report['contacts'])==28 and report['pairCounts']==[28,28]
    data=report['photo']
    assert len(data['views'])==3 and data['caps'][1]['tipErrorPx']<data['caps'][0]['tipErrorPx']
    assert all(v['after']['meanPx']<v['before']['meanPx'] for v in data['views'].values())
    for group in (data['contacts'],data['packedContacts']):
        assert sum(r['rimRays'] for r in group)==492 and min(r['depthMM'] for r in group)>.3


def verify(root, report):
    validate(report)
    assert report['file']==CODE+'-Radio.step' and digest(root/report['file'])==report['sha256']
    assert all(digest(root/f)==h for f,h in report['origin'].items())


def run(root, work, trial):
    dest = root/'R26-Radio.step'
    receipt = root/'Checks/R26-Radio.json'
    output = work.parent/'shared'/'exchange'/'R26-Radio.pending.step'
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
