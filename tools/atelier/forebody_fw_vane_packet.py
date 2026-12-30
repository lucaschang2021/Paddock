"""Publish the FW48 tandem foils and replace the four pockets on the clay intake."""
from pathlib import Path
import sys
import numpy as np
from forebody_wall_fit import setup,read,digest
from forebody_opening import apply as arch
from forebody_fw_vanes import apply,CODE,LIP,IDS
from forebody_fw_vane_fit import NAME,KIT,PRIOR,verify
from forebody_opening_fit import KIT as PREVIOUS
from forebody_wall_packet import archive,gypsum
from forebody_lining import divide
from forebody_sf_vane_packet import paint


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
            if i not in IDS:
                assert stage=='before' and i in (238,239,240)
                continue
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
            assert xyz[:,2].min()>600. and xyz[:,2].max()<1040.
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
                 'forebody_fw_vane_packet.py','forebody_sf_vane_packet.py','forebody_wall_packet.py','forebody_lining.py')})
    out=work/'checks'/(NAME+'Packet.json')
    if out.exists():
        assert read(out)==doc
    else:
        write_json(out,doc)
    print(NAME,clay,flush=True)


if __name__=='__main__':
    run(*(Path(p).resolve() for p in sys.argv[1:]))
