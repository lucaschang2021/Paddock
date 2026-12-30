"""Verify A526 nose, adjuster and webs and five team-specific intake kits.

Packed normals and positions may move inside declared part spans only.
The X stations on all six primary lofts, four alternate kits, vertex
counts, material identifiers and the shared draw remain locked.
"""
from pathlib import Path
import json
import numpy as np

from forebody_chin import CODE, IDS, GUIDES
from forebody_throat_delta import fingerprint
from forebody_web import LEGS, CUFFS, IDS as POSTS
from forebody_opening import ids as openings, MODELS
from forebody_sf_arch import CODE as SF, LIP
from grid import GRID
from ray_tree import read_block
from track_fit import extract

HERE=Path(__file__).resolve().parent


def replacements(root,items,hashes):
    from forebody_photograph import setup
    setup(root)
    from forebody_chin_fit import verify, read, digest, signature
    path=root/'Checks/A526-Chin.json'
    record=verify(root,read(path))
    hashes['Chin']=digest(path)
    from forebody_web_fit import verify as web_check
    web=root/'Checks/A526-Web.json'
    assembly=read(web)
    web_check(root,assembly)
    hashes['Web']=digest(web)
    revised={r['local']:r for r in assembly['items']}
    for i,q in revised.items():
        part=items[i]
        assert (part.name,part.material,part.group)==(q['part'],q['material'],q['group'])
        assert signature(part)==q['net']
    active={}
    for r in record['items']:
        i=r['local']
        p=items[i]
        assert (p.name,p.material,p.group)==(r['part'],r['material'],r['group'])
        if i in LEGS:
            assert i in GUIDES and r['net']==r['parent']==revised[i]['parent']
            continue
        assert signature(p)==r['net']
        if i in IDS:
            # The articulated renderer uses the original adjuster blank.
            # The assembly and ceramic mesh have the fitted seat instead.
            active[i]=dict(r,volume=r['stockMM3'] if i==13 else r['volume'])
        else:
            assert i in GUIDES and r['net']==r['parent']
    assert tuple(active)==IDS
    return active


def spans_for(code,car):
    if code==CODE:
        rows=[s for s in car['datumSpans'] if s['local'] in IDS]+car['webSpans']
        parts=list(IDS+POSTS)
    else:
        rows=car['inductionSpans']
        parts=[LIP] if code==SF else openings(code)
    assert [r['local'] for r in rows]==parts
    return rows


def check_rows(old,new,spans,code):
    v,f=old
    w,g=new
    assert v.shape==w.shape and f.shape==g.shape
    assert np.array_equal(v[:,6],w[:,6])
    moved=np.zeros(len(v),dtype=bool)
    faces=np.zeros(len(f),dtype=bool)
    changed={}
    for row in spans:
        j=row['local']
        a,b=row['vertices']
        c,d=row['triangles']
        assert not moved[a:b].any() and not faces[c:d].any()
        moved[a:b]=True
        faces[c:d]=True
        for table in (f[c:d],g[c:d]):
            assert table.min()>=a and table.max()<b
        before=v[a:b,:3].astype(int)
        after=w[a:b,:3].astype(int)
        delta=(after-before)/8.
        selected=np.any(delta!=0.,axis=1)
        assert selected.any()
        if code!=CODE:
            limit=38. if code=='VCARB-03' else 32.
            assert np.max(abs(delta))<=limit
            if j==spans[0]['local']:
                assert not delta[:,0].any()
                assert len(delta)==3600 and selected.sum()>3000
                if code==SF:
                    assert not delta[:,1].any() and np.array_equal(g[c:d],f[c:d])
                else:
                    assert delta[:,1].min()>=0. and delta[:,1].max()>16.
            else:
                assert np.max(abs(delta[:,0]))<=.25 and selected.all()
        elif j in LEGS:
            assert delta[:,0].min()>=-6.25 and delta[:,0].max()==82.
            assert not delta[:,2].any() and np.max(abs(delta[:,1]))<=5.
        elif j in CUFFS:
            assert not delta[:,1].any() and np.max(abs(delta[:,2]))<=1.125
            assert np.max(abs(delta[:,0]))<=4.5
        elif j==0:
            assert not delta[:,0].any()
            assert np.all(delta[before[:,0] >= -1350*8]==0.)
            assert 5.9<=delta[:,1].max()<=6.375
            assert np.max(abs(delta[:,2]))<=2.125
            assert abs(delta[:,1].min())<=3.625
        else:
            assert np.all(selected) and np.max(abs(delta))<2.
        changed[str(j)]=dict(moved=int(selected.sum()),min=delta.min(axis=0).tolist(),max=delta.max(axis=0).tolist())
    assert np.array_equal(v[~moved,:7],w[~moved,:7])
    assert np.array_equal(f[~faces],g[~faces])
    adjusted=(w[:,:3]!=v[:,:3]).any(axis=1)
    return dict(spans=spans,moved=int(adjusted.sum()),changes=changed,vertices=len(w),triangles=len(g),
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
        if code in (CODE,SF,*MODELS):
            spans=spans_for(code,drive['cars'][code])
            base=baseline['cars'][code]
            if code==CODE:
                assert spans[:len(IDS)]==[s for s in base['datumSpans'] if s['local'] in IDS]
            assert not {'Chin','Web','Induction'}.intersection(base['steps'])
            draws[code]=check_rows(old,new,spans,code)
        else:
            assert all(np.array_equal(a,b) for a,b in zip(old,new,strict=True))
            draws[code]=dict(vertices=len(old[0]),triangles=len(old[1]))
    kits={}
    for code,slot,name in [('AMR26',4,'AMR26.fit'),('R26',9,'Atelier.fit'),
                           ('RB22',3,'RB22.fit'),('VF-26',8,'VF-26.fit')]:
        old,new=[extract((d/name).read_bytes(),'mesh',car,slot) for d,car in ((previous,x),(proposed,y))]
        assert old==new,code
        kits[code]=dict(unchanged=fingerprint(new))
    return dict(previous=fingerprint(x),current=fingerprint(y),size=len(y),
                examiner=fingerprint(Path(__file__).read_bytes()),draws=draws,kits=kits,
                totalVertices=sum(s['vertices']for s in draws.values()),
                totalTriangles=sum(s['triangles']for s in draws.values()))


def verify(root,dest,drive,current):
    duct=json.loads((root/'Checks/DuctDelta.json').read_bytes())
    radio=json.loads((root/'Checks/RadioDelta.json').read_bytes())
    data=json.loads((dest/'Checks/ChinDelta.json').read_bytes())
    assert duct['examiner']==fingerprint((HERE/'forebody_throat_delta.py').read_bytes())
    assert radio['examiner']==fingerprint((HERE/'forebody_radio_delta.py').read_bytes())
    assert data['examiner']==fingerprint(Path(__file__).read_bytes())
    assert duct['current']==radio['previous'] and radio['current']==data['previous']
    assert duct['draws']['VF-26']['spans']==drive['cars']['VF-26']['ductSpans']
    assert data['current']==current==drive['mesh'] and len(data['draws'])==12
    for code in (CODE,SF,*MODELS):
        car=drive['cars'][code]
        for key in (('Chin','Web') if code==CODE else ('Induction',)):
            assert car['steps'][key]==fingerprint((root/'Checks'/(code+'-'+key+'.json')).read_bytes())
        row=data['draws'][code]
        assert row['spans']==spans_for(code,car)
        assert 0 < row['moved'] < row['vertices']
    assert len(data['kits'])==4
    for key in ('totalVertices','totalTriangles','size'):
        assert data[key]==radio[key]==duct[key]
    for kind,area in [('draws','cars'),('kits','kits')]:
        assert radio[kind]['R26']['spans']==drive[area]['R26']['radioSpans']
        assert len(radio[kind]['R26']['spans'])==28
    return duct
