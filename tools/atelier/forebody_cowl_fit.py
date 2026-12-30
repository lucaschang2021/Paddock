"""Build and check both removable cockpit lips against the assembled STEP layers.

The lens is unmodified and is checked once on its design B-rep and again
in the full AP214 assembly. Never remove the centre post to fit a shroud.
"""
from pathlib import Path
import sys,traceback
import numpy as np
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from step import build,check
from forebody_arch import ARC,FRONT,CARS,digest,read,save
from forebody_rear_package import export,reimport
from forebody_front_package import fingerprint
from forebody_inlay import CUTS
from forebody_stays_fit import KIT
from forebody_cowl import NAME,TUB,RAIL,PROTECT,LINES,RESIN,entry
import forebody_cowl

TOOL=dict(study='Cockpit front returns',modules={0:'Left and right cheek moulds'})
LENS='Camera window'
SHELL=dict(study='Front details',modules={0:FRONT[0]})


def authors():
    return {p.name:digest(p) for p in (Path(__file__),Path(forebody_cowl.__file__))}


def inputs(root,code,objects=None):
    result={}
    for suffix,spec in [('Pylons',KIT)if code=='SF-26'else('Cap',SHELL),('Arc',ARC),('Inlay',CUTS)]:
        note=root/'Checks'/(code+'-'+suffix+'.json')
        record=read(note)
        assert record['code']==code
        if suffix=='Cap':record=record['step']
        asset=root/record['file']
        assert record['file']==code+'-'+suffix+'.step'and digest(asset)==record['sha256']
        result[asset.name]=record['sha256']
        result['Checks/'+note.name]=digest(note)
        if objects is not None:
            items=record['items']
            modules={r['sg']:spec['modules'][r['sg']]for r in items}
            shapes=reimport(asset,CARS[code],items,study=spec['study'],modules=modules)
            for r in items:
                if r['part']in PROTECT:
                    j=r['local']
                    assert j not in objects
                    objects[j]=shapes[j]
    result[code+'.step']=read(root/'Checks'/'Fits.json')[code]['asset']
    return result


def verify(record,code,root):
    assert record['code']==code and record['authors']==authors()
    assert record['source']==inputs(root,code)
    assert record['file']==code+'-Cowl.step'and digest(root/record['file'])==record['sha256']
    assert record['spec']==list(LINES[code])and record['resin']==list(RESIN[code])
    assert len(record['items'])==2 and record['pairs']==12
    for row in record['items']:
        assert row['part']==NAME and row['material']==11 and row['group']==6 and not row['replace']
        assert len(row['spacingMM'])==6 and min(row['spacingMM'].values())>.04
        assert row['spacingMM']['0']<1.45 and row['sightMM']>3.
        assert row['net']and row['volume']>1000.


def spacing(a,b):
    probe=BRepExtrema_DistShapeShape(a,b)
    assert probe.IsDone()
    return probe.Value()


def issue(root,code,trial=False):
    asset=root/(code+'-Cowl.step')
    stamp=root/'Checks'/(asset.stem+'.json')
    staged=asset.with_suffix('.pending.step')
    assert all(not q.is_symlink() and q.resolve()==q for q in (asset,stamp,staged))
    if asset.exists()or stamp.exists():
        data=read(stamp)
        verify(data,code,root)
        print('Current',code,flush=True)
        return data
    assert not staged.exists()
    writers=authors()
    car,parts,new=entry(code)
    start=len(parts)+(12 if code=='AMR26'else 14)
    members={start+i:part for i,part in enumerate(new)}
    stock={}
    src=inputs(root,code,stock)
    k,=[i for i,p in enumerate(parts)if p.name==LENS]
    stock[k]=build(parts[k],0.)
    assert len(stock)==6 and all(parts[j].name in PROTECT for j in stock)
    assert sorted(parts[j].name for j in stock)==sorted([*PROTECT,RAIL])
    window=np.max(np.abs(parts[k].data[0][:,:,2]))
    made={j:build(s,0.)for j,s in members.items()}
    for shape in made.values():check(shape)
    exportable=dict(work=made,parts=members,modes={j:(0,0)for j in members},original=start)
    try:
        rows=export(staged,car,exportable,**TOOL)
        finished=reimport(staged,car,rows,**TOOL)
        for row in rows:
            i=row['local']
            check(finished[i])
            poles=members[i].data[0]
            # Side margin protects the optical path even on the short W17
            # and the wider camera housing of the AMR26.
            margin=float(np.min(abs(poles[:,:,2]))-window)
            assert margin>3.
            gaps={str(j):round(float(spacing(finished[i],s)),6)for j,s in stock.items()}
            assert min(gaps.values())>.04 and gaps['0']<1.45,(code,i,gaps)
            row.update(spacingMM=gaps,sightMM=round(margin,5),net=fingerprint(poles))
        assert abs(rows[0]['volume']/rows[1]['volume']-1.)<.00001
        result=dict(code=code,file=asset.name,sha256=digest(staged),items=rows,
                    authors=writers,source=src,pairs=12,spec=list(LINES[code]),resin=list(RESIN[code]))
        assert src==inputs(root,code)and writers==authors()
        if not trial:
            assert not asset.exists()and not stamp.exists()
            staged.rename(asset)
            try:
                verify(result,code,root)
                save(stamp,result)
            except BaseException:
                if not stamp.exists()and digest(asset)==result['sha256']:asset.rename(staged)
                raise
        print('Lips',code,[r['spacingMM']['0']for r in rows],rows[0]['sightMM'],round(rows[0]['volume'],2),flush=True)
        return result
    finally:
        if staged.is_file()and not staged.is_symlink()and staged.resolve().parent==root:staged.unlink()


if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    assert folder.name=='Forebody'and __debug__
    failed=[]
    for key in sys.argv[2:]:
        if key=='--trial':continue
        assert key in LINES
        try:issue(folder,key,'--trial'in sys.argv)
        except Exception:
            traceback.print_exc()
            failed.append(key)
    if failed:raise AssertionError(failed)
