"""Fit the removable forward Halo closeout and its column, in mm.

Use the production pole nets to cut the cavity. Check it against the
reopened parts in the actual carrier. Both original parts remain in the Arc
assembly for rollback, under the very same item numbers.
"""
import sys,traceback
from pathlib import Path
from step import build,check
import forebody_brow
from forebody_brow import BOW,POST,LIP,VANE,FAN,apply_to
from forebody_arch import ARC,CARS,digest,read,save,mass,trim,fit
from forebody_hardware import KIT
from forebody_rear_package import export,reimport
from forebody_front_package import fingerprint
from forebody_photograph import mounted
from forebody_cowl_fit import spacing,TOOL as COLLAR,SHELL as BASE
from forebody_cowl import TUB,CAMERA,NAME as CHEEK
from forebody_stays_fit import KIT as NOSE

TOOL=dict(study='Front arch blend',modules={0:'Crown and central post'})


def authors():
    return {p.name:digest(p) for p in (Path(__file__),Path(forebody_brow.__file__))}


def inputs(root,code,objects=None):
    result={}
    nose=('Pylons',NOSE)if code=='SF-26'else('Cap',BASE)
    for suffix,spec in [('Mount',KIT),('Arc',ARC),nose,('Cowl',COLLAR)]:
        receipt=root/'Checks'/(code+'-'+suffix+'.json')
        row=read(receipt)
        assert row['code']==code
        if suffix=='Cap':row=row['step']
        model=root/row['file']
        assert model.name==code+'-'+suffix+'.step'
        assert model.resolve()==model and model.parent==root and digest(model)==row['sha256']
        result[model.name]=row['sha256']
        result['Checks/'+receipt.name]=digest(receipt)
        if objects is not None:
            items=row['items']
            names={q['sg']:spec['modules'][q['sg']]for q in items}
            pieces=reimport(model,CARS[code],items,study=spec['study'],modules=names)
            for q in items:
                if q['part'] in (BOW,POST,LIP,VANE,CHEEK,TUB,CAMERA):
                    k=q['local']
                    assert k not in objects
                    objects[k]=pieces[k]
    return result


def cut(code,stock):
    car,parts=mounted(code)
    updated=apply_to(code,parts)
    i,k,j=[next(p for p,item in enumerate(parts)if item.name==t)for t in (BOW,POST,LIP)]
    assert parts[0].name==TUB and i in stock and k in stock and j in stock
    rail=build(parts[i],0.)
    arm=build(updated[k],0.)
    peak=build(updated[j],0.)
    check(arm)
    check(peak)
    post=trim(arm,[stock[0],rail])
    hood=trim(peak,[rail,arm])
    assert .1<mass(hood)/mass(peak)<1. and .1<mass(post)/mass(arm)<1.
    return car,parts,{k:updated[k],j:updated[j]},{k:post,j:hood}


def check_pairs(record):
    rows=record['items']
    assert [r['part']for r in rows]==[POST,LIP]
    assert .7<rows[0]['volume']/rows[0]['stock']<1.
    assert 1.<rows[1]['volume']/rows[1]['stock']<2.5
    assert {(p['partName'],p['name'])for p in record['contact']}=={
        (LIP,BOW),(LIP,POST),(POST,BOW),(POST,TUB)}
    assert len(record['contact'])==4 and len(record['vanes'])in (0,2)
    assert all(p['gap']<.005 and p['after']<.001 for p in record['contact'])
    assert all(d>2. for d in record['vanes'])
    assert len(record['cheeks'])==2 and min(record['cheeks'])>.04
    assert 0.<=record['camera']<.001


def verify(record,code,root):
    assert record['code']==code and record['authors']==authors()
    assert record['spec']==list(FAN[code])and record['source']==inputs(root,code)
    assert record['file']==code+'-Brow.step'and digest(root/record['file'])==record['sha256']
    previous=read(root/'Checks'/(code+'-Arc.json'))
    for row in record['items']:
        old,=[r for r in previous['items']if r['part']==row['part']]
        for tag in ('id','local','part','title','group','material','replace'):
            assert row[tag]==old[tag]
        assert row['replace']and row['material']==11 and row['group']==6
        assert abs(old['volume']/row['stock']-1.)<.00001
        assert len(row['net'])==64 and row['net']!=row['originalNet']
    check_pairs(record)


def issue(root,code,trial=False):
    from forebody_arch import overlap
    asset=root/(code+'-Brow.step')
    stamp=root/'Checks'/(asset.stem+'.json')
    staged=asset.with_suffix('.pending.step')
    assert all(not q.is_symlink()and q.resolve()==q for q in (asset,stamp,staged))
    if asset.exists()or stamp.exists():
        data=read(stamp)
        verify(data,code,root)
        print('Current',code,flush=True)
        return data
    assert not staged.exists()
    writers=authors()
    seated={}
    src=inputs(root,code,seated)
    car,parts,blanks,made=cut(code,seated)
    packet=dict(work=made,parts=blanks,modes={k:(0,0)for k in made},original=len(parts))
    try:
        rows=export(staged,car,packet,**TOOL)
        new=reimport(staged,car,rows,**TOOL)
        for row in rows:
            j=row['local']
            check(new[j])
            assert abs(mass(new[j])/mass(made[j])-1.)<.0000021
            row.update(stock=mass(seated[j]),net=fingerprint(blanks[j].data[0]),
                       originalNet=fingerprint(parts[j].data[0]))
        lookup={p.name:i for i,p in enumerate(parts)if i in seated}
        installed={**seated,**new}
        contact=[]
        for a,b in ((LIP,BOW),(LIP,POST),(POST,BOW),(POST,TUB)):
            i,j=lookup[a],lookup[b]
            clash,gap=fit(installed[i],installed[j])
            contact.append(dict(part=i,tool=j,partName=a,name=b,after=clash,gap=gap))
        low,high=new[lookup[POST]],new[lookup[LIP]]
        camera=overlap(low,seated[lookup[CAMERA]])
        vanes=[round(spacing(high,tool),6)for i,tool in seated.items()
               if i<len(parts)and parts[i].name==VANE]
        cheeks=[round(spacing(low,tool),6)for i,tool in seated.items()if i>=len(parts)]
        result=dict(code=code,file=asset.name,sha256=digest(staged),items=rows,cheeks=cheeks,
                    authors=writers,source=src,spec=list(FAN[code]),contact=contact,
                    vanes=vanes,camera=camera)
        check_pairs(result)
        assert src==inputs(root,code)and writers==authors()
        assert not asset.exists()and not stamp.exists()
        if not trial:
            staged.rename(asset)
            try:
                verify(result,code,root)
                save(stamp,result)
            except BaseException:
                if not stamp.exists()and digest(asset)==result['sha256']:asset.rename(staged)
                raise
        print('Arch',code,round(mass(low),1),round(mass(high),1),vanes,cheeks,camera,flush=True)
        return result
    finally:
        if staged.is_file()and not staged.is_symlink()and staged.resolve().parent==root:staged.unlink()


if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    assert folder.name=='Forebody'and __debug__
    failed=[]
    for key in sys.argv[2:]:
        if key=='--trial':continue
        assert key in FAN
        try:issue(folder,key,'--trial'in sys.argv)
        except Exception:
            traceback.print_exc()
            failed.append(key)
    if failed:raise AssertionError(failed)
