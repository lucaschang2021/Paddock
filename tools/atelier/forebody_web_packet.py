"""A526 Web panel deltas. Derive both versions from the signed STEP cuts."""
from pathlib import Path
import sys
import numpy as np

from forebody_arch import save
from forebody_wall_packet import archive, gypsum
from forebody_wall_fit import setup, digest, read
from forebody_chin import apply as chin
from forebody_web import apply, CODE, LEGS, IDS
from forebody_rear_package import reimport

HERE = Path(__file__).resolve().parent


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
        assert name=='1-0'
        block = dict(ids=ids, old=v[ids,:3], new=p[ids,:3], prior=v[ids,3:6], normal=p[ids,3:6],
                     dims=np.array([len(v),len(f)],'i'))
        if len(corners):
            block.update(corners=corners,oldCorner=f.ravel()[corners],newCorner=t.ravel()[corners])
        print('Paint',name,len(ids),len(corners),flush=True)
        fields.update({name+'_'+k:x for k,x in block.items()})
    assert '1-0_ids' in fields
    return fields


def clay(car,old,new,root,record,prior):
    from forebody_web_fit import KIT,PRIOR
    from forebody_service_packet import finish
    data=gypsum(car,old,new,IDS)
    registry={}
    # The previous pylons in the ceramic scene already had their top
    # seats cut against the nose. Recreate that exact prior mesh too.
    for stage,report,kit in [('before',prior,PRIOR),('now',record,KIT)]:
        solids=reimport(root/report['file'],car,report['items'],**kit)
        for row in report['items']:
            i=row['local']
            if i not in IDS:
                continue
            tag=f'{i}_{stage}_'
            result,(v,f,n,_)=finish(solids[i],i in LEGS)
            assert not result['fallbackCount'] and abs(result['exact']/row['volume']-1.)<2.e-6
            ns=n.astype('d').reshape(-1,3)/32767.
            ns/=np.linalg.norm(ns,axis=1,keepdims=True)
            levels=np.unique(data[tag+'M'])
            assert len(levels)==1
            points=v.astype('d')+np.array(result['origin'])
            points[:,0]-=car.front
            assert points[:,2].min()>75.
            for k,array in zip('PFNSMV',(points*.001,f.ravel(),ns,np.full(len(f),3,'i'),
                                        np.full(len(f),levels[0]),result['mesh']),strict=True):
                data[tag+k]=np.asarray(array)
            if stage=='now':
                assert len(f)==row['body']['triangles']
                registry[str(i)]=dict(faces=len(f),vertices=len(v),error=result['error'])
                print('Match STEP',i,len(f),flush=True)
    return data, registry


def run(root, work):
    setup(root)
    from forebody_web_fit import BASE,verify,signature
    from forebody_datum_survey import surfaces
    src=root/'Checks/A526-Web.json'
    record=verify(root,read(src))
    prior=read(root/BASE)
    car,_,datum=surfaces(root)
    old=chin(car,datum,pose=prior['fit'])
    new=apply(car,old)
    for row in record['items']:
        i = row['local']
        assert signature(old[i])==row['parent'] and signature(new[i])==row['net']
    fields = paint(car,old,new)
    white, stats = clay(car,old,new,root,record,prior)
    patch = root/'A526-WebPatch.npz'
    blank = work/'profile/A526-WebClay.npz'
    archive(patch,fields,False)
    archive(blank,white,True)
    authors = {k:digest(HERE/k) for k in (Path(__file__).name,'forebody_service_packet.py',
                                         'forebody_joint_mesh.py','forebody_front_package.py')}
    plan = dict(code=CODE, source=record['sha256'], checks=digest(src), patch=digest(patch),
                white=digest(blank), clay=stats, authors=authors,
                lanes=sorted(k.partition('_')[0] for k in fields if k.endswith('_dims')))
    target = work/'checks/A526-WebPacket.json'
    if target.exists():
        assert read(target)==plan
    else:
        save(target,plan)
    print('Packed', plan['lanes'], sum(r['faces'] for r in stats.values()),flush=True)


if __name__ == '__main__':
    run(*(Path(p).resolve() for p in sys.argv[1:]))
