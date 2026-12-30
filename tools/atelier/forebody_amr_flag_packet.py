"""Rebuild the two hands of the AMR26 hoop assembly on common controls."""
from pathlib import Path
import sys
import numpy as np
from forebody_amr_flag_fit import CODE,IDS,TAG,KIT,verify,apply,setup,read,digest
from forebody_wall_packet import archive,gypsum
from forebody_sf_vane_packet import paint


def run(root,work):
    name=CODE+'-'+TAG
    from forebody_machine import CARS,specific
    from forebody_rear_package import reimport
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    from forebody_joint_plate import write_json
    car=CARS[CODE]
    old=specific(car)
    new=apply(car,old)
    note=root/'Checks'/(name+'.json')
    doc=verify(root,read(note))
    cover=paint(car,old,new)
    values=gypsum(car,old,new,IDS)
    clay={}
    solids=reimport(root/doc['file'],car,doc['items'],**KIT)
    for row in doc['items']:
        i=row['local']
        assert stamp(old[i])==row['parent'] and stamp(new[i])==row['net']
        info,(v,f,n,_)=finish(solids[i],False)
        assert info['triangles']==row['body']['triangles']
        assert not info['fallbackCount'] and abs(info['exact']/row['volume']-1.)<2.e-6
        ns=n.astype('d').reshape(-1,3)/32767.
        ns/=np.linalg.norm(ns,axis=1,keepdims=True)
        xyz=v.astype('d')+np.array(info['origin'])
        xyz[:,0]-=car.front
        assert xyz[:,2].min()>600. and xyz[:,2].max()<1060.
        points=xyz*.001
        prefix=f'{i}_now_'
        level,=np.unique(values[prefix+'M'])
        mat=np.full(len(f),level,'u1')
        for suffix,array in zip('PFNSMV',(points,f.ravel(),ns,np.full(len(f),3,'i'),mat,info['mesh']),strict=True):
            values[prefix+suffix]=np.asarray(array)
        clay[str(i)]=dict(faces=len(f),vertices=len(points),carbon=int(mat.sum()),error=info['error'])
    patch=root/(name+'Patch.npz')
    blank=work/'profile'/(name+'Clay.npz')
    archive(patch,cover,False)
    archive(blank,values,True)
    doc=dict(code=CODE,source=doc['sha256'],checks=digest(note),patch=digest(patch),white=digest(blank),
             clay=clay,authors={k:digest(Path(__file__).with_name(k)) for k in (
                 'forebody_amr_flag_packet.py','forebody_sf_vane_packet.py',
                 'forebody_wall_packet.py','forebody_service_packet.py')})
    out=work/'checks'/(name+'Packet.json')
    if out.exists():
        assert read(out)==doc
    else:
        write_json(out,doc)
    print(name,clay,flush=True)


if __name__=='__main__':
    root,work=(Path(p).resolve()for p in sys.argv[1:3])
    setup(root)
    run(root,work)
