"""Analytic mating surfaces for the mounted 2026 cockpit and bib.

Only machine the intersection of the two *closed* B-reps. Do not move
visible section poles. Follow the exterior study's naming, units and assembly
hierarchy. Re-read every mating pair in the delivered STEP, by its part name.
"""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import os,json
os.environ.setdefault('ATELIER_SERIES','track')
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
os.environ['ATELIER_SECTION_PASS']='fitted'
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut,BRepAlgoAPI_Common
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.TopAbs import TopAbs_SOLID,TopAbs_FACE
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
from step import build,check,shapes,offset,export
from assembly import GROUPS,shared,specific
from grid import GRID
from forebody_mould import use
from forebody_release import read,save,code,hashfile
from forebody_delivery import dimensions
from verify import open_assembly

def site(parts,row,n):
    # Survey numbers identify the car-specific parts followed by the
    # wheel families. The STEP has common parts first, then 7 instruments
    # after the original car-specific entries. Pin by name and sequence.
    records={}
    counts=Counter()
    for i,p in enumerate(parts):
        counts[p.name]+=1
        records[i]=dict(id=i,title=f'{p.name} {counts[p.name]:02d}',group=GROUPS[p.group],kind=p.name)
    def identify(key):
        number,name=key.split(' ',1)
        i=int(number)
        body=len(parts)-n-7
        j=i+n if i<body else i-body
        assert parts[j].name==name,(key,n,j,parts[j].name)
        return records[j]
    for line in row['contact']['added']:
        a,b=map(identify,line.split(' / '))
        if a['kind']=='Survival cell and nose':
            assert b['kind'] in ('Steering column','Cockpit liner','Dash return')
            carrier,tool=b,a
        elif b['kind']=='Bib root':
            assert a['kind'] in ('Front floor tie','Tie swage')
            carrier,tool=b,a
        else:
            assert (a['kind'],b['kind'])==('Split bib','Bib mounting pin')
            carrier,tool=a,b
        yield dict(pair=line,work=carrier,tool=tool)

def mass(s):
    props=GProp_GProps()
    BRepGProp.VolumeProperties_s(s,props,1e-10,True)
    return abs(props.Mass())

def test(a,b,after=False):
    op=BRepAlgoAPI_Common(a,b)
    assert op.IsDone()
    v=sum(mass(q)for q in shapes(op.Shape(),TopAbs_SOLID))
    d=BRepExtrema_DistShapeShape(a,b)
    assert d.IsDone()
    dist=d.Value()
    if after and (v>.001 or dist>.005):raise ValueError(('residual',v,dist))
    return [v,dist]

def trim(car,parts,inspection):
    n=len(shared())
    sites=list(site(parts,inspection,n))
    active={rec[k]['id'] for rec in sites for k in ('work','tool')}
    stock={j:build(parts[j],offset(car,parts[j].group))for j in active}
    changes={}
    for rec in sites:
        i,j=rec['work']['id'],rec['tool']['id']
        a=changes.get(i,stock[i])
        b=stock[j]
        before=check(a)
        common,sep=test(a,b)
        if common<.001:
            rec['rawGapMM']=sep
            rec['untouched']=True
            rec['stockMM3']=before
            rec['intersectionMM3']=common
            continue
        op=BRepAlgoAPI_Cut(a,b)
        assert op.IsDone(),rec
        solids=list(shapes(op.Shape(),TopAbs_SOLID))
        assert len(solids)==1,(rec['pair'],len(solids))
        u=solids[0]
        remains=check(u)
        lost=mass(a)-mass(u)
        rec.update(stockMM3=before,intersectionMM3=common,removedMM3=lost,
                   remainingMM3=remains,originalFaces=len(list(shapes(a,TopAbs_FACE))),
                   faces=len(list(shapes(u,TopAbs_FACE))))
        assert .22*before<remains and abs(lost-common)<max(.75,common*.006),(rec['pair'],lost,common,remains)
        changes[i]=u
    for rec in sites:
        i,j=rec['work']['id'],rec['tool']['id']
        shape=changes.get(i,stock[i])
        rec['analytic']=test(shape,stock[j],not rec.get('untouched'))
    return sites,changes

def run(c,root):
    k=code(c)
    print('Fitting',k,flush=True)
    parts=shared()+specific(c)
    pairs,delta=trim(c,parts,read(root/'Inspection.json')[k])
    print('Fitted',k,'inserts',len(delta),'removed mm3',[round(t.get('removedMM3',0),1)for t in pairs],flush=True)
    return pairs,delta

def readback(path,c,pairs):
    doc,tree,colours,groups,children=open_assembly(path,c)
    cache={}
    def pick(item):
        j=item['id']
        if j not in cache:
            labels=children(groups[item['group']])
            label=labels[item['title']]
            solid,=shapes(tree.GetShape_s(label),TopAbs_SOLID)
            check(solid)
            cache[j]=solid
        return cache[j]
    for rec in pairs:
        a,b=pick(rec['work']),pick(rec['tool'])
        common,gap=test(a,b,not rec.get('untouched'))
        rec['reopened']=[common,gap]
        assert common<.001 and gap<.005,rec

def publish(c,root,project,*,roll=None):
    k=code(c)
    stage=project/'shared'/(k+'.step')
    host=root/stage.name
    folder=project/'latest'/'checks'
    receipt=folder/(k+'-revised-Dimensions.json')
    register=root/'Checks'/'Fits.json'
    sizes=root/'Dimensions.json'
    old=read(sizes)
    series=read(register)if register.exists()else {}
    book=read(receipt)
    assert stage.parent.resolve()!=root.resolve()
    assert not stage.exists() and not stage.is_symlink() and not host.is_symlink()
    identity=hashfile(host)
    # Recover even if the app closed after the atomic asset swap but
    # before either public index was written.
    if roll is not None:
        from forebody_apron import REACH,enabled
        assert enabled(c) and REACH[k]==roll
        assert read(folder/(k+'-apron.json'))['apron']['parameter']==roll
    installing=roll is not None and book.get('returnMM')!=roll
    if 'mating' in book and not installing and identity==book['mating']['asset']:
        if old[k]!=book['row']:
            old[k]=book['row']
            save(sizes,old)
        if series.get(k)!=book['mating']:
            series[k]=book['mating']
            save(register,series)
        print('Current',k,identity[:10],flush=True)
        return
    assert identity==old[k]['sha256']
    if roll is not None:
        last=series[k]
        assert last['asset']==identity
        if installing:
            assert last==book['mating'] and book['row']==old[k]
        else:assert book['mating']['parent']==identity
    else:
        assert k not in series
        if 'mating' in book:assert book['mating']['parent']==identity
        else:assert book['row']==old[k]
    try:
        pairs,change=run(c,root)
        assert len(pairs)in (5,7)
        assert not any(item.get('untouched') for item in pairs)
        levels=export(c,stage.parent,inserts=change)
        assert levels==book['manifest']
        row=dimensions(c,shared()+specific(c),levels,stage)
        for key in ('solids','length','width','height','wheelbase','minimumZ'):
            assert abs(row[key]-old[k][key])<.001,(k,key,row[key],old[k][key])
        assert max(abs(v)for v in row['tyreContactZ'])<.001
        readback(stage,c,pairs)
        assert identity==hashfile(host) and row['sha256']==hashfile(stage)
        assert row['sha256']!=identity and old==read(sizes)
        record=dict(parent=identity,asset=row['sha256'],pairs=pairs,
                    cut=sorted(change),mm3=sum(q['removedMM3']for q in pairs))
        if roll is not None:
            assert last['cut']==record['cut'] and abs(last['mm3']-record['mm3'])<.001
            assert [z['pair'] for z in pairs]==[z['pair'] for z in last['pairs']]
            record['beforeTrim']=last['parent']
            book['returnMM']=roll
        old[k]=row
        series[k]=record
        save(receipt,{**book,'row':row,'mating':record})
        stage.replace(host)
        save(sizes,old)
        save(register,series)
        assert hashfile(host)==row['sha256']
        print('Reopened',k,len(pairs),'seats',round(record['mm3'],2),'mm3',flush=True)
    finally:
        if stage.is_file() and not stage.is_symlink() and stage.parent==project/'shared':
            stage.unlink()

if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('codes',nargs='*')
    p.add_argument('--install',type=Path)
    a=p.parse_args()
    assert __debug__ and set(a.codes)<={code(c)for c in GRID}
    with use('equipped'):
        for c in GRID:
            if a.codes and code(c) not in a.codes:continue
            if a.install:
                assert a.root.name=='Forebody' and a.install.name=='paddock_atelier'
                publish(c,a.root,a.install)
            else:run(c,a.root)
