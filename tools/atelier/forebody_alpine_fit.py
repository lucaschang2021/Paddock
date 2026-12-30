"""Mill a pair of A526 shoulder vanes on the production intake and reopen them.

The exchange is a removable two-piece option. The Blender scene receives the
reopened solids in memory. No original STEP, mobile car or scene is edited.
"""
import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sys

import numpy as np

os.environ.setdefault('ATELIER_SERIES','track')

from forebody_alpine_horns import LIP, TIPS, CODE, form
from forebody_photograph import setup
from forebody_wall_fit import read,digest


TAG='A526-Horns'
KIT=dict(study='Intake shoulder blades',modules={0:'Left vane',1:'Right vane'})


def signature(root):
    paths=('forebody_alpine_horns.py','forebody_alpine_survey.py','forebody_alpine_fit.py',
           'forebody_joint_mesh.py','forebody_service_packet.py','forebody_rear_package.py',
           'forebody_tcam.py','track_rollover.py','sculpt.py','geometry.py','step.py')
    return dict(authors={k:digest(Path(__file__).with_name(k)) for k in paths},
                sources={k:digest(root/k) for k in ('A526.step','A526-Tower.step','A526-Surface.blend')})


def readback(root):
    note=read(root/'Checks'/(TAG+'.json'))
    assert note['code']==CODE and note['file']==TAG+'.step'
    assert note['sha256']==digest(root/note['file'])
    assert note['signature']==signature(root)
    assert [entry['local'] for entry in note['items']]==list(TIPS)
    return note


def reopen(output,items,reference=None):
    from forebody_rear_package import CARS,reimport
    from forebody_service_packet import finish
    parts=reimport(output,CARS[CODE],items,**KIT)
    results={}
    for row in items:
        i=row['local']
        body,(v,f,n,_)=finish(parts[i],False)
        assert not body['fallbackCount'] and body['error']<.0003
        assert abs(body['exact']/row['volume']-1.)<.0000021
        body['meshSHA']=sha256(v.tobytes()+f.tobytes()+n.tobytes()).hexdigest()
        if reference:
            assert row['body']==body
        else:
            row['body']=body
        key=str(i)
        results[key+'v']=v
        results[key+'f']=f
        results[key+'n']=n
    return parts,results


def checks(seat,parts):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    from forebody_arch import fit
    from step import check
    rows=[]
    for k in TIPS:
        solid=parts[k]
        check(solid)
        tester=BOPAlgo_CheckerSI()
        tester.AddArgument(solid)
        tester.SetLevelOfCheck(5)
        tester.SetRunParallel(False)
        tester.SetNonDestructive(True)
        tester.Perform()
        assert not tester.HasErrors() and tester.DS().Interferences().Extent()==0,k
        def cp(s):
            return BRepBuilderAPI_Copy(s).Shape()
        v,g=fit(cp(seat),cp(solid))
        w,h=fit(cp(solid),cp(seat))
        assert max(abs(v),abs(w))<.001 and max(g,h)<.005
        rows.append(dict(pair=[LIP,k],overlapMM3=[v,w],gapMM=max(g,h)))
    return rows


def blank(car):
    from assembly import specific
    from forebody_tcam import apply
    items=apply(car,specific(car))
    assert items[LIP].name=='Roll hoop intake'
    assert tuple(i for i,p in enumerate(items) if p.name=='Airbox horn')==TIPS
    return items


def before_fields(before):
    from sculpt import part_mesh
    out={}
    for i in TIPS+(LIP,):
        a,f=part_mesh(before[i])
        out[str(i)+'old']=np.asarray(a[:,:3],'<f4',order='C')
        out[str(i)+'tri']=np.asarray(f.reshape(-1,3),'<i4',order='C')
    return out


def photo(work,before,items,fields):
    from forebody_alpine_survey import inspect
    from sculpt import part_mesh
    stock=[part_mesh(before[i]) for i in TIPS]
    # Keep the camera, mast, both aerials and the actual intake as occluders.
    blockers=[part_mesh(before[i]) for i in range(LIP,315) if before[i].group==5]
    cut=[]
    for r in items:
        key=str(r['local'])
        world=fields[key+'v']+np.array(r['body']['origin'])
        pos=world[:,[0,2,1]]*[1.,1.,-1.]
        cut.append((pos,fields[key+'f']))
    return inspect(work,stock,cut,blockers)


def make(root,work,output):
    from assembly import shared
    from forebody_machine import CARS,build
    from forebody_step_join import labels,identity
    from forebody_rear_package import export,volume
    from forebody_checks import static_pairs
    from forebody_clevis import cut
    from forebody_tcam import stamp
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    car=CARS[CODE]
    before=blank(car)
    parts=before.copy()
    for i,p in zip(TIPS,form(),strict=True):
        assert (parts[i].name,parts[i].group,parts[i].material)==(p.name,p.group,p.material)
        parts[i]=p
    assert [i for i,item in enumerate(parts) if item is not before[i]]==list(TIPS)
    pairs,tried=static_pairs(car,parts,TIPS)
    print('Installed neighbours',tried,pairs,flush=True)
    assert pairs=={f'{LIP} Roll hoop intake / {j} Airbox horn' for j in TIPS}
    common=shared()
    names=list(identity(common+before))
    index=labels(root/(CODE+'.step'),car)
    assert set(names)==set(index)
    seat=index[names[len(common)+LIP]]
    del index
    cut_parts={}
    removed={}
    for i in TIPS:
        piece=build(parts[i],0.)
        start=volume(piece)
        result=cut(piece,BRepBuilderAPI_Copy(seat).Shape(),str(i))
        cut_parts[i]=result
        removed[str(i)]=start-volume(result)
        assert .1*start<removed[str(i)]<.86*start
    batch=dict(work=cut_parts,parts=parts,original=len(before),
               modes={i:(j,0) for j,i in enumerate(TIPS)})
    rows=export(output,car,batch,**KIT)
    reopened,fields=reopen(output,rows)
    cuts=checks(seat,reopened)
    assert abs(rows[0]['volume']/rows[1]['volume']-1.)<1.e-6
    for r in rows:
        i=r['local']
        r.update(before=stamp(before[i]),after=stamp(parts[i]))
        print('Reopened',i,r['volume'],r['body']['error'],flush=True)
    survey=photo(work,before,rows,fields)
    data=dict(code=CODE,file=TAG+'.step',sha256=digest(output),signature=signature(root),
              neighbours=sorted(pairs),tested=tried,items=rows,removedMM3=removed,seats=cuts,
              survey=survey,old={k:sha256(v.tobytes()).hexdigest() for k,v in before_fields(before).items()})
    return json.loads(json.dumps(data,allow_nan=False))


def main(root,work,mode):
    from forebody_rear_package import CARS
    check=root/'Checks'/(TAG+'.json')
    step=root/(TAG+'.step')
    pending=work.parent/'shared/exchange'/(TAG+'.pending.step')
    note=check.with_suffix('.pending')
    assert all(p.resolve()==p and not p.is_symlink() for p in (check,step,pending,note))
    assert not pending.exists() and not note.exists()
    if mode in ('verify','pack'):
        doc=readback(root)
        _,fields=reopen(step,doc['items'],reference=True)
        old=before_fields(blank(CARS[CODE]))
        assert {k:sha256(v.tobytes()).hexdigest() for k,v in old.items()}==doc['old']
        if mode=='pack':
            stream=io.BytesIO()
            np.savez(stream,**fields,**old)
            sys.stdout.buffer.write(stream.getvalue())
        else:
            print('Rechecked',step.name,len(doc['items']),flush=True)
        return
    assert not step.exists() and not check.exists()
    try:
        with pending.open('xb'):
            pass
        doc=make(root,work,pending)
        if mode=='probe':
            return
        assert mode=='publish'
        with note.open('x',encoding='utf8') as dst:
            json.dump(doc,dst,allow_nan=False,indent=1)
        assert read(note)==doc and digest(pending)==doc['sha256']
        pending.rename(step)
        try:
            note.rename(check)
        except BaseException:
            if not check.exists() and digest(step)==doc['sha256']:
                step.rename(pending)
            raise
    finally:
        for p in (pending,note):
            if p.is_file() and not p.is_symlink() and p.resolve()==p:
                p.unlink()


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('root',type=Path)
    cli.add_argument('work',type=Path)
    cli.add_argument('mode',choices=['probe','publish','verify','pack'])
    args=cli.parse_args()
    assert __debug__ and args.root.name=='Forebody' and args.work.name=='latest'
    setup(args.root.resolve())
    main(args.root.resolve(),args.work.resolve(),args.mode)
