"""Machine internal seats for the front Halo, retaining the approved exterior.

The contact boundaries describe an exhibition model. Hidden fixings are
inferred. No strength, homologation, or manufacturer tolerance is implied.
"""
from pathlib import Path
from argparse import ArgumentParser

from forebody_step_join import CARS,FRONT,digest,identity,labels,read,read_changes,save
from forebody_front_package import revision
from forebody_rear_package import export,volume
from assembly import shared,specific
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut,BRepAlgoAPI_Common
from OCP.collections import List_TopoDS_Shape
from OCP.TopAbs import TopAbs_SOLID
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
from step import check,shapes

SHELL='Survival cell and nose'
BODY='Nose camera'
LENS='Camera window'
RAIL='Halo'
LEG='Halo post'
HOOD='Halo fairing'
FIN='Halo crown vane'
# Keep the original chassis envelope. Give the mounting boss, lens and
# pylon their own seats instead of burying them in the survival cell.
PLAN={LEG:(SHELL,RAIL), BODY:(SHELL,LEG,LENS), HOOD:(RAIL,LEG), FIN:(RAIL,)}
SUPPORT=(SHELL,RAIL,LENS)
ARC=dict(study='Front Halo seats',modules={0:'Mount',1:'Post and shroud',2:'Air guides'})


def mass(shape):
    value=GProp_GProps()
    BRepGProp.VolumeProperties_s(shape,value,1.e-7,True,False)
    return abs(value.Mass())


def trim(s,tools):
    a=List_TopoDS_Shape()
    b=List_TopoDS_Shape()
    a.Append(s)
    for t in tools:b.Append(t)
    op=BRepAlgoAPI_Cut()
    op.SetNonDestructive(True)
    op.SetArguments(a)
    op.SetTools(b)
    op.Build()
    if not op.IsDone():raise ValueError('STEP seat cut failed')
    pieces=list(shapes(op.Shape(),TopAbs_SOLID))
    if len(pieces)!=1:raise ValueError(('split',list(map(mass,pieces))))
    check(pieces[0])
    return pieces[0]


def overlap(a,b):
    q=BRepAlgoAPI_Common(a,b)
    if not q.IsDone():raise ValueError('Seat common failed')
    return sum(mass(s)for s in shapes(q.Shape(),TopAbs_SOLID))


def fit(a,b):
    shared=overlap(a,b)
    distance=BRepExtrema_DistShapeShape(a,b)
    assert distance.IsDone()
    gap=distance.Value()
    if shared>.001:raise ValueError(('interference',shared,gap))
    return shared,gap


def source(folder,code):
    c=CARS[code]
    items=shared()
    parts=revision(c,specific(c))
    n=len(items)
    start=folder/(code+'.step')
    stock=labels(start,c)
    loaded={i-n:stock[key]for i,key in enumerate(identity(items+parts))
            if i>=n and parts[i-n].name in (*SUPPORT,*PLAN)}
    assets={start.name:digest(start)}
    assert assets[start.name]==read(folder/'Checks'/'Fits.json')[code]['asset']
    receipt=folder/'Checks'/(code+'-Front.json')
    if receipt.exists():
        record=read(receipt)
        assert record['baseline']==assets[start.name]
        model=record['step']
        file=folder/(code+'-Front.step')
        assert digest(file)==model['sha256']
        assets[file.name]=model['sha256']
        modules={row['sg']:FRONT[row['sg']]for row in model['items']}
        patches=read_changes(file,c,model['items'],study='Front details',modules=modules)
        loaded.update({i:s for i,s in patches.items() if i in loaded})
    assert len(loaded) in (6,8)
    return parts,loaded,assets


def package(folder,code,*,test=False):
    car=CARS[code]
    path=folder/(code+'-Arc.step')
    note=folder/'Checks'/(code+'-Arc.json')
    stamp=digest(Path(__file__))
    if path.exists() or note.exists():
        report=read(note)
        assert digest(path)==report['sha256'] and stamp==report['method']
        assert all(digest(folder/k)==v for k,v in report['source'].items())
        print('Current',code,flush=True)
        return report
    parts,solid,files=source(folder,code)
    reference={parts[i].name:i for i in solid}
    modes={}
    work={}
    contact=[]
    for i,shape in solid.items():
        name=parts[i].name
        if name not in PLAN:continue
        tools=[reference[tag]for tag in PLAN[name]]
        for j in tools:
            common=overlap(shape,solid[j])
            assert common>.001,(code,i,j,common)
            contact.append(dict(part=i,tool=j,before=common))
        work[i]=trim(shape,[solid[j]for j in tools])
        assert .10<mass(work[i])/mass(shape)<.99999,(code,i)
        modes[i]=(0 if name==BODY else 2 if name==FIN else 1,0)
    modules={key:v for key,v in ARC['modules'].items()if any(s==key for s,_ in modes.values())}
    info=dict(study=ARC['study'],modules=modules)
    tmp=path.with_suffix('.pending')
    assert not tmp.is_symlink() and not tmp.exists() and not path.is_symlink()
    try:
        rows=export(tmp,car,dict(work=work,parts=parts,modes=modes,original=len(parts)),**info)
        fitted=read_changes(tmp,car,rows,**info)
        assert set(fitted)==set(work)
        installed={**solid,**fitted}
        for r in rows:
            r['stock']=volume(solid[r['local']])
        for r in contact:
            a,b=installed[r['part']],installed[r['tool']]
            r['after'],r['gap']=fit(a,b)
            if r['gap']>.005:raise ValueError((code,r))
        out=dict(code=code,file=path.name,sha256=digest(tmp),method=stamp,source=files,items=rows,
                 contact=contact,retained=sorted(set(solid)-set(work)))
        assert all(digest(folder/k)==v for k,v in files.items())
        if not test:
            tmp.replace(path)
            save(note,out)
        print('Reopened',code,len(rows),'seats',len(contact),'pairs',
              max(v['after']for v in contact),max(v['gap']for v in contact),flush=True)
        return out
    finally:
        if tmp.is_file()and not tmp.is_symlink():tmp.unlink()


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('codes',nargs='*')
    ap.add_argument('--trial',action='store_true')
    args=ap.parse_args()
    assert __debug__ and set(args.codes)<=set(CARS)
    for code in args.codes or CARS:package(args.folder,code,test=args.trial)
