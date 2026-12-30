"""Reversible AP214 return lips. Re-measure open rays after STEP round-trip."""
from pathlib import Path
import sys
import numpy as np

from forebody_cowl import entry
from forebody_cowl_fit import build, check, read, digest, save, export, reimport, fingerprint
import forebody_inlet as lip

CODE = lip.CODE
TOOL = dict(study='VF-26 radiator returns', modules={0:'Left and right shoulders'})


def authors():
    return {p.name:digest(p) for p in (Path(__file__),Path(lip.__file__))}


def verify(rec, root):
    assert rec['authors']==authors() and rec['source']==digest(root/(CODE+'.step'))
    assert rec['file']==CODE+'-Inlet.step' and rec['sha256']==digest(root/rec['file'])
    assert rec['code']==CODE and rec['profile']==list(lip.PROFILE)
    assert [r['local'] for r in rec['items']]==list(lip.IDS)
    assert len(rec['contacts'])==86 and min(rec['pairs'])>=280
    for row in rec['items']:
        assert row['part']==lip.SHELL and row['replace'] and row['net']!=row['parent']
        assert row['id']==row['local']+683 and row['group'] in (3,4)
        assert row['mesh']['mobileFaces']==16844 and row['guardShiftMM']==0
        a,b=row['before'],row['after']
        assert b['wallProbes']==720 and b['leastSeparationMm']>=7.
        assert a['coreProjectionMm2']==b['coreProjectionMm2']
        assert a['lipProjectionMm2']<b['lipProjectionMm2']<1.08*a['lipProjectionMm2']
        assert max(abs(x-y) for x,y in zip(b['lipToCoreMm'],row['axialMM'],strict=True))<=.005


def issue(root):
    from forebody_checks import static_pairs, mesh_verify, validate_solid
    from forebody_wall_fit import setup
    from geometry import sample
    import track_radiators_check as rc
    setup(root)
    target=root/(CODE+'-Inlet.step')
    note=root/'Checks'/(target.stem+'.json')
    temp=target.with_suffix('.pending.step')
    assert not temp.exists() and all(p.resolve()==p and not p.is_symlink() for p in (target,note,temp))
    if target.exists() or note.exists():
        verify(read(note),root)
        return
    recipe=authors()
    source=digest(root/(CODE+'.step'))
    c,parts,_=entry(CODE)
    revised=lip.apply(parts)
    (a,n),(b,m)=[static_pairs(c,p,lip.IDS) for p in (parts,revised)]
    print('Contacts',len(a),len(b),n,m,sorted(a^b),flush=True)
    assert a==b
    pieces={i:revised[i] for i in lip.IDS}
    bodies={i:build(p,0.) for i,p in pieces.items()}
    job=dict(work=bodies,parts=pieces,modes={i:(0,0) for i in pieces},original=len(parts))
    try:
        rows=export(temp,c,job,**TOOL)
        finished=reimport(temp,c,rows,**TOOL)
        for row in rows:
            i=row['local']
            old,new=parts[i],revised[i]
            check(finished[i])
            validate_solid(c,new)
            vanes=[p for p in parts if p.group==new.group and p.name==rc.BLADES]
            P,Q=sample(old)[0],sample(new)[0]
            assert np.array_equal(P[45:],Q[45:])
            row.update(net=fingerprint(new.data[0]),parent=fingerprint(old.data[0]),
                       mesh=mesh_verify(new),guardShiftMM=float(np.max(abs(P-Q)[31:,[10,14,18,22,26]])),
                       axialMM=rc.axial(finished[i],new),before=rc.passage(c,old,P,vanes),
                       after=rc.passage(c,new,Q,vanes))
            print(row['id'],row['after'],row['guardShiftMM'],flush=True)
        rec=dict(code=CODE,file=target.name,sha256=digest(temp),items=rows,pairs=[n,m],
                 contacts=sorted(a),authors=recipe,source=source,profile=list(lip.PROFILE))
        assert recipe==authors() and not target.exists() and not note.exists()
        temp.rename(target)
        try:
            verify(rec,root)
            save(note,rec)
        except BaseException:
            if not note.exists() and digest(target)==rec['sha256']:
                target.rename(temp)
            raise
    finally:
        if temp.is_file() and not temp.is_symlink() and temp.resolve().parent==root:
            temp.unlink()


if __name__=='__main__':
    directory=Path(sys.argv[1]).resolve()
    assert __debug__ and directory.name=='Forebody'
    issue(directory)
