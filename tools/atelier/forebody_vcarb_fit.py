"""Validate the paired VCARB webs on the original nose, collars and main plane."""
from pathlib import Path
import json
import numpy as np

from forebody_wall_fit import setup, read, digest, inputs
from forebody_vcarb_arch import CODE, LEGS, FEET, installed, identity

PLANE=921
KIT=dict(study='VCARB 03 nose struts',modules={0:'Arch supports'})


def authors():
    return {name:digest(Path(__file__).with_name(name)) for name in (
        'forebody_vcarb_arch.py','forebody_vcarb_fit.py','forebody_vcarb_survey.py',
        'forebody_bridge_fit.py','forebody_checks.py','forebody_rear_package.py',
        'forebody_mounted_outline.py','oblique.json','alternate_views.json')}


def fairness(part):
    from geometry import sample
    _,n,_=sample(part)
    turn=np.linalg.norm(n[:-1]-n[1:],axis=2)
    assert turn.max()<2.
    return dict(maxDegrees=float(np.degrees(2.*np.arcsin(turn.max()*.5))),
                fourthMoment=float((turn**4).sum()))


def produce(root,work,tmp):
    from forebody_checks import number, mesh_verify, static_pairs, validate_solid, sample_layers, travel
    from forebody_rear_package import export, reimport
    from forebody_arch import overlap, FRONT
    from forebody_front_package import fingerprint
    from forebody_vcarb_survey import survey
    from forebody_bridge_fit import stroke
    from track_bridge_check import embed
    from sculpt import part_mesh
    from step import build,check
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    import trimesh
    car,_,stock,_=inputs(root,CODE)
    new=installed(car,stock)
    photo=survey(stock,new,car,work.parent/'shared/reference')
    before,n=static_pairs(car,stock,LEGS)
    after,m=static_pairs(car,new,LEGS)
    assert before==after and len(after)==6,(before-after,after-before)
    layers=sample_layers(new)
    mount=[embed(layers,i,'Main plane') for i in (1,2)]
    gap=stroke(car,layers)
    print('Sweep',gap['minimumMM'],n,m,len(after),flush=True)
    progress=travel(car,new,25)
    packet=dict(work={i:build(new[i],0.) for i in LEGS},parts=new,original=len(stock),
                modes={i:(0,'stay') for i in LEGS})
    rows=export(tmp,car,packet,**KIT)
    pieces=reimport(tmp,car,rows,**KIT)
    cap=read(root/'Checks/VCARB-03-Cap.json')['step']
    assert cap['items'][0]['net']==fingerprint(stock[0].data[0])
    nose=reimport(root/cap['file'],car,cap['items'],study='Front details',modules={0:FRONT[0]})[0]
    main=build(stock[PLANE],0.)
    for row,shoe in zip(rows,FEET,strict=True):
        i=row['local']
        assert stock[shoe] is new[shoe]
        body=pieces[i]
        vol=validate_solid(car,new[i])
        assert abs(check(body)-vol)<max(.002,2.e-6*vol)
        si=BOPAlgo_CheckerSI()
        si.AddArgument(body)
        si.SetLevelOfCheck(5)
        si.SetNonDestructive(True)
        si.SetRunParallel(False)
        si.Perform()
        assert not si.HasErrors() and not si.DS().Interferences().Extent()
        assert np.array_equal(part_mesh(new[i])[1],part_mesh(stock[i])[1])
        compact=trimesh.Trimesh(*sample_layers([new[i]])[0][2])
        assert compact.is_volume and compact.is_watertight and compact.euler_number==2
        quality=[fairness(part[i]) for part in (stock,new)]
        row.update(parent=identity(stock[i]),net=identity(new[i]),turn=quality,
                   mesh=mesh_verify(new[i],True),packedVolume=float(compact.volume))
        collar=build(stock[shoe],0.)
        row['seats']=[overlap(body,q) for q in (nose,main,collar)]
        print('Seats',i,row['seats'],quality,flush=True)
    report=dict(code=CODE,file=CODE+'-Struts.step',sha256=digest(tmp),authors=authors(),
                pairCounts=[n,m],contacts=sorted(after),items=rows,photo=photo,
                mounts=mount,flap=gap,travel=progress,
                origin={name:digest(root/name) for name in (CODE+'.step',cap['file'],'Checks/VCARB-03-Cap.json')})
    clean=json.loads(json.dumps(report,default=number,allow_nan=False))
    validate(clean)
    return clean


def validate(report):
    assert report['code']==CODE and report['authors']==authors()
    assert [r['local'] for r in report['items']]==list(LEGS)
    for r in report['items']:
        assert r['replace'] and r['id']==r['local']+683 and r['parent']!=r['net']
        assert r['group']==1 and min(r['seats'])>1.
        a,b=r['turn']
        assert b['maxDegrees']<a['maxDegrees'] and b['fourthMoment']<a['fourthMoment']
    assert report['travel']['newContacts']==0 and report['travel']['poses']==25
    assert len(report['contacts'])==6
    assert report['flap']['samples']==101 and report['flap']['minimumMM']>10.
    assert len(report['photo'])==2
    for p in report['photo'].values():
        assert p['after']['mae']<p['before']['mae']


def verify(root,report):
    validate(report)
    assert report['file']==CODE+'-Struts.step' and digest(root/report['file'])==report['sha256']
    assert all(digest(root/f)==h for f,h in report['origin'].items())


def run(root, work, trial):
    dest = root/'VCARB-03-Struts.step'
    receipt = root/'Checks/VCARB-03-Struts.json'
    output = work.parent/'shared'/'exchange'/'VCARB-03-Struts.pending.step'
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
