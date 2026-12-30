"""Three W17 probes, their die-cut collars and the unchanged TV beam."""
from pathlib import Path
import json
import numpy as np
from forebody_wall_fit import setup, read, digest
from forebody_w17_aerial import CODE, LABEL, OLD, IDS, FIRST, SHELL, cluster, apply
from forebody_w17_survey import survey
from forebody_tcam import stamp

KIT=dict(study='W17 telemetry stations', modules={
    0:'Port aerial',1:'Aft lead',2:'Starboard aerial'})


def authors():
    return {k:digest(Path(__file__).with_name(k)) for k in (
        'forebody_w17_aerial.py','forebody_w17_fit.py','forebody_w17_survey.py',
        'forebody_tcam.py','forebody_checks.py','forebody_rear_package.py',
        'track_fittings.py','alternate_views.json','support_views.json')}


def produce(root,work,tmp):
    from forebody_checks import number, mesh_verify, static_pairs, validate_solid
    from forebody_rear_package import export, reimport
    from forebody_machine import CARS, build, specific
    from step import check,shapes
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from forebody_rear_package import volume

    car=CARS[CODE]
    original=specific(car)
    stock=apply(car,original,False)
    photo=survey(car,work,original)
    before,n=static_pairs(car,original,OLD)
    after,m=static_pairs(car,stock,(*OLD,len(original),len(original)+1))
    assert len(after)==6 and m==6
    prior={j:original[j] for j in OLD}
    fitted=dict(zip(IDS,cluster(),strict=True))
    mobile=dict(zip(IDS,cluster(True),strict=True))
    solids={j:build(p,0.) for j,p in fitted.items()}
    views={i:(j//2,0) for j,i in enumerate(IDS)}
    rows=export(tmp,car,dict(work=solids,parts=fitted,original=FIRST,modes=views),**KIT)
    checked=reimport(tmp,car,rows,**KIT)
    for row in rows:
        i=row['local']
        check(checked[i])
        p,q=fitted[i],mobile[i]
        assert stamp(p)==stamp(q)
        if i in prior:
            row['parent']=stamp(prior[i])
        row.update(net=stamp(p),mesh=mesh_verify(p),mobile=mesh_verify(q))
        validate_solid(car,p)
    deck=build(original[SHELL],0.)
    contact=[]
    for j in IDS[::2]:
        # The foot is seated in the beam. The aerial ends inside the
        # socket rather than continuing through the optical roof.
        for a,b in ((SHELL,j+1),(j+1,j),(SHELL,j)):
            op=BRepAlgoAPI_Common(deck if a==SHELL else checked[a],checked[b])
            assert op.IsDone()
            value=sum(volume(piece) for piece in shapes(op.Shape(),TopAbs_SOLID))
            assert value>1. if b==j+1 or a==j+1 else value==0., (a,b,value)
            contact.append(dict(a=a,b=b,intersectionMM3=value))
    report=dict(code=CODE,file=LABEL+'.step',sha256=digest(tmp),authors=authors(),
                pairCounts=[n,m],before=sorted(before),after=sorted(after),
                items=rows,contacts=contact,photo=photo,
                origin={CODE+'.step':digest(root/(CODE+'.step'))})
    record=json.loads(json.dumps(report,allow_nan=False,default=number))
    validate(record)
    for k,t in photo['views'].items():print(k,t,flush=True)
    print('W17 aerials',len(rows),'parts;',len(contact),'STEP interfaces',flush=True)
    return record


def validate(d):
    assert d['code']==CODE and d['authors']==authors()
    assert [r['local'] for r in d['items']]==list(IDS)
    assert len(d['contacts'])==9 and sum(t['intersectionMM3']>0 for t in d['contacts'])==6
    assert len(d['after'])==6 and len(d['photo']['windows'])==3
    for r in d['items']:
        assert r['replace']==(r['local'] in OLD) and r['id']==r['local']+683
        assert r['group']==5 and r['material']==6 and r['volume']>0
        assert r.get('parent')!=r['net'] and r['mobile']['mobileArea']>0


def verify(root,report):
    validate(report)
    assert report['file']==LABEL+'.step' and digest(root/report['file'])==report['sha256']
    assert all(digest(root/f)==h for f,h in report['origin'].items())


def run(root, work, trial):
    dest = root/'W17-Aerials.step'
    receipt = root/'Checks/W17-Aerials.json'
    output = work.parent/'shared'/'exchange'/'W17-Aerials.pending.step'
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
