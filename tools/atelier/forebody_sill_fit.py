"""Tool the two fairings against the real installed shell and return.

Keep the metal clevis and the safety structure as stationary tooling.
The volume between the outer sleeve and the seat is new. McLaren alone
also receives the sunken shoulder lid. The high AMR26 spine is untouched.
"""
from pathlib import Path
import sys,json,traceback
from hashlib import sha256
import numpy as np
from assembly import shared,specific
from forebody_arch import List_TopoDS_Shape,BRepAlgoAPI_Cut,shapes,TopAbs_SOLID,mass
from forebody_hardware import KIT
from forebody_inlay import CUTS,CARS,POCKET,sources,read,digest,save,volume,broad,check,meet,export,reimport
from forebody_cheek import ROWS,SHELL,NAME,saddle,shoulder
from step import build
import forebody_cheek

TOOL=dict(study='Rear Halo saddle',modules={0:'Cover and arrester moulds'})
BASE=Path(__file__).resolve()


def fingerprint(key):
    return dict(tool=digest(BASE),profiles=digest(Path(forebody_cheek.__file__)),
                section=sha256(json.dumps(ROWS[key]).encode('ascii')).hexdigest())


def inputs(folder,key):
    result={}
    for suffix in ('Sockets','Mount')+(('Inlay',)if key=='MCL40'else ()):
        note=folder/'Checks'/(key+'-'+suffix+'.json')
        rec=read(note)
        assert rec['code']==key and rec['file']==key+'-'+suffix+'.step'
        assert digest(folder/rec['file'])==rec['sha256']
        if suffix=='Inlay':assert rec['source']==sources(folder,key)
        result['Checks/'+note.name]=digest(note)
        result[rec['file']]=rec['sha256']
    if key=='MCL40':result['MCL40-Rear.step']=digest(folder/'MCL40-Rear.step')
    return result


def guide(folder,key):
    c=CARS[key]
    parts=shared()+specific(c)
    def bodies(tag,opt):
        d=read(folder/'Checks'/(key+'-'+tag+'.json'))
        q=reimport(folder/d['file'],c,d['items'],**opt)
        return {r['id']:q[r['local']]for r in d['items']}
    mounts=bodies('Mount',KIT)
    rail,=[i for i in mounts if parts[i].name=='Halo']
    walls=bodies('Sockets',POCKET)
    over={i:q for i,q in walls.items()if parts[i].name==SHELL}
    pads=bodies('Inlay',CUTS)if key=='MCL40'else {}
    assert len(over)==2
    ordered=sorted(over,key=lambda i:parts[i].group)
    assert [parts[i].group for i in ordered]==[3,4]
    new={};stock={**over,**pads,**mounts}
    extra=len(parts)+12
    for hand,i in zip((-1,1),ordered):
        j=extra+len(new)
        assert broad(over[i])[:,1].mean()*hand<0
        nearby=[k for k,q in mounts.items()if k!=rail and broad(q)[:,1].mean()*hand<0]
        close=[k for k,q in pads.items()if broad(q)[:,1].mean()*hand<0]
        assert len(nearby)==3
        new[j]=dict(row=saddle(key,hand),hand=hand,body=i,rail=rail,
                   adjacent=nearby,lining=close)
    return parts,new,stock


def machine(outer,cutters):
    blanks=List_TopoDS_Shape()
    dies=List_TopoDS_Shape()
    blanks.Append(outer)
    for core in cutters:dies.Append(core)
    op=BRepAlgoAPI_Cut()
    op.SetNonDestructive(True)
    op.SetArguments(blanks);op.SetTools(dies);op.Build()
    assert op.IsDone(),'Saddle cut'
    solids=sorted(shapes(op.Shape(),TopAbs_SOLID),key=mass,reverse=True)
    head,*chips=solids
    check(head)
    scraps=[mass(s)for s in chips]
    # One sub-mm3 chip at each of the two MCL40 collar bores.
    assert sum(scraps)<1.,scraps
    return head,scraps


def rear_tunnels(folder,skin,hand):
    """Use the original mill axes and clearance depths. Neither upper
    fairing nor shoulder may close the shaft tunnel near X=1491 mm."""
    from forebody_machine import axis,unit,tube,cut
    from forebody_rear_package import reimport as installed
    c=CARS['MCL40']
    meta=read(folder/'Checks/MCL40-Rear.json')
    track=folder/'MCL40-Rear.step'
    assert meta['file']==track.name and digest(track)==meta['sha256']
    assert hand in (-1,1)and skin.group==(3 if hand==-1 else 4)
    rods=installed(track,c,meta['items'])
    selected={r['id']:rods[r['local']] for r in meta['items']
              if r['sg']==hand and r['role']<12}
    assert len(selected)==12
    p,q=axis(c,hand)
    u=unit(q-p)
    seat=np.array([1491.,417.,hand*78.])
    blank=build(skin,0.)
    v=volume(blank)
    shell=cut(blank,tube(seat+unit(seat-p)*15.,p+unit(p-seat)*23.,23.2),'link pocket')
    shell=cut(shell,tube(p-u*19.,p+u*330.,24.0),'shaft pocket')
    assert volume(shell)<v
    print('Reinstated rear bores',hand,v-volume(shell),'mm3',flush=True)
    return shell,selected


def tools(folder,key):
    bodies,layout,stock=guide(folder,key)
    items={}
    made={}
    plans={};chips={}
    shift=len(shared())
    for j,job in layout.items():
        i=job['body']
        h=job['rail']
        adjacent=job['adjacent']
        bulk=stock[i]
        if key=='MCL40':
            skin=shoulder(bodies[i])
            bulk,rods=rear_tunnels(folder,skin,job['hand'])
            assert not set(stock)&set(rods)
            stock.update(rods)
            check(bulk)
            finished,chips[i]=machine(bulk,[stock[t]for t in [h]+adjacent])
            assert .95<volume(finished)/volume(stock[i])<1.
            made[i-shift]=finished;items[i-shift]=skin
            plans[i]=[h]+adjacent+job['lining']+list(rods)
        panel=job['row']
        raw=build(panel,0.)
        check(raw)
        fitted,chips[j]=machine(raw,[bulk,stock[h]])
        assert .095<volume(fitted)/volume(raw)<.96
        made[j-shift]=fitted;items[j-shift]=panel
        plans[j]=[i,h]+adjacent
        print('Skinned',key,i,j,round(volume(fitted),3),flush=True)
    bundle=dict(work=made,parts=items,modes={k:(0,0)for k in made},original=len(bodies)-shift+12)
    return bundle,stock,plans,chips


def verify(row,key,folder):
    current=fingerprint(key)
    # The periodic-lip revision only affects the MCL40 shoulder. The
    # untouched nine fairings still use their exact original guide hashes.
    prior=dict(current,tool='0975686bdbb11e058d04b66403d433e1d59f20388b9fc606ba7c7edd1e288a71',
               profiles='a103770f4abeaf8f54e74a1d572936c5a70eb5707063260782af4e008bb9d53d')
    assert row['code']==key and (row['authors']==current or (key!='MCL40'and row['authors']==prior))
    assert row['file']==key+'-Sill.step'and row['source']==inputs(folder,key)
    assert digest(folder/row['file'])==row['sha256']
    assert len(row['items'])==(4 if key=='MCL40'else 2)
    assert {r['part']for r in row['items']}==({SHELL,NAME} if key=='MCL40'else {NAME})
    assert row['pairs']==(48 if key=='MCL40'else 10)and row['maxIntersection']<=.001


def issue(folder,key,trial=False):
    asset=folder/(key+'-Sill.step')
    stamp=folder/'Checks'/(key+'-Sill.json')
    staged=asset.with_suffix('.pending')
    assert not staged.exists()and not any(p.is_symlink()for p in (asset,stamp,staged))
    if stamp.exists()or asset.exists():
        row=read(stamp)
        verify(row,key,folder)
        print('Current',key,flush=True)
        return row
    data=inputs(folder,key)
    who=fingerprint(key)
    record,stock,plans,chips=tools(folder,key)
    try:
        rows=export(staged,CARS[key],record,**TOOL)
        solid=reimport(staged,CARS[key],rows,**TOOL)
        assembled=dict(stock)
        for r in rows:
            s=assembled[r['id']]=solid[r['local']]
            check(s)
            assert (r['part']==SHELL)==r['replace']
        for r in rows:
            i=r['id']
            r['offcuts']=chips[i]
            matches={}
            for j in plans[i]:
                print('Sill contact',key,i,j,flush=True)
                overlap=meet(assembled[j],assembled[i])
                assert overlap<=.001,(key,i,j,overlap)
                matches[str(j)]=overlap
            r['after']=matches
        row=dict(code=key,sha256=digest(staged),file=asset.name,authors=who,source=data,items=rows,
                 pairs=sum(len(r['after'])for r in rows),
                 maxIntersection=max(max(r['after'].values())for r in rows))
        assert data==inputs(folder,key)and fingerprint(key)==who
        if not trial:
            assert not asset.exists()and not stamp.exists()
            staged.rename(asset)
            try:
                verify(row,key,folder)
                save(stamp,row)
            except BaseException:
                if not stamp.exists()and digest(asset)==row['sha256']:asset.rename(staged)
                raise
        print('Verified',key,len(rows),row['pairs'],row['maxIntersection'],flush=True)
        return row
    finally:
        if staged.is_file()and not staged.is_symlink()and staged.resolve().parent==folder:staged.unlink()


if __name__=='__main__':
    root=Path(sys.argv[1]).resolve()
    assert __debug__ and root.name=='Forebody'
    failed=[]
    for key in sys.argv[2:]:
        if key not in ROWS:continue
        try:issue(root,key,'--trial'in sys.argv)
        except Exception:
            traceback.print_exc()
            failed.append(key)
    if failed:raise ValueError(('Unavailable',failed))
