"""Only the two support webs change. Preserve wing tips, film, and the slot mouth."""
from pathlib import Path
import sys
import numpy as np

from forebody_wall_fit import setup,read,digest
from forebody_arch import save
from forebody_wall_packet import archive,gypsum
from forebody_vcarb_arch import CODE,LEGS,installed,identity
from forebody_vcarb_fit import verify


def run(root,work):
    from forebody_cowl import entry
    from forebody_front_package import panels
    rec=root/'Checks/VCARB-03-Struts.json'
    doc=read(rec)
    verify(root,doc)
    car,old,_=entry(CODE)
    new=installed(car,old)
    for row in doc['items']:
        i=row['local']
        assert identity(old[i])==row['parent'] and identity(new[i])==row['net']
    prior,after=panels(car,old),panels(car,new)
    assert prior.keys()==after.keys()
    for key,(p,f) in prior.items():
        q,g=after[key]
        assert np.array_equal(f,g)
        if key!='1-0':
            assert np.array_equal(p,q),key
    p,f=prior['1-0']
    q,_=after['1-0']
    ids=np.flatnonzero((p!=q).any(axis=1)).astype('i')
    assert len(ids)==784 and np.array_equal(p[:,6:],q[:,6:])
    a,b,c=q[f,:3].astype('d').transpose(1,0,2)
    n=q[f,3:6].astype('d').mean(axis=1)
    assert np.min((np.cross(b-a,c-a)*n).sum(1))>0.
    cols=dict(dims=np.array([len(p),len(f)],'i'),ids=ids,old=p[ids,:3],new=q[ids,:3],
              prior=p[ids,3:6],normal=q[ids,3:6])
    # Use four samples per original interval in each parameter in
    # the inspectable clay library. No subdivision of the painted die.
    from dataclasses import replace
    detail=list(new)
    for i in LEGS:
        net,axial,around=new[i].data
        detail[i]=replace(new[i],data=(net,4*axial,4*around))
    white=gypsum(car,old,detail,LEGS)
    drift=[]
    for row in doc['items']:
        v=float(white[str(row['local'])+'_now_V'])
        drift.append(abs(v/row['volume']-1.))
        assert drift[-1]<.002,(row['local'],v,row['volume'])
    print('Dense clay drift',max(drift),flush=True)
    patch=root/'VCARB-03-StrutsPatch.npz'
    clay=work/'profile/VCARB-03-StrutsClay.npz'
    archive(patch,{'1-0_'+k:v for k,v in cols.items()},False)
    archive(clay,white,True)
    plan=dict(code=CODE,source=doc['sha256'],checks=digest(rec),patch=digest(patch),
              white=digest(clay),volumeDrift=max(drift),registered=doc['photo'],authors={Path(__file__).name:digest(Path(__file__))})
    target=work/'checks/VCARB-03-StrutsPacket.json'
    if target.exists():
        assert plan==read(target)
    else:
        save(target,plan)
    print('Pylon vertices',len(ids),plan['patch'][:16],flush=True)


if __name__=='__main__':
    setup(Path(sys.argv[1]))
    run(*(Path(s).resolve() for s in sys.argv[1:]))
