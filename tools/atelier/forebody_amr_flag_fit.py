"""Turn the AMR26 vertical tip fins and cut the four installed joints.

Reuse the actual intake on the production STEP. The inboard surface is
fixed. Only four outboard parts are replaced using the existing IDs.
"""
from pathlib import Path
import json
from forebody_wall_fit import read,digest,setup
from forebody_amr_flags import CODE,LIP,HORNS,TABS,PAIRS,IDS,MARK,apply

TAG='Flags'
KIT=dict(study='Roll hoop blade pair',modules={0:'Horizontal supports',1:'Tip plates'})
SEATS=((LIP,HORNS[0]),(LIP,HORNS[1]),*PAIRS)


def authors():
    keys=('forebody_amr_flags.py','forebody_amr_flags_survey.py','forebody_amr_flag_fit.py',
          'forebody_rear_package.py','forebody_service_packet.py','forebody_clevis.py',
          'forebody_joint_mesh.py','forebody_tcam.py','track_projection.py','step.py','geometry.py')
    return {k:digest(Path(__file__).with_name(k))for k in keys}


def interfaces(assembly):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    from forebody_arch import fit
    from step import check
    for k in IDS:
        solid=assembly[k]
        check(solid)
        tester=BOPAlgo_CheckerSI()
        tester.AddArgument(solid)
        tester.SetLevelOfCheck(5)
        tester.SetRunParallel(False)
        tester.SetNonDestructive(True)
        tester.Perform()
        assert not tester.HasErrors() and tester.DS().Interferences().Extent()==0,k
    results=[]
    def pair(i,j):
        return fit(BRepBuilderAPI_Copy(assembly[i]).Shape(),BRepBuilderAPI_Copy(assembly[j]).Shape())
    for a,b in SEATS:
        v,g=pair(a,b)
        w,h=pair(b,a)
        print('Seat',a,b,v,w,g,h,flush=True)
        assert max(abs(v),abs(w))<.001 and max(g,h)<.005
        results.append(dict(pair=[a,b],forward=v,reverse=w,gap=max(g,h)))
    return results


def make(root,work,output,probe=False):
    from forebody_machine import CARS,specific,build
    from forebody_step_join import labels,identity,changes
    from forebody_clevis import cut
    from forebody_rear_package import volume as mass
    from forebody_tcam import stamp
    from forebody_checks import number,static_pairs,mesh_verify
    from forebody_rear_package import export,reimport
    from forebody_service_packet import finish
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from assembly import shared
    car=CARS[CODE]
    old=specific(car)
    now=apply(car,old)
    assert [i for i,v in enumerate(now)if v is not old[i]]==list(IDS)
    stock,n=static_pairs(car,old,IDS)
    moved,m=static_pairs(car,now,IDS)
    print('Joint envelope',sorted(moved),'before',sorted(stock),flush=True)
    touched={tuple(int(s.split()[0]) for s in row.split(' / '))for row in moved}
    assert touched==set(SEATS)
    path=root/(CODE+'.step')
    whole=shared()+old
    indices=list(identity(whole))
    source=labels(path,car)
    assert set(indices)==set(source)
    seat=source[indices[683+LIP]]
    del source
    files,mods,_,_=changes(root,CODE,whole)
    assert set(mods).isdisjoint(683+i for i in (LIP,*IDS))
    del mods
    group={LIP:seat}
    ledger={}
    for a,b in SEATS:
        blank=build(now[b],0.)
        start=mass(blank)
        group[b]=cut(blank,BRepBuilderAPI_Copy(group[a]).Shape(),str(b))
        end=mass(group[b])
        print('Trim',b,start,end,flush=True)
        assert .015*start<end<start-.01
        ledger[str(b)]=[start,end]
    packet=dict(work={i:group[i]for i in IDS},parts=now,original=len(old),
                modes={i:(int(i in TABS),0)for i in IDS})
    rows=export(output,car,packet,**KIT)
    reopened=reimport(output,car,rows,**KIT)
    tests=interfaces({LIP:seat,**reopened})
    clear=[]
    for i in TABS:
        tool=BRepExtrema_DistShapeShape(reopened[i],seat)
        assert tool.IsDone() and tool.Value()>.1
        clear.append(dict(local=i,gap=tool.Value()))
    for r in rows:
        i=r['local']
        body,_=finish(reopened[i],False)
        print('White',i,body['triangles'],body['error'],body['fallbackCount'],flush=True)
        assert not body['fallbackCount'] and body['error']<.00155
        r.update(parent=stamp(old[i]),net=stamp(now[i]),body=body,mesh=mesh_verify(now[i],True))
    if probe:
        return
    from forebody_amr_flags_survey import assess
    shots=assess(old,now,work)
    # Keep the first upright as a numerical reference only. The fourth
    # camera sees the underside and is particularly sensitive to the roll.
    flat=assess(old,apply(car,old,bent=False),work)
    for revised,prior in zip(shots,flat,strict=True):
        assert revised['file']==prior['file'] and revised['translation']==prior['translation']
        revised['straight']={k:prior['after'][k] for k in ('meanPx','rawMeanPx','holdoutPx','maxPx')}
        assert revised['meanPx']<revised['straight']['meanPx']
    assert shots[3]['after']['meanPx']<.50*shots[3]['straight']['meanPx']
    report=dict(code=CODE,tag=TAG,file=CODE+'-'+TAG+'.step',sha256=digest(output),origin=digest(path),
                authors=authors(),stockMM3=ledger,seats=tests,clearance=clear,printRect=MARK,items=rows,
                photos=shots,nearby=sorted(moved),candidatePairs=n+m)
    return json.loads(json.dumps(report,default=number,allow_nan=False))



def verify(root,doc):
    assert (doc['code'],doc['tag'])==(CODE,TAG)
    assert doc['file']==CODE+'-'+TAG+'.step'
    assert doc['authors']==authors() and doc['origin']==digest(root/(CODE+'.step'))
    assert doc['sha256']==digest(root/doc['file'])
    assert doc['printRect']==list(MARK)
    assert [r['local'] for r in doc['items']]==list(IDS)
    for r in doc['items']:
        i=r['local']
        start,end=doc['stockMM3'][str(i)]
        assert r['replace'] and r['id']==i+683 and r['group']==5 and r['material']==0
        assert r['net']!=r['parent'] and start>end==r['volume']>0,(i,start,end,r['volume'])
        assert not r['body']['fallbackCount'] and r['body']['error']<.00155
        assert r['reopenVolumeDelta']<end*2.e-6
    assert [tuple(q['pair'])for q in doc['seats']]==list(SEATS)
    for q in doc['seats']:
        assert max(abs(q['forward']),abs(q['reverse']))<.001 and q['gap']<.005
    assert [q['local'] for q in doc['clearance']]==list(TABS)
    assert min(q['gap'] for q in doc['clearance'])>.1
    assert len(doc['photos'])==4
    for v in doc['photos']:
        assert v['after']['meanPx']<v['straight']['meanPx']
        for key in ('meanPx','holdoutPx','fitPx','maxPx','rawMeanPx','rawHoldoutPx'):
            assert v['after'][key]<v['before'][key],(v['file'],key)
    return doc


def install(root,parts,files,swaps,targets):
    from forebody_machine import CARS
    from forebody_tcam import stamp
    from forebody_rear_package import reimport
    code=CODE
    note='Checks/'+code+'-'+TAG+'.json'
    doc=verify(root,read(root/note))
    assert files[code+'.step']==doc['origin']
    bodies=reimport(root/doc['file'],CARS[code],doc['items'],**KIT)
    for r in doc['items']:
        i,j=r['id'],r['local']
        assert i not in swaps and stamp(parts[i])==r['parent']
        swaps[i]=bodies[j]
        targets[i]=r['volume']
    files[doc['file']]=doc['sha256']
    files[note]=digest(root/note)
    return dict(ids=[r['id']for r in doc['items']],seats=len(doc['seats']),
                clearance=len(doc['clearance']),net=doc['items'][0]['net'])



def run(root, work, code, trial):
    assert code==CODE
    tag=TAG
    target=code+'-'+tag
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
        data=make(root,work,output)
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
    parser.add_argument('code',choices=(CODE,))
    parser.add_argument('--trial',action='store_true')
    options=parser.parse_args()
    setup(options.root)
    run(options.root.resolve(),options.work.resolve(),options.code,options.trial)
