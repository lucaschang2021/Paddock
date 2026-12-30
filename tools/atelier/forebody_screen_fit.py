"""Five relieved grille vanes. Reopen each AP214 blade, then check
the old lip, adjacent blades and the previous four IDs before release.
"""
from pathlib import Path
from itertools import combinations
import sys
import numpy as np
from forebody_cowl_fit import CARS,build,check,digest,read,save,spacing,reimport,export,SHELL,fingerprint
from forebody_screen import NAME,LOCAL,CENTRES,assembly
import forebody_screen

CODE='R26'
KIT=dict(study='Nose entry screen',modules={0:'Inlet aerofoils'})
REFS={'bahrain-06-audi.webp':([1269,1502,1301,1507],12),
      'gp-audi-4.webp':([2269,1021,2316,1030],32)}


def writers():return {p.name:digest(p)for p in (Path(__file__),Path(forebody_screen.__file__))}


def sources(root):
    path=root/'Checks/R26-Cap.json'
    name=read(path)['step']['file']
    assert name=='R26-Cap.step'
    return {name:digest(root/name),'Checks/'+path.name:digest(path),
            'R26.step':read(root/'Checks/Fits.json')[CODE]['asset']}


def evidence(ref):
    from PIL import Image
    teams=read(Path(__file__).parents[2]/'assets_ref/index.json')['teams']
    photos={p['file']:p for p in teams['audi']['photographs']}
    result={}
    for name,(rect,floor)in REFS.items():
        path=ref/name
        assert photos[name]['sha256']==digest(path)
        with Image.open(path)as frame:q=np.asarray(frame.crop(rect).convert('L'),float)
        profile=q.mean(0)
        # Omit four outer samples at either wall. Check the positions
        # independently on each image, without rescaling either frame.
        peaks=[i for i in range(4,len(profile)-4)if profile[i]>floor
               and profile[i]>profile[i-1] and profile[i]>=profile[i+1]]
        gaps=np.diff(peaks)
        assert len(peaks)==5 and gaps.max()-gaps.min()<=2
        result[name]=dict(crop=rect,sha256=photos[name]['sha256'],samples=profile.round(3).tolist(),
                          centres=[rect[0]+n for n in peaks],pitch=float(np.mean(gaps)))
    return result


def prepare():
    from assembly import specific
    stock=specific(CARS[CODE])
    new=assembly(stock)
    end=len(stock)+16
    return stock,dict(zip((*LOCAL,end),new,strict=True))


def verify(doc,root):
    assert doc['code']==CODE and doc['authors']==writers()
    assert doc['source']==sources(root)and doc['file']=='R26-Screen.step'
    assert doc['sha256']==digest(root/doc['file'])
    assert len(doc['items'])==5 and len(doc['evidence'])==2
    assert min(doc['neighboursMM'])>4. and len(doc['neighboursMM'])==10
    for z,r in zip(CENTRES,doc['items'],strict=True):
        assert r['id']==r['local']+683 and r['replace']==(r['local']in LOCAL)
        assert r['part']==NAME and r['material']==6 and r['group']==0 and r['centreMM']==z
        assert .14<r['seatMM']<.31 and r['volume']>100.
        assert abs(r['reopenVolumeDelta'])<.0003


def publish(root,ref,trial=False):
    target=root/'R26-Screen.step'
    report=root/'Checks/R26-Screen.json'
    tmp=target.with_suffix('.pending.step')
    assert root.name=='Forebody'and all(q.resolve()==q and not q.is_symlink()for q in (tmp,report,target))
    survey=evidence(ref)
    if report.exists():
        old=read(report)
        verify(old,root)
        assert old['evidence']==survey
        return old
    assert not target.exists()and not tmp.exists()
    authors=writers()
    base=sources(root)
    original,parts=prepare()
    car=CARS[CODE]
    nose=read(root/'Checks/R26-Cap.json')['step']
    shell=reimport(root/nose['file'],car,nose['items'],**SHELL)[0]
    solids={i:build(p,0.)for i,p in parts.items()}
    for s in solids.values():check(s)
    packet=dict(work=solids,parts=parts,modes={i:(0,0)for i in parts},original=max(parts))
    try:
        rows=export(tmp,car,packet,**KIT)
        fitted=reimport(tmp,car,rows,**KIT)
        for z,r in zip(CENTRES,rows,strict=True):
            j=r['local']
            check(fitted[j])
            poly=parts[j].data[0]
            assert abs(poly[:,:,2].mean()-z)<1.e-8
            clearance=spacing(fitted[j],shell)
            assert .14<clearance<.31
            r.update(seatMM=round(clearance,6),centreMM=z,net=fingerprint(poly))
            if j in LOCAL:r.update(old=fingerprint(original[j].data[0]))
        between=[round(spacing(fitted[a],fitted[b]),6)for a,b in combinations(parts,2)]
        assert min(between)>4.
        doc=dict(code=CODE,file=target.name,source=base,authors=authors,sha256=digest(tmp),
                 items=rows,neighboursMM=between,evidence=survey,prior=len(LOCAL))
        assert writers()==authors and sources(root)==base
        if not trial:
            tmp.rename(target)
            try:
                verify(doc,root)
                save(report,doc)
            except BaseException:
                if not report.exists()and digest(target)==doc['sha256']:target.rename(tmp)
                raise
        return doc
    finally:
        if tmp.is_file()and not tmp.is_symlink()and tmp.resolve().parent==root:tmp.unlink()


if __name__=='__main__':
    assert __debug__
    note=publish(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),'--trial'in sys.argv)
    print('Vane seats',[(r['id'],r['centreMM'],r['seatMM'])for r in note['items']])
    for name,s in note['evidence'].items():print(name,s['centres'],s['pitch'])
