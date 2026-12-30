"""Reopen the W17 insert and register only the four superseded mesh sections."""
from pathlib import Path
import sys, io, json
import numpy as np
from forebody_w17_fit import CODE, LABEL, KIT, read, verify, digest
from forebody_rear_package import CARS, reimport
from forebody_service_packet import finish


def package(root):
    from glb import panels
    from forebody_panels import arrays
    car=CARS[CODE]
    record=root/'Checks'/(LABEL+'.json')
    doc=read(record)
    verify(root,doc)
    shapes=reimport(root/doc['file'],car,doc['items'],**KIT)
    v,f=arrays([q for q in panels(car) if q.group==5])['5-6']
    # Identify from the physical old pair rather than Blender object names.
    mask=(v[:,2]>1.0799)&(v[:,2]<1.104)&(abs(v[:,1])<.017)
    ids=np.flatnonzero(mask)
    assert np.array_equal(ids,np.arange(832,2368))
    flag=mask[f]
    assert (flag.any(1)==flag.all(1)).all() and flag.all(1).sum()==2544
    probe=np.r_[np.linspace(0,831,15,dtype=int),np.linspace(2368,len(v)-1,8,dtype=int)]
    rule=dict(key='5-6',dims=[len(v),len(f)],start=832,end=2368,count=2544,
              ids=probe.tolist(),xyz=v[probe,:3].tolist())
    data,rows={},[]
    for item in doc['items']:
        q,(p,g,n,_)=finish(shapes[item['local']],False)
        assert q['fallbackCount']==0 and abs(q['exact']/item['volume']-1.)<.0000021
        q.update({k:item[k] for k in ('id','local','part','title','net','replace','group','material')})
        assert 1.079<.001*q['origin'][2]<1.121
        for t,val in zip('vfn',(p,g,n),strict=True):
            data[str(q['id'])+t]=val
        rows.append(q)
    scripts=(Path(__file__),Path(__file__).with_name('forebody_service_packet.py'),
             Path(__file__).with_name('forebody_joint_mesh.py'))
    return dict(code=CODE,source=doc['sha256'],checks=digest(record),jobs=rows,
                rule=rule,authors={q.name:digest(q)for q in scripts}),data


if __name__=='__main__':
    assert __debug__ and len(sys.argv)==2
    plan,data=package(Path(sys.argv[1]).resolve())
    buf=io.BytesIO()
    np.savez(buf,manifest=np.frombuffer(json.dumps(plan,allow_nan=False).encode(),dtype='u1'),**data)
    sys.stdout.buffer.write(buf.getvalue())
