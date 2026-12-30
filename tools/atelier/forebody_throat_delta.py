"""Independent before/after test of the compiled VF-26 inlet only.

The previous chain through BoardDelta remains immutable. Proof covers the
fourteen triangle buffers (shared, eleven unique, two options),
the Haas ranges, two preserved kit geometries and both new compact dividers.
"""
from pathlib import Path
from hashlib import sha256
import json
import numpy as np

from grid import GRID
from ray_tree import read_block
from track_fit import extract

HERE=Path(__file__).resolve().parent


def fingerprint(buf):
    return sha256(buf).hexdigest()


def survey(previous,proposed,drive,baseline):
    x,y=[(folder/'Atelier.mesh').read_bytes() for folder in (previous,proposed)]
    assert drive['surface'] and drive['mesh']==fingerprint(y)!=fingerprint(x)==baseline['mesh']
    assert len(y)==len(x)+2944<100*1024**2
    blocks={}
    for slot,name in enumerate(['Shared']+[c.code.replace(' ','-')for c in GRID]):
        v,f=read_block(x,slot)
        w,g=read_block(y,slot)
        item=blocks[name]=dict(vertices=len(w),triangles=len(g))
        if name!='VF-26':
            assert np.array_equal(v,w) and np.array_equal(f,g),name
            continue
        assert slot==9 and len(w)==len(v)+100 and len(g)==len(f)+112
        assert len(v)==241888 and len(f)==405702
        # Validate the extent against the installed assembly log and the
        # independent ring count, then recheck all pre-existing indices.
        spans=drive['cars'][name]['ductSpans']
        assert [s['local']for s in spans]==[210,1095,1096]
        a,b=spans[0]['vertices']
        assert a==71626 and b-a==3600 and spans[0]['name']=='Roll hoop intake'
        assert np.array_equal(v[:a,:7],w[:a,:7])
        assert np.array_equal(v[b:,:7],w[b:len(v),:7])
        assert np.array_equal(v[a:b,6],w[a:b,6])
        assert np.array_equal(f,g[:len(f)])
        assert g[len(f):].min()==len(v) and g.max()==len(w)-1
        rim=np.any(v[a:b,:6]!=w[a:b,:6],axis=1)
        assert 3000<rim.sum()<3600
        assert np.all(w[len(v):,6]==160)
        for i,r in enumerate(spans[1:]):
            assert r['name']=='Airbox splitter'
            assert r['vertices']==[len(v)+50*i,len(v)+50*(i+1)]
            assert r['triangles']==[len(f)+56*i,len(f)+56*(i+1)]
        delta=w[a:b,:3].astype('d')-v[a:b,:3]
        assert not np.any(delta[:,0]) and abs(delta[:,1]).max()<=5.
        item.update(spans=spans,adjusted=int(rim.sum()),additionalVertices=100,
                    additionalTriangles=112,maxShiftMM=(np.abs(delta).max(0)/8.).tolist(),
                    samePositionsAndNormals=len(v)-int(rim.sum()),sameTriangles=len(f))
    # Existing options refer to the parent by content, including unrelated
    # spans. Their decoded geometry must nevertheless be byte-identical.
    options={}
    for code,slot,name in [('AMR26',4,'AMR26.fit'),('R26',9,'Atelier.fit')]:
        raw=[extract((d/name).read_bytes(),'mesh',car,slot) for d,car in ((previous,x),(proposed,y))]
        assert raw[0]==raw[1]
        options[code]=fingerprint(raw[0])
    return dict(previous=fingerprint(x),current=fingerprint(y),size=len(y),
                examiner=fingerprint(Path(__file__).read_bytes()),draws=blocks,retainedKits=options,
                totalVertices=sum(s['vertices']for s in blocks.values()),
                totalTriangles=sum(s['triangles']for s in blocks.values()))


def verify(root,drive,current):
    data=json.loads((root/'Checks'/'DuctDelta.json').read_bytes())
    assert data['examiner']==fingerprint(Path(__file__).read_bytes())
    assert data['current']==current==drive['mesh'] and len(data['draws'])==12
    assert data['draws']['VF-26']['spans']==drive['cars']['VF-26']['ductSpans']
    assert len(data['retainedKits'])==2
    return data
