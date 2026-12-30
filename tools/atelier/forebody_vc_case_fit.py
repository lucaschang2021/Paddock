"""Optional bilateral housings for the VCARB-03 seen in Bahrain.

The end skins sit on the outside window faces. The existing race geometry,
inspection apertures and adjacent screw heads remain separate.
"""
from pathlib import Path
import json

from forebody_wall_fit import read,digest,setup
from forebody_vc_cases import CODE,ROOT,IDS,SEATS,parts,FORM

TAG='Casings'
PRIOR='Checks/VCARB-03-Radius.json'
KIT=dict(study='Bahrain shields',modules={0:'Left',1:'Right'})


def authors():
    return {n:digest(Path(__file__).with_name(n))for n in (
        'forebody_vc_cases.py','forebody_vc_case_fit.py','forebody_vc_cases_survey.py',
        'forebody_variant_fit.py','forebody_vc_radius.py','forebody_vc_radius_survey.py',
        'forebody_rear_package.py','forebody_service_packet.py','forebody_joint_mesh.py',
        'step.py','geometry.py','track_projection.py')}


def interference(host,additions):
    from forebody_arch import fit
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    from step import check
    contacts=[]
    for r in (*additions.values(),):
        check(r)
        test=BOPAlgo_CheckerSI()
        test.AddArgument(r)
        test.SetLevelOfCheck(5)
        test.SetRunParallel(False)
        test.SetNonDestructive(True)
        test.Perform()
        assert not test.HasErrors() and test.DS().Interferences().Extent()==0
    for i,j in SEATS.items():
        pair={**host,**additions}
        seq=[]
        for a,b in ((i,j),(j,i)):
            v,g=fit(BRepBuilderAPI_Copy(pair[a]).Shape(),BRepBuilderAPI_Copy(pair[b]).Shape())
            assert abs(v)<.0005 and g<.0001,(i,j,v,g)
            seq.append(dict(commonMM3=v,distance=g))
        contacts.append(dict(local=[i,j],checks=seq))
    gaps={}
    for j,r in additions.items():
        for i,s in host.items():
            if SEATS[j]==i:
                continue
            t=BRepExtrema_DistShapeShape(s,r)
            assert t.IsDone() and t.Value()>.1,(j,i,t.Value())
            gaps[str(j)+'/'+str(i)]=t.Value()
    return contacts,gaps


def produce(root,work,output,tag):
    from forebody_variant_fit import verify as verify_inlet, KIT as tabkit, models
    from forebody_step_join import labels,identity
    from forebody_machine import CARS,specific,build
    from forebody_clevis import cut,mass
    from forebody_rear_package import export,reimport
    from forebody_checks import number,static_pairs
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    from assembly import shared
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    before=verify_inlet(root,read(root/PRIOR))
    car=CARS[CODE]
    stock=specific(car)
    _,model=models(car,stock)
    host=reimport(root/before['file'],car,before['items'],**tabkit)
    assert stamp(model[ROOT])==before['items'][0]['net']
    optional=parts(car,model)
    from forebody_vc_cases_survey import survey
    photos=survey(root,work,optional,model[ROOT])
    attached=model+[optional[i]for i in IDS]
    assert IDS==(len(model),len(model)+1)
    hits,checks=static_pairs(car,attached,IDS)
    print('Optional contacts',sorted(hits),checks,flush=True)
    h={tuple(sorted(int(k.split()[0])for k in s.split(' / ')))for s in hits}
    assert h=={(j,i)for i,j in SEATS.items()},h
    # Use the installed driver's two unchanged outer windows and screws.
    base=root/(CODE+'.step')
    base_index=list(identity(shared()+stock))
    src=labels(base,car)
    assert len(shared())==683 and set(src)==set(base_index)
    host.update({i:src[base_index[683+i]]for i in (*range(240,249),197,198)})
    del src
    raw={i:build(optional[i],0.) for i in IDS}
    removed={}
    for i,j in SEATS.items():
        blank=mass(raw[i])
        raw[i]=cut(raw[i],BRepBuilderAPI_Copy(host[j]).Shape(),'Access lens')
        removed[str(i)]=blank-mass(raw[i])
        print('Window',i,j,removed[str(i)],flush=True)
        assert .02<removed[str(i)]<.005*blank
    # The full assembly contains added service items after the original
    # car, so its first free ID is different from the bare-stock index.
    plan=read(root/'Checks'/f'{CODE}-Complete.json')
    assert plan['solids']==1815 and plan['source'][PRIOR]==digest(root/PRIOR)
    assert plan['source'][base.name]==digest(base)
    mapping={i:plan['solids']-683+k for k,i in enumerate(IDS)}
    kit=dict(work={mapping[i]:q for i,q in raw.items()},parts={mapping[i]:p for i,p in optional.items()},
             original=min(mapping.values()),modes={mapping[i]:(k,0) for k,i in enumerate(IDS)})
    items=export(output,car,kit,**KIT)
    batch=reimport(output,car,items,**KIT)
    solids={i:batch[mapping[i]]for i in IDS}
    contact,clearance=interference(host,solids)
    print('Reopened',len(clearance),min(clearance.values()),flush=True)
    lookup={j:i for i,j in mapping.items()}
    for pair in contact:
        pair['tool']=pair['local'][0]
        pair['local'][0]=mapping[pair['tool']]
    clearance={str(mapping[int(k.split('/')[0])])+'/'+k.split('/')[1]:v for k,v in clearance.items()}
    for r in items:
        i=lookup[r['local']]
        row,_=finish(solids[i],False)
        assert row['fallbackCount']==0 and row['error']<.00055
        r.update(tool=i,net=stamp(optional[i]),mesh=row)
    doc=dict(code=CODE,tag=tag,file=CODE+'-'+tag+'.step',sha256=digest(output),
             parent=digest(root/PRIOR),origin=before['sha256'],windowSource=digest(base),authors=authors(),form=FORM,
             items=items,photos=photos,removed=removed,seats=contact,clearance=clearance,
             nearby=sorted(hits),tests=checks)
    return json.loads(json.dumps(doc,default=number,allow_nan=False))


def verify(root,doc):
    assert doc['code']==CODE and doc['tag']==TAG and doc['authors']==authors()
    assert doc['file']==CODE+'-'+TAG+'.step' and doc['sha256']==digest(root/doc['file'])
    assert doc['parent']==digest(root/PRIOR) and doc['origin']==digest(root/'VCARB-03-Radius.step')
    assert doc['windowSource']==digest(root/'VCARB-03.step')
    assert [r['id']for r in doc['items']]==[1815,1816] and doc['form']==list(FORM)
    assert all(not r['replace']and r['group']==5 and r['volume']>0. for r in doc['items'])
    assert [row['local']for row in doc['seats']]==[[1132,241],[1133,245]]
    assert len(doc['clearance'])==26 and min(doc['clearance'].values())>.20
    assert max(doc['removed'].values())-min(doc['removed'].values())<.001
    assert [r['present']for r in doc['photos']]==[True,False,True]
    for r in doc['photos'][::2]:
        assert max(r['holdMAE'],r['trainMAE'])<1.75 and r['maximum']<3.5
        assert max(abs(x)for x in r['outwardOffsets'])<2. and r['heightMAE']<1.8
    return doc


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
