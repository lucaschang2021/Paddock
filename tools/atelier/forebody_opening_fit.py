"""Mill four families of roll hoops against installed cowling and equipment.

Use the same installed rear layer as the complete assembly. A preserved
seat must close in both directions after neutral-format export. Do not
use a free gap as proof of attachment.
"""
import json
from pathlib import Path
from forebody_wall_fit import read, digest, setup
from forebody_opening import MODELS, ids, apply

TAG='Induction'
KIT=dict(study='Intake equipment',modules={0:'Removable shell',1:'Internal blades'})
# Mating tools on the installed shell. At the Williams cross tie only
# the central span between dividers remains after the two end cuts.
OUTSIDE={'MAC-26':(185,187,230,231),'MCL40':(185,187,230,231),
         'FW48':(181,183,231,232,241,242,243,244),
         'VCARB-03':(195,197,240,244,248)}
# (hardware, existing support). These sit on the camera tower and the
# inspection bezels, not on the shell machined around those supports.
FREE={'VCARB-03':((201,198),(211,198),(241,240),(242,240),(245,244),(246,244))}


def authors():
    return {n:digest(Path(__file__).with_name(n)) for n in (
        'forebody_opening.py','forebody_opening_survey.py','forebody_opening_fit.py',
        'forebody_vf_survey.py','forebody_rear_package.py','forebody_service_packet.py',
        'track_rollover.py','step.py','geometry.py','support_views.json',
        'alternate_views.py','track_projection.py')}


def tools(code):
    lip,first,*rest=ids(code)
    blades={first:[lip],rest[-1]:[lip]}
    if len(rest)==2:
        blades[rest[0]]=[first,rest[-1]]
    return {**blades, lip:list(OUTSIDE[code])}


def outside(code):
    return sorted(set(OUTSIDE[code]).union(i for p in FREE.get(code,()) for i in p))


def carve(body,cutters,cut_tie):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.TopAbs import TopAbs_SOLID
    from forebody_rear_package import volume
    from step import shapes,check
    volumes=[volume(body)]
    for i,tool in cutters.items():
        op=BRepAlgoAPI_Cut(body,BRepBuilderAPI_Copy(tool).Shape())
        assert op.IsDone(),i
        body,*offcut=sorted(shapes(op.Shape(),TopAbs_SOLID),key=volume,reverse=True)
        if cut_tie:
            assert len(offcut)==1 and volume(offcut[0])<.04*volumes[0]
        else:
            assert not offcut
        check(body)
        volumes.append(volume(body))
        assert volumes[-1]<volumes[-2]-.01 and volumes[-1]>.10*volumes[0],(i,volumes)
    return body,volumes


def interfaces(code,assembly):
    from forebody_arch import fit
    from forebody_cowl_fit import spacing
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    def pair(i,j):
        return fit(*[BRepBuilderAPI_Copy(assembly[p]).Shape() for p in (i,j)])
    seats=[]
    for i,neighbours in tools(code).items():
        test=BOPAlgo_CheckerSI()
        test.AddArgument(assembly[i])
        test.SetLevelOfCheck(5)
        test.SetRunParallel(False)
        test.SetNonDestructive(True)
        test.Perform()
        assert not test.HasErrors() and test.DS().Interferences().Extent()==0
        for j in neighbours:
            a,d=pair(i,j)
            b,e=pair(j,i)
            assert max(abs(a),abs(b))<.001 and max(d,e)<.005,(i,j,a,b,d,e)
            seats.append(dict(pair=[i,j],forward=a,reverse=b,gap=max(d,e)))
            print('Reopen',code,i,j,max(abs(a),abs(b)),max(d,e),flush=True)
    clear=[]
    lip=ids(code)[0]
    for i,j in FREE.get(code,()):
        a,d=pair(lip,i)
        b,e=pair(i,lip)
        g=spacing(assembly[i],assembly[j])
        assert min(d,e)>3 and max(abs(a),abs(b))<.001 and g<.005,(i,j,d,e,g)
        clear.append(dict(id=i,host=j,hostDistance=g,gap=min(d,e)))
    return dict(seats=seats,clearance=clear)


def produce(root,work,output,code):
    from forebody_step_join import labels,identity,changes
    from forebody_machine import CARS,specific,build
    from forebody_opening_survey import assess
    from forebody_rear_package import export,reimport
    from forebody_checks import static_pairs,mesh_verify,number
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    from assembly import shared
    car=CARS[code]
    stock=specific(car)
    now=apply(car,stock)
    assert len(shared())==683
    keys=ids(code)
    lip=keys[0]
    photos=assess(car,stock[lip],now[lip],work)
    for v in photos:
        print(code,v['file'],'half width',v['17']['before']['mean'],v['17']['after']['mean'],flush=True)
    old,n=static_pairs(car,stock,keys)
    new,m=static_pairs(car,now,keys)
    assert new==old,(new-old,old-new)
    neighbours={tuple(int(s.split()[0]) for s in p.split(' / ')) for p in new}
    expected={tuple(sorted([i,j])) for i,items in tools(code).items()for j in items}
    assert neighbours==expected.union((lip,j) for j,_ in FREE.get(code,()))
    parts=shared()+stock
    index=list(identity(parts))
    path=root/(code+'.step')
    source=labels(path,car)
    assert set(index)==set(source)
    origins,swaps,_,_=changes(root,code,parts)
    assert {i for i in outside(code) if i+683 in swaps}=={lip-1}
    fixed={i:swaps[i+683] if i+683 in swaps else source[index[i+683]] for i in outside(code)}
    del source,swaps
    raw={i:build(now[i],0.) for i in keys}
    bodies,volumes={},{}
    for i,neighbours in tools(code).items():
        cutters={j:raw[j] if j in raw else fixed[j] for j in neighbours}
        bodies[i],volumes[i]=carve(raw[i],cutters,code=='FW48' and i==239)
        print('Carved',code,i,[round(v,2) for v in volumes[i]],flush=True)
    packet=dict(work=bodies,parts=now,original=len(stock),modes={i:(int(i!=lip),0) for i in keys})
    entries=export(output,car,packet,**KIT)
    active=reimport(output,car,entries,**KIT)
    result=interfaces(code,{**fixed,**active})
    for row in entries:
        i=row['local']
        info,_=finish(active[i],i==lip)
        assert not info['fallbackCount'] and info['error']<.00155
        row.update(parent=stamp(stock[i]),net=stamp(now[i]),castMM3=volumes[i][0],
                   mesh=mesh_verify(now[i],True),body=info)
    report=dict(code=code,tag=TAG,file=code+'-'+TAG+'.step',sha256=digest(output),origin=digest(path),
                rear=origins[code+'-Rear.step'],items=entries,authors=authors(),**result,
                photos=[photos[0],photos[-1]],verification=photos[1:-1],
                stockMM3=volumes,neighbours=sorted(new),candidatePairs=n+m)
    return json.loads(json.dumps(report,default=number,allow_nan=False))


def verify(root,doc):
    code=doc['code']
    assert code in MODELS and doc['file']==code+'-'+TAG+'.step' and doc['tag']==TAG
    assert doc['authors']==authors()
    assert doc['sha256']==digest(root/doc['file']) and doc['origin']==digest(root/(code+'.step'))
    assert doc['rear']==digest(root/(code+'-Rear.step'))
    assert [r['local'] for r in doc['items']]==ids(code)
    for row in doc['items']:
        i=row['local']
        history=doc['stockMM3'][str(i)]
        assert row['replace'] and row['id']==i+683
        assert row['group']==5 and row['parent']!=row['net']
        assert row['volume']==history[-1] and row['castMM3']==history[0]
        assert row['reopenVolumeDelta']<row['volume']*2.e-6
        assert row['body']['fallbackCount']==0 and row['body']['error']<.00155
    assert [q['pair'] for q in doc['seats']]==[[i,j]for i,v in tools(code).items() for j in v]
    for q in doc['seats']:
        assert max(abs(q['forward']),abs(q['reverse']))<.001 and q['gap']<.005
    assert len(doc['clearance'])==len(FREE.get(code,()))
    assert len(doc['photos'])==2
    for q in doc['photos']+doc['verification']:
        for key in ('holdout','mean'):
            assert q['17']['after'][key]<.5*q['17']['before'][key]
    return doc


def install(root,code,parts,files,swaps,targets):
    from forebody_machine import CARS
    from forebody_tcam import stamp
    from forebody_rear_package import reimport
    note='Checks/'+code+'-'+TAG+'.json'
    doc=verify(root,read(root/note))
    assert doc['code']==code and files[code+'.step']==doc['origin']
    assert files[code+'-Rear.step']==doc['rear']
    assert {i for i in outside(code) if i+683 in swaps}=={ids(code)[0]-1}
    kit=reimport(root/doc['file'],CARS[code],doc['items'],**KIT)
    for row in doc['items']:
        i=row['id']
        assert row['parent']==stamp(parts[i]) and i not in swaps
        swaps[i]=kit[row['local']]
        targets[i]=row['volume']
    files[note]=digest(root/note)
    files[doc['file']]=doc['sha256']
    return dict(ids=[q['id'] for q in doc['items']],seats=len(doc['seats']))


def run(root, work, code, trial):
    target=code+'-'+TAG
    dest=root/(target+'.step')
    receipt=root/'Checks'/(target+'.json')
    output=work.parent/'shared/exchange'/(target+'.pending.step')
    mark=receipt.with_suffix('.pending')
    assert all(not p.is_symlink() and p.resolve()==p for p in (dest, receipt, mark, output))
    assert not mark.exists() and not output.exists()
    if receipt.is_file():
        verify(root,read(receipt))
        print('Checked',target,flush=True)
        return
    assert not dest.exists()
    try:
        with output.open('xb'):
            pass
        data=produce(root,work,output,code)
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
    parser.add_argument('codes',nargs='+',choices=list(MODELS))
    options=parser.parse_args()
    setup(options.root)
    for code in options.codes:
        run(options.root.resolve(),options.work.resolve(),code,options.trial)
