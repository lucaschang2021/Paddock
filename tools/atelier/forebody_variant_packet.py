"""Retain panel UVs and slot assignments. Derive white inserts from STEP."""
from pathlib import Path
import sys

import numpy as np
from forebody_variant_fit import TAGS,KEYS,PRIOR,KIT,verify,models,setup,read,digest
from forebody_wall_packet import archive,gypsum
from forebody_lining import divide

def run(root,work,code):
    keys=KEYS[code]
    name=code+'-'+TAGS[code]
    if code=='SF-26':
        from forebody_sf_vane_packet import paint
        from forebody_sf_vane_fit import KIT as previous_kit
    else:
        from forebody_opening_packet import paint
        from forebody_opening_fit import KIT as previous_kit
    from forebody_machine import CARS,specific
    from forebody_rear_package import reimport
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    from forebody_joint_plate import write_json
    car=CARS[code]
    old,new=models(car,specific(car))
    note=root/'Checks'/(name+'.json')
    previous=read(root/PRIOR[code])
    doc=verify(root,read(note))
    cover=paint(car,old,new)
    values=gypsum(car,old,new,keys)
    clay={}
    for stage,rec,kit in [('before',previous,previous_kit),('now',doc,KIT)]:
        solids=reimport(root/rec['file'],car,rec['items'],**kit)
        for row in rec['items']:
            i=row['local']
            if i not in keys:
                continue
            lip=i==keys[0]
            if stage=='now':
                assert stamp(old[i])==row['parent'] and stamp(new[i])==row['net']
            info,(v,f,n,_)=finish(solids[i],lip)
            assert info['triangles']==row['body']['triangles']
            assert not info['fallbackCount'] and abs(info['exact']/row['volume']-1.)<2.e-6
            ns=n.astype('d').reshape(-1,3)/32767.
            ns/=np.linalg.norm(ns,axis=1,keepdims=True)
            xyz=v.astype('d')+np.array(info['origin'])
            xyz[:,0]-=car.front
            assert xyz[:,2].min()>600. and xyz[:,2].max()<1060.
            points=xyz*.001
            prefix=f'{i}_{stage}_'
            if lip:
                points,f,ns,mat=divide(car,new[i] if stage=='now' else old[i],points,f,ns)
            elif code=='VCARB-03':
                mat=np.ones(len(f),'u1')
            else:
                level,=np.unique(values[prefix+'M'])
                mat=np.full(len(f),level,'u1')
            assert len(f)==len(mat)
            for suffix,array in zip('PFNSMV',(points,f.ravel(),ns,np.full(len(f),3,'i'),mat,info['mesh']),strict=True):
                values[prefix+suffix]=np.asarray(array)
            if stage=='now':
                clay[str(i)]=dict(faces=len(f),vertices=len(points),carbon=int(mat.sum()),error=info['error'])
    patch=root/(name+'Patch.npz')
    blank=work/'profile'/(name+'Clay.npz')
    archive(patch,cover,False)
    archive(blank,values,True)
    doc=dict(code=code,source=doc['sha256'],checks=digest(note),patch=digest(patch),white=digest(blank),
             clay=clay,authors={k:digest(Path(__file__).with_name(k)) for k in (
                 'forebody_variant_packet.py','forebody_sf_vane_packet.py' if code=='SF-26' else
                 'forebody_opening_packet.py','forebody_wall_packet.py','forebody_lining.py')})
    out=work/'checks'/(name+'Packet.json')
    if out.exists():
        assert read(out)==doc
    else:
        write_json(out,doc)
    print(name,clay,flush=True)


if __name__=='__main__':
    root,work=(Path(p).resolve()for p in sys.argv[1:3])
    setup(root)
    assert sys.argv[3:]
    for code in sys.argv[3:]:
        assert code in TAGS
        run(root,work,code)
