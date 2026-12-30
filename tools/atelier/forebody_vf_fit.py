"""A reversible cut of the two VF-26 collars, installed under the original IDs."""
from pathlib import Path
import sys
import numpy as np

import forebody_vf_return as front
from forebody_cowl import entry, NAME
from forebody_cowl_fit import (inputs, verify as verify_original, spacing, build, check,
                               read, digest, save, export, reimport, fingerprint, LENS)

CODE = front.CODE
TOOL = dict(study='VF front post', modules={0:'Right and left post bases'})


def authors():
    return {p.name:digest(p) for p in (Path(__file__),Path(front.__file__))}


def original(root):
    path=root/'Checks'/(CODE+'-Cowl.json')
    rec=read(path)
    verify_original(rec,CODE,root)
    return rec,{rec['file']:rec['sha256'],'Checks/'+path.name:digest(path)}


def verify(rec,root):
    before,refs=original(root)
    assert rec['authors']==authors() and rec['source']==refs
    assert rec['file']==CODE+'-Apron.step' and rec['sha256']==digest(root/rec['file'])
    assert rec['code']==CODE and rec['resin']==list(front.RESIN) and rec['spec']==list(front.SPEC)
    assert len(rec['items'])==2 and rec['pairs']==12
    for a,b in zip(before['items'],rec['items'],strict=True):
        assert a['net']==b['parent']!=b['net']
        assert all(a[k]==b[k] for k in ('id','local','title','part','group','material'))
        assert set(a['spacingMM'])==set(b['spacingMM']) and min(b['spacingMM'].values())>.04
        assert b['sightMM']>3. and .40<b['spacingMM']['0']<.85
        assert .06<b['volume']/a['volume']<.16


def issue(root):
    target=root/(CODE+'-Apron.step')
    note=root/'Checks'/(target.stem+'.json')
    temp=target.with_suffix('.pending.step')
    assert not temp.exists() and all(p.resolve()==p and not p.is_symlink() for p in (target,note,temp))
    if target.exists() or note.exists():
        verify(read(note),root)
        return
    recipe=authors()
    prev,sources=original(root)
    c,parts,base=entry(CODE)
    stock={}
    inputs(root,CODE,stock)
    j,=[i for i,p in enumerate(parts) if p.name==LENS]
    stock[j]=build(parts[j],0.)
    assert len(stock)==6
    window=np.max(np.abs(parts[j].data[0][:,:,2]))
    indices=[r['local'] for r in prev['items']]
    assert indices==[1090,1091]
    members=dict(zip(indices,front.pair(parts),strict=True))
    bodies={i:build(p,0.) for i,p in members.items()}
    for shape in bodies.values():
        check(shape)
    job=dict(work=bodies,parts=members,modes={j:(0,0) for j in members},original=min(indices))
    try:
        rows=export(temp,c,job,**TOOL)
        finished=reimport(temp,c,rows,**TOOL)
        for old,new,piece in zip(prev['items'],rows,base,strict=True):
            assert old['net']==fingerprint(piece.data[0])
            i=new['local']
            net=members[i].data[0]
            check(finished[i])
            gaps={str(j):round(float(spacing(finished[i],s)),6) for j,s in stock.items()}
            new.update(spacingMM=gaps,sightMM=round(float(np.min(abs(net[:,:,2]))-window),5),
                       net=fingerprint(net),parent=old['net'])
        assert spacing(*finished.values())>50
        assert abs(rows[0]['volume']/rows[1]['volume']-1.)<.00001
        rec=dict(code=CODE,file=target.name,sha256=digest(temp),items=rows,pairs=12,
                 authors=recipe,source=sources,spec=list(front.SPEC),resin=list(front.RESIN))
        assert recipe==authors() and not target.exists() and not note.exists()
        temp.rename(target)
        try:
            verify(rec,root)
            save(note,rec)
        except BaseException:
            if not note.exists() and digest(target)==rec['sha256']:
                target.rename(temp)
            raise
        print('Refitted',[(i['id'],i['spacingMM']['0'],i['sightMM']) for i in rows],flush=True)
    finally:
        if temp.is_file() and not temp.is_symlink() and temp.resolve().parent==root:
            temp.unlink()


if __name__=='__main__':
    directory=Path(sys.argv[1]).resolve()
    assert __debug__ and directory.name=='Forebody'
    issue(directory)
