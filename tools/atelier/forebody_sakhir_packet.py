"""Transfer the two re-imported STEP solids and the old RB22 index spans, in memory."""
from pathlib import Path
import io
import json
import sys
import numpy as np

from forebody_sakhir_fit import KIT, REMOVE, digest, read, setup, verify


def reference(car, code):
    import glb
    from forebody_panels import arrays, category
    parts = glb.specific(car)
    batch = [p for p in glb.panels(car) if p.group == 5 and str(category(p)) == '0']
    v,f = arrays(batch)['5-0']
    starts = np.cumsum([0] + [len(p.v) for p in batch])
    drop = []
    for i in REMOVE[code]:
        source = parts[i]
        xyz,tri = glb.part_mesh(source)
        xyz[:,0] += glb.offset(car, source.group)
        test = glb.Panel(source.group, xyz, tri)
        j, = [k for k,p in enumerate(batch) if np.array_equal(test.v,p.v)
              and np.array_equal(test.f,p.f)]
        assert source.name == 'Airbox horn'
        drop.append((int(starts[j]),int(starts[j+1])))
    discard = np.zeros(len(v), bool)
    for a,b in drop:
        assert not discard[a:b].any()
        discard[a:b] = True
    mask = discard[f]
    assert np.array_equal(mask.any(1),mask.all(1))
    if code == 'RB22':
        assert mask.all(1).sum()==5272 and discard.sum()==2800
    keep = np.flatnonzero(~discard)
    probe = keep[np.linspace(0,len(keep)-1,43,dtype=int)]
    return dict(name='5-0',dims=[len(v),len(f)],drop=drop,
                count=int(mask.all(1).sum()), ids=probe.tolist(), xyz=v[probe,:3].tolist())


def package(root, code):
    setup(root)
    from forebody_rear_package import CARS, reimport
    from forebody_service_packet import finish
    record = root/'Checks'/(code+'-Sakhir.json')
    doc = read(record)
    verify(root,doc)
    car = CARS[code]
    shapes = reimport(root/doc['file'],car,doc['items'],**KIT)
    from forebody_sakhir_survey import cameras
    import os
    rule = reference(car, code)
    lenses = {}
    for k,(kind,t,window,name,offset) in cameras(car,Path(os.environ['ATELIER_WORK_ROOT'])/'latest').items():
        serial = [np.asarray(x).tolist() for x in t]
        lenses[k] = [kind,serial,window,name,offset]
    data,jobs = {},[]
    for r in doc['items']:
        q,(p,g,n,_) = finish(shapes[r['local']],True)
        assert q['fallbackCount']==0 and abs(q['exact']/r['volume']-1.)<.0000021
        assert q['triangles']==r['body']['triangles'] and q['origin']==r['body']['origin']
        q.update({k:r[k] for k in ('id','local','part','title','net','replace','group','material','sg')})
        for t,val in zip('vfn',(p,g,n),strict=True):
            data[str(q['id'])+t] = val
        jobs.append(q)
    return dict(code=code,source=doc['sha256'],checks=digest(record),jobs=jobs,rule=rule,
                author=digest(Path(__file__)),lenses=lenses),data


if __name__=='__main__':
    assert __debug__ and len(sys.argv)==3
    packet,entries = package(Path(sys.argv[1]).resolve(),sys.argv[2])
    buf = io.BytesIO()
    np.savez(buf,manifest=np.frombuffer(json.dumps(packet,allow_nan=False).encode(),dtype='u1'),**entries)
    sys.stdout.buffer.write(buf.getvalue())
