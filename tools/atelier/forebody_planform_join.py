"""Optional production of complete AP214 assemblies with the exhibition noses.

Use the exact race assembly as the parent. Reopen its product tree, replace
only the named children and repeat the production checks. The race writer,
CAD layers and all parent manifests remain untouched.
"""
import os
import sys
from pathlib import Path

if __name__=='__main__':
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))
import forebody_step_join as join
from forebody_planform_fit import DIES,verify,kit,reimport,contact
from forebody_step_join import digest,read,save


def evidence(root,c):
    current=verify(root,c)
    original=read(root/'Checks'/(c+'-Complete.json'))
    assert original['script']==digest(Path(join.__file__))
    assert all(digest(root/key)==v for key,v in original['source'].items())
    return current,original


def recut_returns(root,c):
    """Keep the outside of each carbon shoe. Bore it to the raised pylon.

    The race cuffs are already hollow in the AP214 parent. Start instead
    from the unchanged outer blanks so both sides of each web still land
    on a continuous face. No changes to the visible mould or wing.
    """
    from forebody_planform_fit import baseline,build,clean
    from forebody_arch import trim,mass
    from forebody_web import LEGS,CUFFS
    _,before,after=baseline(root,c)
    cuts={}
    for leg,shoe in zip(LEGS,CUFFS,strict=True):
        assert after[shoe] is before[shoe] and after[leg] is not before[leg]
        blank=build(before[shoe],0.)
        bore=trim(blank,[build(after[leg],0.)])
        clean(bore)
        assert .07<mass(bore)/mass(blank)<.2
        cuts[shoe]=bore
    return cuts


def assemble(root,c,tmp,design,parent):
    files,parts,targets,cockpit,nose=join.assemble(root,c,tmp)
    car=join.CARS[c]
    assert files==parent['source']
    assert nose['net']==design['parent']
    bodies=reimport(root/design['file'],car,design['items'],**kit(c))
    doc,tree,colours,groups,children=join.open_assembly(tmp,car)
    address={(g,t):node for g,branch in groups.items()for t,node in children(branch).items()}
    order=list(join.identity(parts))
    assert set(order)==set(address) and len(order)==len(address)
    picks=[]
    for r in design['items']:
        i,j=r['id'],r['local']
        assert i==j+683 and i not in picks
        p=parts[i]
        assert (p.name,p.group,p.material)==(r['part'],r['group'],r['material'])
        target=address[order[i]]
        tree.SetShape(target,bodies[j])
        targets[i]=r['volume']
        picks.append(i)
    if c=='A526':
        from forebody_arch import mass
        for j,shape in recut_returns(root,c).items():
            i=683+j
            assert i not in picks and parts[i].name=='Pylon shoe return'
            tree.SetShape(address[order[i]],shape)
            targets[i]=mass(shape)
            picks.append(i)
    files[design['file']]=design['sha256']
    key='Checks/'+c+'-Planform.json'
    files[key]=digest(root/key)
    tree.UpdateAssemblies()
    writer=join.STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    if not writer.Transfer(doc) or writer.Write(str(tmp))!=join.IFSelect_RetDone:
        raise RuntimeError(str(tmp))
    nose.update(net=design['net'],planform=dict(ids=picks,previous=design['parent'],
                poses=design['validation']['travel']['poses'],cuts=len(design['cuts'])))
    return files,parts,targets,cockpit,nose


def complete(root,c,tmp):
    design,parent=evidence(root,c)
    data=assemble(root,c,tmp,design,parent)
    files,parts,targets,cockpit,nose=data
    report=join.validate(c,tmp,files,parts,targets)
    assert parent['solids']==report['solids']
    assert report['width']<=1900 and report['wheelbase']<=3400
    assert report['contact']==parent['contact'] or max(map(abs,report['contact']))<.0001
    # Check the mating faces from a fresh read including parts that did not move.
    bodies=join.labels(tmp,join.CARS[c])
    keys=list(join.identity(parts))
    pair_list=[]
    for r in design['seats']:
        i,j=r['ids']
        check=contact({k:bodies[keys[k+683]] for k in (i,j)},i,j,r['seat'])
        assert abs(check['gap']-r['gap'])<.0001
        pair_list.append(check)
    if c=='A526':
        from forebody_web import LEGS,CUFFS
        for i,j in zip(LEGS,CUFFS,strict=True):
            fit=contact({k:bodies[keys[k+683]] for k in (i,j)},i,j)
            seat=next(r for r in report['webSeats'] if r['pair']==[i,j])
            assert 1.4<seat['shoeToMainMM']<2. and abs(fit['gap']-seat['gap'])<.0001
            pair_list.append(fit)
    report.update(nose=nose,cockpit=cockpit,planformFits=pair_list,
                  parentScript=report['script'],script=digest(Path(__file__)))
    assert all(digest(root/k)==v for k,v in files.items())
    print('Assembly',c,len(parts),report['width'],report['wheelbase'],report['contact'],
          'mating pairs',len(pair_list),flush=True)
    return report


def process(root,exchange,c,active=False):
    if not __debug__ or c not in DIES or root.name!='Forebody':
        raise ValueError(c)
    work=Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'shared'/'exchange'
    assert exchange==work==exchange.resolve() and work.is_dir() and not work.is_symlink()
    tmp=work/'Fitting.pending.step'
    target=work/'Installed.step'
    manifest=work/'Active.json'
    snap=root/'Checks'/(c+'-PlanformComplete.json')
    assert not any(p.is_symlink() for p in (tmp,target,manifest,snap))
    old=digest(target) if target.exists() else None
    prior=digest(manifest) if manifest.exists() else None
    if active:
        if old and (not prior or old!=read(manifest)['sha256']):
            raise ValueError('检测到人工修改的整车，请先保存该文件。')
        proof=read(snap)
        assert proof['script']==digest(Path(__file__))
        assert all(digest(root/k)==v for k,v in proof['source'].items())
        if old and read(manifest).get('script')==proof['script'] and read(manifest)['source']==proof['source']:
            return read(manifest)
    with tmp.open('xb'):pass
    try:
        report=complete(root,c,tmp)
        if active:
            assert all(report[k]==proof[k]for k in ('source','width','wheelbase','solids','script'))
            assert not any(p.is_symlink()for p in (target,manifest))
            assert (digest(target) if target.exists() else None)==old
            assert (digest(manifest) if manifest.exists() else None)==prior
            assert not manifest.with_suffix('.pending').exists()
            tmp.replace(target)
            save(manifest,report)
        elif not snap.exists():
            save(snap,report)
        else:
            before=read(snap)
            assert all(report[k]==before[k]for k in ('source','width','wheelbase','solids','script'))
        return report
    finally:
        if tmp.is_file() and not tmp.is_symlink():
            tmp.unlink()


if __name__=='__main__':
    assert __debug__ and sys.argv[2]=='audit'
    directory=Path(os.environ['ATELIER_WORK_ROOT'])/'shared'/'exchange'
    for tag in sys.argv[3:]:
        process(Path(sys.argv[1]).resolve(),directory,tag)
