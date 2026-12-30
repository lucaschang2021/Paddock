"""SF-26 removable airbox. Fit the eight actual STEP neighbours, then reopen."""
from pathlib import Path
import json

from forebody_wall_fit import read, digest, setup
from forebody_sf_arch import CODE, LIP, SEATS, apply

TAG='Induction'
NAME=CODE+'-'+TAG
KIT=dict(study='Induction arch',modules={0:'Bellmouth and returns'})


def authors():
    return {n:digest(Path(__file__).with_name(n)) for n in (
        'forebody_sf_arch.py','forebody_sf_survey.py','forebody_sf_fit.py',
        'forebody_vf_survey.py','forebody_rear_package.py','forebody_service_packet.py',
        'track_rollover.py','step.py','geometry.py','oblique.json','track_projection.py')}


def cut(blank,tools):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.TopAbs import TopAbs_SOLID
    from forebody_rear_package import volume
    from step import shapes,check
    volumes=[volume(blank)]
    for i in SEATS:
        op=BRepAlgoAPI_Cut(blank,BRepBuilderAPI_Copy(tools[i]).Shape())
        assert op.IsDone(),i
        blank,=shapes(op.Shape(),TopAbs_SOLID)
        check(blank)
        volumes.append(volume(blank))
        assert volumes[-1]<volumes[-2]-.01,(i,volumes)
    return blank,volumes


def interfaces(arch,tools):
    from forebody_arch import fit
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    test=BOPAlgo_CheckerSI()
    test.AddArgument(arch)
    test.SetLevelOfCheck(5)
    test.SetRunParallel(False)
    test.SetNonDestructive(True)
    test.Perform()
    assert not test.HasErrors() and test.DS().Interferences().Extent()==0
    def pair(a,b):
        return fit(BRepBuilderAPI_Copy(a).Shape(),BRepBuilderAPI_Copy(b).Shape())
    out=[]
    for i in SEATS:
        a,d=pair(arch,tools[i])
        b,e=pair(tools[i],arch)
        assert max(abs(a),abs(b))<.001 and max(d,e)<.005,(i,a,b,d,e)
        out.append(dict(pair=[LIP,i],forward=a,reverse=b,gap=max(d,e)))
        print('Reopen',LIP,i,'max',max(abs(a),abs(b)),max(d,e),flush=True)
    return out


def produce(root,work,output,tag):
    from forebody_step_join import labels,identity
    from forebody_machine import CARS,specific,build
    from forebody_sf_survey import assess,fit
    from forebody_rear_package import export,reimport
    from forebody_checks import static_pairs,mesh_verify,number
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    from assembly import shared

    car=CARS[CODE]
    stock=specific(car)
    now=apply(car,stock)
    assert len(shared())==683 and len(stock)==1091
    fit(stock[LIP],work)
    photos=assess(stock[LIP],now[LIP],work)
    for v in photos:
        print(v['file'],'half width',v['17']['before']['mean'],v['17']['after']['mean'],flush=True)
    old,n=static_pairs(car,stock,[LIP])
    new,m=static_pairs(car,now,[LIP])
    assert old==new and len(new)==8,(old,new)
    shape=build(now[LIP],0.)
    path=root/(CODE+'.step')
    index=list(identity(shared()+stock))
    source=labels(path,car)
    assert set(index)==set(source)
    tools={i:source[index[i+683]] for i in SEATS}
    del source
    shape,volumes=cut(shape,tools)
    print('Carved', [round(v,3) for v in volumes],flush=True)
    packet=dict(work={LIP:shape},parts=now,original=len(stock),modes={LIP:(0,0)})
    entries=export(output,car,packet,**KIT)
    active=reimport(output,car,entries,**KIT)[LIP]
    rows=interfaces(active,tools)
    info,_=finish(active,True)
    assert not info['fallbackCount'] and info['error']<.0008
    entries[0].update(parent=stamp(stock[LIP]),net=stamp(now[LIP]),castMM3=volumes[0],
                      mesh=mesh_verify(now[LIP],True),body=info)
    report=dict(code=CODE,tag=tag,file=NAME+'.step',sha256=digest(output),origin=digest(path),
                items=entries,authors=authors(),photos=photos,seats=rows,stockMM3=volumes,
                neighbours=sorted(new),candidatePairs=n+m)
    return json.loads(json.dumps(report,default=number,allow_nan=False))


def verify(root,doc):
    assert doc['code']==CODE and doc['file']==NAME+'.step' and doc['tag']==TAG
    assert doc['authors']==authors()
    assert doc['sha256']==digest(root/doc['file']) and doc['origin']==digest(root/(CODE+'.step'))
    row,=doc['items']
    assert row['replace'] and row['id']==LIP+683 and row['local']==LIP
    assert row['group']==5 and row['parent']!=row['net'] and row['part']=='Roll hoop intake'
    assert row['volume']==doc['stockMM3'][-1] and row['castMM3']==doc['stockMM3'][0]
    assert row['reopenVolumeDelta']<row['volume']*2.e-6
    assert row['body']['fallbackCount']==0 and row['body']['error']<.0008
    assert [q['pair'] for q in doc['seats']]==[[LIP,i] for i in SEATS]
    for q in doc['seats']:
        assert max(abs(q['forward']),abs(q['reverse']))<.001 and q['gap']<.005
    assert len(doc['photos'])==2 and sum(len(q['picks']) for q in doc['photos'])==33
    for q in doc['photos']:
        assert q['17']['after']['holdout']<.55 and q['17']['after']['mean']<.55
    return doc


def install(root,parts,files,swaps,targets):
    from forebody_machine import CARS
    from forebody_tcam import stamp
    from forebody_rear_package import reimport
    note='Checks/'+NAME+'.json'
    doc=verify(root,read(root/note))
    row,=doc['items']
    i=row['id']
    assert row['parent']==stamp(parts[i]) and {j+683 for j in (*SEATS,LIP)}.isdisjoint(swaps)
    assert files[CODE+'.step']==doc['origin']
    swaps[i]=reimport(root/doc['file'],CARS[CODE],doc['items'],**KIT)[LIP]
    files[note]=digest(root/note)
    files[doc['file']]=doc['sha256']
    targets[i]=row['volume']
    return dict(id=i,net=row['net'],seats=len(doc['seats']))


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
