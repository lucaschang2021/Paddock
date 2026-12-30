"""Transfer the measured bellmouth by matched corners and two STEP-derived blades.

The race assembly edits the original. The wider test assembly is defined as
a change to that race assembly so that it can also be removed independently.
"""
from pathlib import Path
import json
import sys
import numpy as np

from forebody_wall_fit import setup,read,digest
from forebody_vf_throat import CODE,IDS,LIP,arch
from forebody_throat_fit import TYPES,KIT,verify
from forebody_wall_packet import archive,gypsum


def paint(base,after):
    assert base.keys()==after.keys()
    delta={}
    for key,(p,f) in base.items():
        q,g=after[key]
        assert np.array_equal(f,g) and p.shape==q.shape
        indices=np.flatnonzero((p!=q).any(axis=1)).astype('i')
        if not len(indices):
            continue
        assert key in ('5-paint','5-8')
        parts=dict(dims=np.asarray([len(p),len(f)],'i'),ids=indices,old=p[indices,:3],new=q[indices,:3],
                   prior=p[indices,3:6],normal=q[indices,3:6])
        delta.update({key+'_'+name:value for name,value in parts.items()})
    assert len(delta)==12
    return delta


def run(root):
    setup(root)
    from forebody_machine import CARS,specific
    from forebody_front_package import panels
    from forebody_rear_package import reimport
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    car=CARS[CODE]
    parts=specific(car)
    old=parts
    state=panels(car,old)
    for wide,tag in enumerate(TYPES):
        key=CODE+'-'+tag
        path=root/'Checks'/(key+'.json')
        rec=read(path)
        verify(root,rec)
        now=parts.copy()
        now[LIP]=arch(parts[LIP],bool(wide))
        main=rec['items'][0]
        assert stamp(parts[LIP])==main['parent'] and stamp(now[LIP])==main['net']
        updated=panels(car,now)
        data=paint(state,updated)
        data.update(gypsum(car,old,now,[LIP]))
        assert abs(data['210_now_V']/main['volume']-1.)<.004
        shapes=reimport(root/rec['file'],car,rec['items'],**KIT)
        for row in rec['items'][1:]:
            info,(v,f,n,_)=finish(shapes[row['local']],False)
            assert info['triangles']==row['body']['triangles'] and info['origin']==row['body']['origin']
            assert info['fallbackCount']==0 and abs(info['exact']/row['volume']-1.)<.000002
            data.update({str(row['id'])+t:a for t,a in zip('vfn',(v,f,n),strict=True)})
        provenance=dict(creator=digest(Path(__file__)),source=rec['sha256'],checks=digest(path),
                        parent=stamp(old[LIP]),net=stamp(now[LIP]),code=CODE,tag=tag)
        data['stamp']=np.frombuffer(json.dumps(provenance).encode('ascii'),dtype='u1')
        dest=root/(key+'Patch.npz')
        archive(dest,data,False)
        print(key,'vertices',len(data['5-paint_ids']),len(data['5-8_ids']),
              'patch',dest.stat().st_size,digest(dest)[:16],flush=True)
        old,state=now,updated


if __name__=='__main__':
    assert __debug__ and len(sys.argv)==2
    run(Path(sys.argv[1]).resolve())
