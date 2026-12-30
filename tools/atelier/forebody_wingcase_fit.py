"""A removable FW48 race housing. Leave the existing test car untouched."""
from pathlib import Path
import json
import numpy as np

from forebody_wall_fit import read,digest,setup
from forebody_wingcase import CODE,ROOT,FOOT,OUTER,IDS,parts,FORM
from forebody_wingcase_survey import survey

TAG='Outrigger'
PRIOR='Checks/FW48-Vanes.json'
KIT=dict(study='FW48 horizontal housing',modules={0:'Mount',1:'Outer housing'})


def authors():
    return {n:digest(Path(__file__).with_name(n))for n in (
        'forebody_wingcase.py','forebody_wingcase_fit.py','forebody_wingcase_survey.py',
        'forebody_fw_vane_fit.py','forebody_fw_vane_survey.py','forebody_fw_vanes.py',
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
    for i,j in ((ROOT,FOOT),(FOOT,OUTER)):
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
            if (j,i)==(FOOT,ROOT):
                continue
            t=BRepExtrema_DistShapeShape(s,r)
            assert t.IsDone() and t.Value()>.1,(j,i,t.Value())
            gaps[str(j)+'/'+str(i)]=t.Value()
    return contacts,gaps


def produce(root,work,output,tag):
    from forebody_fw_vane_fit import verify as tabs, KIT as tabkit
    from forebody_opening import apply as arch
    from forebody_fw_vanes import apply as mounted
    from forebody_machine import CARS,specific,build
    from forebody_clevis import cut,mass
    from forebody_rear_package import export,reimport
    from forebody_checks import number,static_pairs
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    before=tabs(root,read(root/PRIOR))
    car=CARS[CODE]
    model=mounted(car,arch(car,specific(car)))
    host=reimport(root/before['file'],car,before['items'],**tabkit)
    assert stamp(model[ROOT])==before['items'][0]['net']
    optional=parts(car,model)
    photos=survey(root,work,optional,model[ROOT])
    # Broad phase against the whole original car including the common parts.
    attached=model+[optional[i]for i in IDS]
    extra=(len(model),len(model)+1)
    hits,checks=static_pairs(car,attached,extra)
    print('Optional contacts',sorted(hits),checks,flush=True)
    h={tuple(sorted(int(k.split()[0])for k in s.split(' / ')))for s in hits}
    assert (ROOT,extra[0]) in h and h<={(ROOT,extra[0]),extra},h
    raw={i:build(optional[i],0.) for i in IDS}
    stock=mass(raw[FOOT])
    raw[FOOT]=cut(raw[FOOT],host[ROOT],'Conformal face')
    removed=stock-mass(raw[FOOT])
    assert .1*stock<removed<.65*stock
    kit=dict(work=raw,parts=optional,original=min(IDS),
             modes={i:(int(i==OUTER),0)for i in IDS})
    items=export(output,car,kit,**KIT)
    solids=reimport(output,car,items,**KIT)
    contact,clearance=interference(host,solids)
    for r in items:
        i=r['local']
        row,_=finish(solids[i],False)
        assert row['fallbackCount']==0 and row['error']<.00055
        r.update(net=stamp(optional[i]),mesh=row)
    doc=dict(code=CODE,tag=tag,file=CODE+'-'+tag+'.step',sha256=digest(output),
             parent=digest(root/PRIOR),origin=before['sha256'],authors=authors(),form=FORM,
             items=items,photos=photos,removed=removed,seats=contact,clearance=clearance,
             nearby=sorted(hits),tests=checks)
    print('Released checks',len(clearance),min(clearance.values()),removed,flush=True)
    return json.loads(json.dumps(doc,default=number,allow_nan=False))


def verify(root,doc):
    assert doc['code']==CODE and doc['tag']==TAG and doc['authors']==authors()
    assert doc['file']==CODE+'-'+TAG+'.step' and doc['sha256']==digest(root/doc['file'])
    assert doc['parent']==digest(root/PRIOR) and doc['origin']==digest(root/'FW48-Vanes.step')
    assert [r['id']for r in doc['items']]==[1747,1748] and doc['form']==list(FORM)
    assert all(not r['replace']and r['group']==5 and r['volume']>0. for r in doc['items'])
    assert [row['local'] for row in doc['seats']]==[[ROOT,FOOT],[FOOT,OUTER]]
    assert min(doc['clearance'].values())>8.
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
