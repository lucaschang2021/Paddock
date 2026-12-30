"""Keep the existing SF-26 developed livery. Machine the white display insert from STEP."""
from pathlib import Path
import json
import sys
import numpy as np

from forebody_wall_fit import setup, read, digest
from forebody_sf_arch import CODE,LIP,apply
from forebody_sf_fit import KIT,NAME,verify
from forebody_wall_packet import archive,gypsum
from forebody_throat_packet import paint
from forebody_lining import divide


def run(root,work):
    setup(root)
    from forebody_machine import CARS,specific
    from forebody_front_package import panels
    from forebody_rear_package import reimport
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    from forebody_joint_plate import write_json
    car=CARS[CODE]
    old=specific(car)
    new=apply(car,old)
    note=root/'Checks'/(NAME+'.json')
    doc=verify(root,read(note))
    row,=doc['items']
    assert stamp(old[LIP])==row['parent'] and stamp(new[LIP])==row['net']
    cover=paint(panels(car,old),panels(car,new))
    cloth=root/(NAME+'Patch.npz')
    archive(cloth,cover,False)
    values=gypsum(car,old,new,[LIP])
    solids=reimport(root/doc['file'],car,doc['items'],**KIT)
    info,(v,f,n,_)=finish(solids[LIP],True)
    assert info['triangles']==row['body']['triangles']
    assert not info['fallbackCount'] and abs(info['exact']/row['volume']-1.)<2.e-6
    ns=n.astype('d').reshape(-1,3)/32767.
    ns/=np.linalg.norm(ns,axis=1,keepdims=True)
    xyz=v.astype('d')+np.array(info['origin'])
    xyz[:,0]-=car.front
    assert xyz[:,2].min()>822. and xyz[:,2].max()<991.
    points=xyz*.001
    tag=str(LIP)+'_now_'
    points,f,ns,mat=divide(car,new[LIP],points,f,ns)
    assert len(f)==len(mat) and mat.sum()>100
    for name,array in zip('PFNSMV',(points,f.ravel(),ns,np.full(len(f),3,'i'),mat,info['mesh']),strict=True):
        values[tag+name]=np.asarray(array)
    blank=work/'profile'/(NAME+'Clay.npz')
    archive(blank,values,True)
    record=dict(code=CODE,source=doc['sha256'],checks=digest(note),patch=digest(cloth),white=digest(blank),
                clay=dict(faces=len(f),vertices=len(points),carbon=int(mat.sum()),error=info['error']),
                authors={k:digest(Path(__file__).with_name(k))for k in (
                    'forebody_sf_packet.py','forebody_wall_packet.py','forebody_throat_packet.py','forebody_lining.py')})
    out=work/'checks'/(NAME+'Packet.json')
    if out.exists():
        assert read(out)==record
    else:
        write_json(out,record)
    print(NAME,record['clay'],len(cover['5-paint_ids']),len(cover['5-8_ids']),flush=True)


if __name__=='__main__':
    assert len(sys.argv)==3
    run(*(Path(x).resolve() for x in sys.argv[1:]))
