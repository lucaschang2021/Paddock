"""Reversible mesh deltas and exactly machined display inserts for the four intakes."""
from pathlib import Path
import sys
import numpy as np
from forebody_wall_fit import setup, read, digest
from forebody_opening import MODELS, ids, apply
from forebody_opening_fit import KIT, TAG, verify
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
        assert name.startswith('5-')
        block = dict(ids=ids, old=v[ids,:3], new=p[ids,:3], prior=v[ids,3:6], normal=p[ids,3:6],
                     dims=np.array([len(v),len(f)],'i'))
        if len(corners):
            block.update(corners=corners,oldCorner=f.ravel()[corners],newCorner=t.ravel()[corners])
        print('Paint',name,len(ids),len(corners),flush=True)
        fields.update({name+'_'+k:x for k,x in block.items()})
    assert '5-paint_ids' in fields
    return fields



def run(root,work,code):
    from forebody_machine import CARS,specific
    from forebody_rear_package import reimport
    from forebody_service_packet import finish
    from forebody_tcam import stamp
    from forebody_joint_plate import write_json
    car=CARS[code]
    name=code+'-'+TAG
    keys=ids(code)
    old=specific(car)
    new=apply(car,old)
    note=root/'Checks'/(name+'.json')
    doc=verify(root,read(note))
    assert doc['code']==code
    cover=paint(car,old,new)
    values=gypsum(car,old,new,keys)
    solids=reimport(root/doc['file'],car,doc['items'],**KIT)
    clay={}
    for row in doc['items']:
        i=row['local']
        lip=i==keys[0]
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
        tag=str(i)+'_now_'
        if lip:
            points,f,ns,mat=divide(car,new[i],points,f,ns)
        else:
            mat=np.ones(len(f),'u1')
        assert len(f)==len(mat) and mat.sum()>100
        for suffix,array in zip('PFNSMV',(points,f.ravel(),ns,np.full(len(f),3,'i'),mat,info['mesh']),strict=True):
            values[tag+suffix]=np.asarray(array)
        clay[str(i)]=dict(faces=len(f),vertices=len(points),carbon=int(mat.sum()),error=info['error'])
    cloth=root/(name+'Patch.npz')
    blank=work/'profile'/(name+'Clay.npz')
    archive(cloth,cover,False)
    archive(blank,values,True)
    record=dict(code=code,source=doc['sha256'],checks=digest(note),patch=digest(cloth),white=digest(blank),
                clay=clay,authors={k:digest(Path(__file__).with_name(k))for k in (
                    'forebody_opening_packet.py','forebody_wall_packet.py','forebody_lining.py')})
    out=work/'checks'/(name+'Packet.json')
    if out.exists():
        assert read(out)==record
    else:
        write_json(out,record)
    print(name,clay,flush=True)


if __name__=='__main__':
    root,work=(Path(p).resolve()for p in sys.argv[1:3])
    setup(root)
    assert sys.argv[3:]
    for code in sys.argv[3:]:
        assert code in MODELS
        run(root,work,code)
