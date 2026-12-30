"""Limit the R26 update to the 24 telemetry items and four bracket bodies in each of two phone assemblies.

Compare unpacked geometry and connectivity independently of STEP verification.
AO may respond on adjacent faces of the enclosure. Bounds and metadata do not.
"""
from pathlib import Path
import json
import numpy as np

from forebody_radio import IDS,OFFSETS,STEMS,STRETCH
from forebody_pickup import IDS as MOUNT,ARM,END,RADIUS,PORTS,DEPTH
from forebody_throat_delta import fingerprint
from grid import GRID
from ray_tree import read_block
from track_fit import extract

HERE=Path(__file__).resolve().parent


def check_rows(old,new,spans):
    v,f=old
    w,g=new
    assert v.shape==w.shape and f.shape==g.shape
    assert np.array_equal(v[:,6],w[:,6])
    assert [r['local'] for r in spans]==list(IDS+MOUNT)
    moved=np.zeros(len(v),dtype=bool)
    inside=np.zeros(len(f),dtype=bool)
    for row in spans:
        j=row['local']
        k=(j-IDS[0])//8
        a,b=row['vertices']
        c,d=row['triangles']
        assert not moved[a:b].any() and not inside[c:d].any()
        moved[a:b]=True
        inside[c:d]=True
        for faces in (f[c:d],g[c:d]):
            assert faces.min()>=a and faces.max()<b
        delta=(w[a:b,:3].astype(int)-v[a:b,:3])/8.
        if j in MOUNT:
            # The previous mirrored blade becomes a seated root. No material
            # code, housing vertex, airbox divider or neighbouring face moves.
            points=w[a:b,:3].astype(float)/8.
            assert np.all(points[:,2]>0.) and np.max(points[:,2])<=END
            assert np.all((delta!=0).any(axis=1))
            if j==ARM:
                assert np.max(points[:,2])==END
                for x,y in PORTS:
                    bore=abs(np.linalg.norm(points[:,:2]-[x,y],axis=1)-RADIUS)<.1
                    assert (bore & (points[:,2]==END-DEPTH)).sum()==16
            continue
        assert np.all(abs(delta[:,(0,2)]-np.array(OFFSETS[k])[[0,2]])<=.125)
        rise=delta[:,1]
        if j in STEMS:
            assert rise.min()==0. and abs(rise.max()-STRETCH[k])<=.125
        else:
            assert np.all(rise==0.)
    assert np.array_equal(v[~moved,:7],w[~moved,:7])
    assert np.array_equal(f[~inside],g[~inside])
    adjusted=(w[:,:3]!=v[:,:3]).any(axis=1)
    assert np.array_equal(adjusted,moved)
    return dict(spans=spans,moved=int(moved.sum()),vertices=len(w),triangles=len(g),
                updatedFaces=int(np.any(g!=f,axis=1).sum()),
                untouchedPositionsAndNormals=int((~moved).sum()),
                shadingChanges=int(np.count_nonzero(w[:,7]!=v[:,7])))


def survey(previous,proposed,drive,baseline):
    x,y=[(d/'Atelier.mesh').read_bytes() for d in (previous,proposed)]
    assert drive['mesh']==fingerprint(y)!=fingerprint(x)==baseline['mesh']
    assert len(y)==len(x)<100*1024**2 and y[:208]==x[:208]
    draws={}
    for slot,code in enumerate(['Shared']+[c.code.replace(' ','-') for c in GRID]):
        old,new=read_block(x,slot),read_block(y,slot)
        if code=='R26':
            draws[code]=check_rows(old,new,drive['cars'][code]['radioSpans'])
        else:
            assert all(np.array_equal(a,b) for a,b in zip(old,new,strict=True))
            draws[code]=dict(vertices=len(old[0]),triangles=len(old[1]))
    kits={}
    for code,slot,name in [('AMR26',4,'AMR26.fit'),('R26',9,'Atelier.fit'),
                           ('RB22',3,'RB22.fit'),('VF-26',8,'VF-26.fit')]:
        old,new=[extract((d/name).read_bytes(),'mesh',car,slot) for d,car in ((previous,x),(proposed,y))]
        if code=='R26':
            assert old!=new and len(old)==len(new)
            assert all(np.array_equal(a,b) for a,b in zip(read_block(old,0),read_block(new,0),strict=True))
            kits[code]=check_rows(read_block(old,1),read_block(new,1),drive['kits'][code]['radioSpans'])
            assert kits[code]['moved']==draws[code]['moved']
        else:
            assert old==new,code
            kits[code]=dict(unchanged=fingerprint(new))
    return dict(previous=fingerprint(x),current=fingerprint(y),size=len(y),
                examiner=fingerprint(Path(__file__).read_bytes()),draws=draws,kits=kits,
                totalVertices=sum(s['vertices']for s in draws.values()),
                totalTriangles=sum(s['triangles']for s in draws.values()))


def verify(root,dest,drive,current):
    inlet=json.loads((root/'Checks/DuctDelta.json').read_bytes())
    data=json.loads((dest/'Checks/RadioDelta.json').read_bytes())
    assert inlet['examiner']==fingerprint((HERE/'forebody_throat_delta.py').read_bytes())
    assert inlet['current']==data['previous']
    assert inlet['draws']['VF-26']['spans']==drive['cars']['VF-26']['ductSpans']
    assert data['examiner']==fingerprint(Path(__file__).read_bytes())
    assert data['current']==current==drive['mesh'] and len(data['draws'])==12
    assert len(data['kits'])==4 and data['size']==inlet['size']
    for key in ('totalVertices','totalTriangles'):
        assert data[key]==inlet[key]
    for kind,area in [('draws','cars'),('kits','kits')]:
        assert data[kind]['R26']['spans']==drive[area]['R26']['radioSpans']
        assert len(data[kind]['R26']['spans'])==len(IDS+MOUNT)
    return inlet
