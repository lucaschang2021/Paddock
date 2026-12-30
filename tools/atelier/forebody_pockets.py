"""Fit existing cockpit skins to the Halo sockets.

Use intact stock as the tool. The fitted inserts are subsets of that stock.
No outside offsets or replacement body profiles enter this operation.
"""
from pathlib import Path
from argparse import ArgumentParser
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from forebody_step_join import CARS,labels,identity,changes,read,digest,save
from forebody_arch import overlap,trim,mass,RAIL
from forebody_mount import TAGS,PAD,RING,STUD
from forebody_clevis import broad
from forebody_rear_package import export,reimport
from assembly import shared,specific
from step import check

WALLS=('Cockpit shoulder rail','Cockpit return','Cockpit surround','Headrest cheek','Cockpit liner',
       'Sidepod and radiator throat','Engine cowling','R26 cooling gallery','AMR26 raised shoulder',
       'Inlet cheek face','Inlet cheek return','Shoulder cover joint')
POCKET=dict(study='Halo mounting recesses',modules={0:'Cockpit and shoulder recesses'})


def relief(part,stock):
    """A tiny free fit around the rail. The foot, collar and pin keep their seats."""
    from step import build
    from dataclasses import replace
    import numpy as np
    assert part.kind=='skin' and not part.seams
    basis=build(part,0.)
    assert abs(mass(basis)-mass(stock))<.05
    for x,y in zip(broad(basis),broad(stock)):assert np.abs(x-y).max()<.02
    rings=part.data[0].copy()
    centre=rings.mean(axis=1,keepdims=True)
    rings=centre+(rings-centre)*(1.+.18/29.2)
    for i,j in ((0,1),(-1,-2)):
        v=centre[i]-centre[j]
        rings[i]+=.4*v/np.linalg.norm(v)
    enlarged=build(replace(part,data=(rings,*part.data[1:])),0.)
    check(enlarged)
    return enlarged


def overlaps(a,b):
    return (a[0]<b[1]+.01).all() and (b[0]<a[1]+.01).all()


def pad_cut(part,s):
    """Clear removable headrest foam from the machined returns of the foot."""
    from dataclasses import replace
    from step import build
    import numpy as np
    assert part.kind=='skin'
    for x,y in zip(broad(build(part,0.)),broad(s)):assert np.abs(x-y).max()<.02
    t=part.data[0].copy()
    v=t.mean(axis=1,keepdims=True)
    t=v+(t-v)*1.008
    t[0,:,0]-=.4
    t[-1,:,0]+=.4
    a=build(replace(part,data=(t,*part.data[1:]),seams=()),0.)
    check(a)
    return a


def source(folder,c):
    code=c.code.replace(' ','-')
    base=shared()
    parts=base+specific(c)
    names=list(identity(parts))
    blocks=labels(folder/(code+'.step'),c)
    files,front,_,_=changes(folder,code,parts)
    n=len(base)
    stock={i-n:front[i] if i in front else blocks[k] for i,k in enumerate(names)
           if parts[i].name in (*WALLS,*TAGS)}
    meta={i:parts[i+n]for i in stock}
    bounds={i:broad(item)for i,item in stock.items()}
    keys=[i for i,p in meta.items()if p.name in TAGS]
    assert len(keys)==7
    order=(RAIL,PAD,RING,STUD)
    keys.sort(key=lambda i:order.index(meta[i].name))
    candidates={i:[j for j in keys if overlaps(bounds[i],bounds[j])]
                for i,p in meta.items() if p.name in WALLS}
    candidates={i:q for i,q in candidates.items() if q}
    return meta,stock,files,candidates



def pocket(i,stock,tools,debug=False):
    work=stock[i]
    taken=[]
    before=mass(work)
    for j,tool in tools.items():
        if debug:print('Tool',i,j,flush=True)
        common=overlap(work,tool)
        if common<=.0001:continue
        work=trim(work,[tool])
        taken.append([j,common])
    if not taken:return None
    check(work)
    after=mass(work)
    delta=sum(r for j,r in taken)
    if not .08<after/before<1. or abs(before-after-delta)>max(.1,.00002*before):
        raise ValueError((i,before,after,delta))
    return work,dict(cuts=taken,original=before,stock=after,removed=delta)


def verify(work,tools,record):
    remaining={k:overlap(work,tool) for k,tool in tools.items()}
    if max(remaining.values())>.001:raise ValueError(('residual',remaining))
    record['after']=remaining


def package(folder,code,*,test=False):
    method=digest(Path(__file__))
    path=folder/(code+'-Sockets.step')
    note=folder/'Checks'/(code+'-Sockets.json')
    temp=path.with_suffix('.pending')
    if note.exists() or path.exists():
        report=read(note)
        assert digest(path)==report['sha256']
        assert all(digest(folder/k)==v for k,v in report['source'].items())
        if report.get('headrestScale')==1.008:
            assert report['method']==method
            print('Current',code,flush=True)
            return report
        # Only the checked, direct-contact trials may be superseded.
        assert 'headrestScale' not in report and report['method'] in (
            'a69e051d59227d7e45008ee4077485488f526aaaec2655cf5d259a172b93ada8',
            '01ef62ca479229a8b16b87b4eb79d2cc115a2663ca3103094cfbf787da5daa93',method)
        print('Retire trial',code,flush=True)
    c=CARS[code]
    print('Prepare',code,flush=True)
    meta,stock,files,possible=source(folder,c)
    refs=read(folder/'Checks'/(code+'-Mount.json'))
    assert refs['source'][code+'.step']==files[code+'.step']
    assert digest(folder/refs['file'])==refs['sha256']
    j,=(i for i in meta if meta[i].name==RAIL)
    cutters={**stock,j:relief(meta[j],stock[j])}
    files[refs['file']]=refs['sha256']
    data={}
    done={}
    for i,ids in possible.items():
        print('Seat',code,i,meta[i].name,flush=True)
        # Use the full enlarged cutter for cuts and unrelieved stock
        # (a superset of each mounted insert) for independent inspection.
        foam=meta[i].name=='Headrest cheek'
        tools={k:pad_cut(meta[k],stock[k])if foam and meta[k].name==PAD else cutters[k]for k in ids}
        result=pocket(i,stock,tools)
        if result:
            done[i],data[i]=result
    assert len(done)>=9
    modes={i:(0,0)for i in done}
    packet=dict(work=done,parts=meta,modes=modes,original=max(meta)+1)
    assert not temp.is_symlink() and not temp.exists() and not path.is_symlink()
    try:
        rows=export(temp,c,packet,**POCKET)
        print('Read',code,len(rows),flush=True)
        rebuilt=reimport(temp,c,rows,**POCKET)
        assert set(done)==set(rebuilt)
        for r in rows:
            i=r['local']
            assert r['replace'] and r['id']>=0
            print('Verify',code,i,meta[i].name,flush=True)
            verify(rebuilt[i],{k:stock[k]for k in possible[i]},data[i])
            if meta[i].name=='Headrest cheek':
                gap={}
                for t in possible[i]:
                    if meta[t].name not in [RAIL,PAD]:continue
                    dist=BRepExtrema_DistShapeShape(rebuilt[i],stock[t])
                    assert dist.IsDone() and not dist.InnerSolution() and dist.Value()>.025
                    gap[t]=dist.Value()
                r['clearanceMM']=gap
            r.update(data[i])
        largest=max(max(row['after'].values())for row in rows)
        result=dict(code=code,file=path.name,source=files,sha256=digest(temp),method=method,
                    radialReliefMM=.18,endExtensionMM=.4,headrestScale=1.008,
                    items=rows,maxIntersection=largest,pairs=sum(len(r['after'])for r in rows))
        assert all(digest(folder/k)==v for k,v in files.items())
        if not test:
            assert method==digest(Path(__file__))
            if note.exists() or path.exists():
                assert digest(path)==read(note)['sha256']==report['sha256']
                result['trial']=dict(sha256=report['sha256'],method=report['method'])
            temp.replace(path)
            save(note,result)
        print('Finished',code,len(rows),result['pairs'],largest,flush=True)
        return result
    finally:
        if temp.is_file()and not temp.is_symlink():temp.unlink()


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('codes',nargs='+',choices=CARS)
    ap.add_argument('--trial',action='store_true')
    args=ap.parse_args()
    assert __debug__
    for code in args.codes:package(args.folder,code,test=args.trial)
