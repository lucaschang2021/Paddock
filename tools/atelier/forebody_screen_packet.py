"""Obtain a close-up display mesh from the same five analytic CAD surfaces."""
from dataclasses import replace
from pathlib import Path
import io,json,sys
import numpy as np
from forebody_screen_fit import (CODE,NAME,CARS,KIT,verify,prepare,read,digest,
                                  fingerprint,reimport)
from sculpt import part_mesh


def orient(rows):
    v=rows[:,[0,2,1]].copy()
    v[:,1]*=-1.
    return v


def packet(root):
    receipt=root/'Checks/R26-Screen.json'
    doc=read(receipt)
    verify(doc,root)
    prior,parts=prepare()
    installed=reimport(root/doc['file'],CARS[CODE],doc['items'],**KIT)
    assert set(installed)==set(parts)
    plan=dict(code=CODE,source=doc['sha256'],checks=digest(receipt),script=digest(Path(__file__)),
              shift=-CARS[CODE].front*.001,jobs=[])
    bag={}
    for r in doc['items']:
        k=r['local']
        key=str(r['id'])
        p=parts[k]
        assert r['net']==fingerprint(p.data[0])
        if r['replace']:
            assert r['old']==fingerprint(prior[k].data[0])
            bag[key+'old']=orient(part_mesh(prior[k])[0][:,:3])
        dense=replace(p,data=(p.data[0],28,10))
        v,f=part_mesh(dense)
        points=orient(v[:,:3])
        unique,index,map_=np.unique(points.round(7),axis=0,return_index=True,return_inverse=True)
        xyz=points[index]
        faces=map_.ravel()[f]
        normals=orient(v[:,3:6])[f]
        assert len(xyz)==len(unique)==120*29 and len(faces)==len(xyz)*2-4
        a,b,c=xyz[faces].transpose(1,0,2)
        direction=np.cross(b-a,c-a)
        volume=float(np.sum(a*direction)/6.)
        mismatch=abs(volume/r['volume']-1.)
        assert mismatch<.0015 and (direction*normals.mean(axis=1)).sum(axis=1).min()>0.
        record=dict(id=r['id'],part=NAME,title=r['title'],group=r['group'],volume=r['volume'],
                    centre=r['centreMM'],estimated=volume,error=mismatch,triangles=len(faces),
                    original=r['replace'],net=r['net'],bounds=[xyz.min(0).tolist(),xyz.max(0).tolist()])
        plan['jobs'].append(record)
        bag[key+'v']=xyz
        bag[key+'f']=faces.astype('i')
        bag[key+'n']=normals.reshape(-1,3).astype('f')
    bag['manifest']=np.frombuffer(json.dumps(plan,allow_nan=False).encode(),dtype='u1')
    return plan,bag


if __name__=='__main__':
    assert __debug__
    plan,bag=packet(Path(sys.argv[1]))
    if '--inspect'in sys.argv:print([(r['id'],r['triangles'],r['error'])for r in plan['jobs']])
    else:
        buf=io.BytesIO()
        np.savez(buf,**bag)
        sys.stdout.buffer.write(buf.getvalue())
