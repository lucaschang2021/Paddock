"""Two real recesses on the painted arm and the seated STEP solids on clay."""
from pathlib import Path
import sys
import numpy as np
from forebody_cowl import entry
from forebody_pickup import CODE,IDS,stamp,installed
from forebody_pickup_fit import verify,KIT
from forebody_pickup_survey import survey
from forebody_wall_fit import setup
from forebody_arch import read,digest,save
from forebody_wall_packet import archive,gypsum


def paint(c, old, new):
    from forebody_front_package import panels
    a, b = panels(c, old), panels(c, new)
    assert a.keys() == b.keys()
    fields = {}
    for name, (xyz, faces) in a.items():
        v, f = b[name]
        assert v.shape == xyz.shape and f.shape == faces.shape
        ids = np.flatnonzero((xyz != v).any(axis=1)).astype('i')
        corners = np.flatnonzero(faces.ravel() != f.ravel()).astype('i')
        if not len(ids):
            assert not len(corners)
            continue
        assert name=='5-0' and len(ids)==1056 and len(corners)>0,(name,len(ids),len(corners))
        assert np.array_equal(xyz[:,6:],v[:,6:])
        rule = dict(dims=np.asarray([len(xyz), len(faces)], 'i'), ids=ids,
                    old=xyz[ids, :3], new=v[ids, :3],
                    prior=xyz[ids, 3:6], normal=v[ids, 3:6])
        if len(corners):
            rule.update(corners=corners, oldCorner=faces.ravel()[corners],
                        newCorner=f.ravel()[corners])
        fields.update({name+'_'+k: arr for k, arr in rule.items()})
        print('Matched', c.code, name, len(ids), len(corners), flush=True)
    assert fields
    return fields


def clay(c,old,root,ledger):
    from forebody_rear_package import reimport
    from forebody_service_packet import finish
    from white_audit import offset
    # Keep the exact input checks, and use the reopened trimmed parts
    # for all new clay faces. The STEP frame is already Z-up, in mm.
    data=gypsum(c,old,old,IDS)
    actual=reimport(root/ledger['file'],c,ledger['items'],**KIT)
    samples={}
    for item in ledger['items']:
        i=item['local']
        result,(v,f,n,_)=finish(actual[i],False)
        assert not result['fallbackCount'] and abs(result['exact']/item['volume']-1.)<2.e-6
        v=v.astype('d')+np.array(result['origin'])
        v[:,0]+=offset(c,5)-c.front
        assert np.all(v[:,1]<0.) and np.all((v[:,2]>890)&(v[:,2]<1000)),v.min(0)
        ns=n.astype('d').reshape(-1,3)/32767.
        ns/=np.linalg.norm(ns,axis=1,keepdims=True)
        levels=np.unique(data[f'{i}_before_M'])
        assert len(levels)==1
        for k,field in zip('PFNSMV',(v*.001,f.ravel(),ns,np.full(len(f),3,'i'),
                           np.full(len(f),levels[0]),result['mesh']),strict=True):
            data[f'{i}_now_{k}']=np.asarray(field)
        samples[str(i)]=dict(faces=len(f),vertices=len(v),error=result['error'])
    print('Reopened solids:',samples,flush=True)
    return data,samples


def run(root,work):
    setup(root)
    rec=root/'Checks/R26-Pickup.json'
    ledger=read(rec)
    verify(root,ledger)
    c,old,_=entry(CODE)
    new=installed(c,old)
    for row in ledger['items']:
        i=row['local']
        assert row['parent']==stamp(old[i]) and row['net']==stamp(new[i])
    test=survey(work,c,old,new)
    assert test==ledger['photo']
    delta=paint(c,old,new)
    white,facets=clay(c,old,root,ledger)
    patch=root/'R26-PickupPatch.npz'
    blank=work/'profile/R26-PickupClay.npz'
    archive(patch,delta,False)
    archive(blank,white,True)
    authors={p.name:digest(p) for p in (Path(__file__),Path(__file__).with_name('forebody_service_packet.py'),
                                      Path(__file__).with_name('forebody_joint_mesh.py'))}
    plan=dict(code=CODE,source=ledger['sha256'],checks=digest(rec),patch=digest(patch),
              white=digest(blank),registered=test,clay=facets,authors=authors)
    target=work/'checks/R26-PickupPacket.json'
    if target.exists():
        assert plan==read(target)
    else:
        save(target,plan)
    print('R26 mount, arm, pod, collar',plan['patch'][:16],flush=True)


if __name__=='__main__':
    run(*(Path(p).resolve()for p in sys.argv[1:]))
