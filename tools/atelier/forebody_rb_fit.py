"""Refit the RB22 downwash covers, retainers and quarter-turn heads, then test the sockets."""
from pathlib import Path
import json

import numpy as np
from forebody_wall_fit import setup, read, digest
from forebody_rb_flank import CODE, PANELS, IDS, apply, stamp

KIT = dict(study='RB22 shoulder registration', modules={0:'Left sidebox',1:'Right sidebox'})


def authors():
    return {f:digest(Path(__file__).with_name(f)) for f in (
        'forebody_rb_flank.py','forebody_rb_fit.py','forebody_socket_fit.py',
        'forebody_checks.py','track_sills.py','track_hardware.py','forebody_rear_package.py')}


def produce(root, tmp):
    from forebody_checks import number, mesh_verify, static_pairs, validate_solid
    from forebody_rear_package import export, reimport
    from forebody_machine import CARS, build, specific
    from forebody_socket_fit import prepare, fit, inspect
    from geometry import sample
    from step import check
    import track_radiators_check as rc
    car=CARS[CODE]
    original=specific(car)
    new=apply(car,original)
    before,n=static_pairs(car,original,IDS)
    after,m=static_pairs(car,new,IDS)
    assert before==after,(before-after,after-before)
    print('Re-seated',len(after),n,m,flush=True)
    screens={i:mesh_verify(new[i]) for i in IDS}
    ref=read(root/'Checks/RB22-Mount.json')
    items,stock,files,possible,tools=prepare(root,CODE,ref)
    sockets=read(root/'Checks/RB22-Sockets.json')
    assert sockets['sha256']==digest(root/sockets['file']) and sockets['source']==files
    library={r['local']:r for r in sockets['items']}
    bodies={i:build(new[i],0.) for i in IDS}
    advice={}
    for i in PANELS:
        validate_solid(car,new[i])
        assert stamp(items[i])==stamp(original[i])
        stock[i]=bodies[i]
        bodies[i],advice[i]=fit(CODE,i,items,stock,tools(i))
        previous=library[i]
        info=advice[i]
        assert info['order']==previous['order']
        assert abs(info['removed']-previous['removed'])<.05,(info,previous)
        print('Socket',i,info['removed'],flush=True)
    packet=dict(work=bodies,parts=new,original=len(original),
                modes={i:(int(new[i].group==4),0) for i in IDS})
    rows=export(tmp,car,packet,**KIT)
    parts=reimport(tmp,car,rows,**KIT)
    for row in rows:
        i=row['local']
        check(parts[i])
        row.update(parent=stamp(original[i]),net=stamp(new[i]),mesh=screens[i])
        if i not in PANELS:
            continue
        row.update(advice[i])
        row.update(inspect(CODE,i,parts[i],items,stock,possible[i]))
        row.update(predecessor=library[i]['volume'])
        p=new[i]
        blades=[q for q in new if q.name==rc.BLADES and q.group==p.group]
        row.update(passage=rc.passage(car,p,sample(p)[0],blades),axialMM=rc.axial(parts[i],p))
    report=dict(code=CODE,file=CODE+'-Inlet.step',sha256=digest(tmp),authors=authors(),
                pairCounts=[n,m],contacts=sorted(after),items=rows,
                origin={**files,sockets['file']:sockets['sha256'],
                        'Checks/RB22-Sockets.json':digest(root/'Checks/RB22-Sockets.json')})
    clean=json.loads(json.dumps(report,default=number,allow_nan=False))
    validate(clean)
    print('Read back',len(rows),'solids',flush=True)
    return clean


def validate(report):
    assert report['code']==CODE and report['authors']==authors()
    assert [r['local'] for r in report['items']]==list(IDS)
    assert all(r['replace'] and r['id']==r['local']+683 and r['parent']!=r['net'] for r in report['items'])
    assert len(report['contacts'])>=140
    for r in report['items']:
        if r['local'] in PANELS:
            assert len(r['after'])==2 and max(r['after'].values())<=.001
            flow=r['passage']
            assert flow['wallProbes']==720 and flow['leastSeparationMm']>5.
            assert np.allclose(flow['lipToCoreMm'],r['axialMM'],atol=.003,rtol=0.)


def verify(root, report):
    validate(report)
    assert report['file']==CODE+'-Inlet.step' and digest(root/report['file'])==report['sha256']
    assert all(digest(root/f)==h for f,h in report['origin'].items())


def run(root, work, trial):
    dest = root/'RB22-Inlet.step'
    receipt = root/'Checks/RB22-Inlet.json'
    output = work.parent/'shared'/'exchange'/'RB22-Inlet.pending.step'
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
