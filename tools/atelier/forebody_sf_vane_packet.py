"""Leave the SF-26 painted throat unchanged. Swap its two milled seats in clay."""
from pathlib import Path
import sys

import numpy as np
from forebody_wall_fit import setup,read,digest
from forebody_sf_arch import apply as arch
from forebody_sf_vanes import apply,CODE,LIP,IDS
from forebody_sf_vane_fit import NAME,KIT,PRIOR,verify
from forebody_sf_fit import KIT as PREVIOUS
from forebody_wall_packet import archive,gypsum
from forebody_lining import divide


def paint(car, old, new):
    from forebody_front_package import panels
    a, b = panels(car,old), panels(car,new)
    assert a.keys() == b.keys()
    fields = {}
    for name, (v,f) in a.items():
        p,t = b[name]
        assert v.shape == p.shape and f.shape == t.shape, name
        ids = np.flatnonzero(np.any(v != p,axis=1)).astype('i')
        corners = np.flatnonzero(f.ravel()!=t.ravel()).astype('i')
        if not len(ids):
            assert not len(corners)
            continue
        assert name=='5-0'
        block = dict(ids=ids, old=v[ids,:3], new=p[ids,:3], prior=v[ids,3:6], normal=p[ids,3:6],
                     dims=np.array([len(v),len(f)],'i'))
        if len(corners):
            block.update(corners=corners,oldCorner=f.ravel()[corners],newCorner=t.ravel()[corners])
        print('Paint',name,len(ids),len(corners),flush=True)
        fields.update({name+'_'+k:x for k,x in block.items()})
    assert '5-0_ids' in fields
    return fields


def run(root,work):
    setup(root)
    from forebody_machine import CARS,specific
    from forebody_rear_package import reimport
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    from forebody_joint_plate import write_json
    car=CARS[CODE]
    old=arch(car,specific(car))
    new=apply(car,old)
    note=root/'Checks'/(NAME+'.json')
    previous=read(root/PRIOR)
    doc=verify(root,read(note))
    cover=paint(car,old,new)
    values=gypsum(car,old,new,IDS)
    clay={}
    for stage,rec,kit in [('before',previous,PREVIOUS),('now',doc,KIT)]:
        solids=reimport(root/rec['file'],car,rec['items'],**kit)
        for row in rec['items']:
            i=row['local']
            lip=i==LIP
            if stage=='now':
                assert stamp(old[i])==row['parent'] and stamp(new[i])==row['net']
            info,(v,f,n,_)=finish(solids[i],lip)
            assert info['triangles']==row['body']['triangles']
            assert not info['fallbackCount'] and abs(info['exact']/row['volume']-1.)<2.e-6
            ns=n.astype('d').reshape(-1,3)/32767.
            ns/=np.linalg.norm(ns,axis=1,keepdims=True)
            xyz=v.astype('d')+np.array(info['origin'])
            xyz[:,0]-=car.front
            assert xyz[:,2].min()>820. and xyz[:,2].max()<1000.
            points=xyz*.001
            prefix=f'{i}_{stage}_'
            if lip:
                points,f,ns,mat=divide(car,new[i],points,f,ns)
            else:
                level,=np.unique(values[prefix+'M'])
                mat=np.full(len(f),level,'u1')
            assert len(f)==len(mat)
            for suffix,array in zip('PFNSMV',(points,f.ravel(),ns,np.full(len(f),3,'i'),mat,info['mesh']),strict=True):
                values[prefix+suffix]=np.asarray(array)
            if stage=='now':
                clay[str(i)]=dict(faces=len(f),vertices=len(points),carbon=int(mat.sum()),error=info['error'])
    patch=root/(NAME+'Patch.npz')
    blank=work/'profile'/(NAME+'Clay.npz')
    archive(patch,cover,False)
    archive(blank,values,True)
    doc=dict(code=CODE,source=doc['sha256'],checks=digest(note),patch=digest(patch),white=digest(blank),
             clay=clay,authors={k:digest(Path(__file__).with_name(k)) for k in (
                 'forebody_sf_vane_packet.py','forebody_wall_packet.py','forebody_lining.py')})
    out=work/'checks'/(NAME+'Packet.json')
    if out.exists():
        assert read(out)==doc
    else:
        write_json(out,doc)
    print(NAME,clay,flush=True)


if __name__=='__main__':
    run(*(Path(p).resolve() for p in sys.argv[1:]))
