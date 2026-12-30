"""Machine six A526 side seats and inspect them again after AP214 exchange."""
from pathlib import Path
import json
import sys
from types import SimpleNamespace

if __name__=='__main__':
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))

import numpy as np
from forebody_arch import CARS,fit
from forebody_chin_fit import KIT as CHIN, signature, verify as verify_chin
from forebody_rear_package import export,reimport
from forebody_wall_fit import read,digest
from forebody_stud import layout, machine, equilibrate, CODE, COUNT, TITLE, FIRST, LOCAL
from step import check

HERE=Path(__file__).resolve().parent
BASE='Checks/A526-Chin.json'
NAME='A526-Studs'
KIT=dict(study='A526 service lands',modules={0:'Spot faced cap',1:'External adjusters'})


def authors():
    return {k:digest(HERE/k)for k in ('forebody_stud.py','forebody_stud_fit.py',
                'forebody_stud_survey.py','forebody_chin_fit.py','forebody_rear_package.py')}


def seats(bodies):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    prior=bodies[0]
    rows=[]
    for i in (0,*LOCAL):
        q=bodies[i]
        check(q)
        test=BOPAlgo_CheckerSI()
        test.AddArgument(q)
        test.SetLevelOfCheck(5)
        test.SetRunParallel(False)
        test.SetNonDestructive(True)
        test.Perform()
        assert not test.HasErrors() and test.DS().Interferences().Extent()==0,i
        if not i:continue
        a,d=fit(BRepBuilderAPI_Copy(q).Shape(),BRepBuilderAPI_Copy(prior).Shape())
        assert abs(a)<.001 and d<.001
        clear=min(BRepExtrema_DistShapeShape(q,bodies[j]).Value() for j in LOCAL if j!=i)
        assert clear>65.
        rows.append(dict(local=i,volume=a,gap=d,separation=clear))
        print('Retainer',i,d,clear,flush=True)
    return rows


def produce(root,work,temp,*,probe=False):
    from forebody_chin import apply as nose
    from forebody_datum_survey import surfaces
    from forebody_stud_survey import compare
    from forebody_photograph import setup
    from forebody_checks import number
    setup(root)
    ledger=verify_chin(root,read(root/BASE))
    c,_,datum=surfaces(root)
    cap=nose(c,datum,pose=ledger['fit'])[0]
    assert signature(cap)==ledger['items'][0]['net']
    base=reimport(root/ledger['file'],c,ledger['items'],**CHIN)[0]
    axes=layout(base)
    views=compare(work,c,cap,base,axes)
    skin,buttons=machine(base,axes)
    parts={0:cap,**{j:SimpleNamespace(name=TITLE,material=6,group=0) for j in LOCAL}}
    packet=dict(work={0:skin,**dict(zip(LOCAL,buttons,strict=True))},parts=parts,original=LOCAL[0],
                modes={0:(0,0),**{j:(1,0)for j in LOCAL}})
    rows=export(temp,c,packet,**KIT)
    actual=reimport(temp,c,rows,**KIT)
    joints=seats(actual)
    field=equilibrate(actual[0],base,axes,detail=True)
    for j,r in enumerate(rows[1:]):
        assert r['volume']<field[j]['volumeByIntersection']
        if j<3:assert abs(r['volume']-rows[j+4]['volume'])<.002
    result=dict(code=CODE,file=NAME+'.step',sha256=digest(temp),parent=digest(root/BASE),
                origin=digest(root/(CODE+'.step')),net=signature(cap),photos=views,
                items=rows,authors=authors(),seats=joints,lands=field,
                axes=[dict(centre=p.tolist(),axis=v.tolist()) for p,v in axes])
    return json.loads(json.dumps(result,default=number,allow_nan=False))


def verify(root,data,staged=None):
    assert data['code']==CODE and data['file']==NAME+'.step' and data['authors']==authors()
    assert digest(staged or root/data['file'])==data['sha256']
    assert data['origin']==digest(root/(CODE+'.step')) and data['parent']==digest(root/BASE)
    assert data['net']==read(root/BASE)['items'][0]['net']
    assert [r['local'] for r in data['items']]==[0,*LOCAL]
    for j,r in enumerate(data['items']):
        assert r['replace']==(j==0) and r['group']==0 and r['id']==683+r['local']
        assert r['reopenVolumeDelta']<max(.002,.000002*r['volume'])
    assert len(data['seats'])==len(data['lands'])==len(data['axes'])==COUNT
    for r in data['seats']:
        assert abs(r['volume'])<.001 and r['gap']<.001 and r['separation']>65.
    for n in data['lands']:
        assert n['rays']==80 and n['preserved']<.00001 and n['delta']<.025
    for view in data['photos']:
        assert view['after']['radius']['mae']<min(1.1,.15*view['before']['radius']['mae'])
    return data


def install(root,parts,files,swaps,targets,nose):
    ledger='Checks/'+NAME+'.json'
    data=verify(root,read(root/ledger))
    assert files[BASE]==data['parent'] and nose['net']==data['net']
    assert len(parts)==FIRST and 683 in swaps
    packet=reimport(root/data['file'],CARS[CODE],data['items'],**KIT)
    for r in data['items']:
        i,j=r['id'],r['local']
        if j:
            assert i not in swaps and i==len(parts)
            parts.append(SimpleNamespace(name=TITLE,group=0,material=6))
        assert (parts[i].name,parts[i].material)==(r['part'],r['material'])
        swaps[i]=packet[j]
        targets[i]=r['volume']
    files[data['file']]=data['sha256']
    files[ledger]=digest(root/ledger)
    return dict(ids=[r['id']for r in data['items']],seats=len(data['seats']),net=data['net'])


def run(root, work, mode):
    from forebody_photograph import setup
    setup(root)
    assert __debug__ and mode in ('probe','trial','issue','verify')
    dest = root/(NAME+'.step')
    note = root/'Checks'/(NAME+'.json')
    temp = work.parent/'shared/exchange'/(NAME+'.pending.step')
    stage = note.with_suffix('.pending')
    assert all(p.resolve()==p and not p.is_symlink() for p in (dest,note,temp,stage))
    assert not temp.exists() and not stage.exists()
    if note.exists():
        verify(root, read(note))
        print('Rechecked',note.name,flush=True)
        return
    assert not dest.exists() and mode != 'verify'
    try:
        with temp.open('xb'):
            pass
        result = produce(root,work,temp,probe=mode=='probe')
        if mode=='probe':
            return
        verify(root,result,temp)
        if mode=='trial':
            return
        with stage.open('x',encoding='utf8') as f:
            json.dump(result,f,indent=1,ensure_ascii=False,allow_nan=False)
        assert read(stage)==result and not dest.exists() and not note.exists()
        temp.rename(dest)
        try:
            verify(root,result)
            stage.rename(note)
        except BaseException:
            if not note.exists() and digest(dest)==result['sha256']:
                dest.rename(temp)
            raise
        print('Issued',dest,result['sha256'],flush=True)
    finally:
        for p in (temp,stage):
            if p.is_file() and not p.is_symlink() and p.resolve()==p:
                p.unlink()


if __name__ == '__main__':
    folder, target, task = sys.argv[1:]
    run(Path(folder).resolve(),Path(target).resolve(),task)
