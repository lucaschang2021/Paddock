"""Check new exterior spans, including the alternative AMR26 floor kit."""
from pathlib import Path
import json
import numpy as np
from forebody_throat_delta import fingerprint
from forebody_vane_delta import verify as verify_parent
from grid import GRID
from ray_tree import read_block
from track_fit import extract

ROLL={'SF-26':(251,253),'VCARB-03':(196,254,255),'AMR26':(264,265,266,267)}
TAGS={'SF-26':'Span','VCARB-03':'Radius','AMR26':'Flags'}


def issued(root,code,items,hashes):
    from forebody_tcam import stamp
    tag=TAGS[code]
    path=root/'Checks'/(code+'-'+tag+'.json')
    if code=='AMR26':
        from forebody_amr_flag_fit import verify
    else:
        from forebody_variant_fit import verify
    proof=verify(root,json.loads(path.read_bytes()))
    if code!='AMR26':
        assert proof['previous']==hashes['Vanes' if code=='SF-26' else 'Induction']
    keys=[]
    for r in proof['items']:
        j=r['local']
        part=items[j]
        assert (part.name,part.material,part.group)==(r['part'],r['material'],r['group'])
        assert stamp(part)==r['net']
        if r['parent']!=r['net']:
            keys.append(j)
    assert tuple(keys)==ROLL[code]
    hashes[tag]=fingerprint(path.read_bytes())


def spans_for(code,car):
    rows=car['rollSpans']
    assert [s['local'] for s in rows]==list(ROLL[code])
    assert not {s['local'] for s in car.get('vaneSpans',[])}.intersection(ROLL[code])
    if code=='VCARB-03':
        assert car['inductionSpans']==rows
    return rows


def check_rows(old,new,spans,code):
    v,f=old
    w,g=new
    assert v.shape==w.shape and f.shape==g.shape
    assert np.array_equal(v[:,6],w[:,6])
    mask=np.zeros(len(v),bool)
    faces=np.zeros(len(f),bool)
    changed={}
    for row in spans:
        j=row['local']
        a,b=row['vertices']
        c,d=row['triangles']
        assert not mask[a:b].any() and not faces[c:d].any()
        mask[a:b]=True
        faces[c:d]=True
        for cells in (f[c:d],g[c:d]):
            assert cells.min()>=a and cells.max()<b
        before=v[a:b,:3].astype(int)
        after=w[a:b,:3].astype(int)
        delta=(after-before)/8.
        chosen=np.any(delta!=0.,axis=1)
        assert 0<int(chosen.sum())<=b-a and abs(delta).max()<185.,(code,j,delta.min(0),delta.max(0))
        if code=='VCARB-03':
            assert abs(delta).max()<40.
            if j==196:
                assert not delta[:,0].any() and int(chosen.sum())<.7*(b-a)
        else:
            side=-1 if ((code=='SF-26' and j==251) or (code=='AMR26' and j<=265)) else 1
            assert np.all(after[:,2]*side>0)
        changed[str(j)]=dict(moved=int(chosen.sum()),min=delta.min(axis=0).tolist(),max=delta.max(axis=0).tolist(),
                             tipHeight=float(after[:,1].max())/8.,halfSpan=float(abs(after[:,2]).max())/8.)
    assert np.array_equal(v[~mask,:7],w[~mask,:7])
    assert np.array_equal(f[~faces],g[~faces])
    moved=(w[:,:3]!=v[:,:3]).any(axis=1)
    return dict(spans=spans,moved=int(moved.sum()),changes=changed,vertices=len(w),triangles=len(g),
                updatedFaces=int(np.any(g!=f,axis=1).sum()),untouchedPositionsAndNormals=int((~mask).sum()),
                shadingChanges=int(np.count_nonzero(w[:,7]!=v[:,7])))


def survey(previous,proposed,drive,baseline):
    x,y=[(d/'Atelier.mesh').read_bytes() for d in (previous,proposed)]
    assert drive['mesh']==fingerprint(y)!=fingerprint(x)==baseline['mesh']
    assert len(y)==len(x)<100*1024**2 and y[:208]==x[:208]
    draws={}
    for slot,code in enumerate(['Shared']+[c.code.replace(' ','-') for c in GRID]):
        old,new=read_block(x,slot),read_block(y,slot)
        if code in ROLL:
            spans=spans_for(code,drive['cars'][code])
            base=baseline['cars'][code]
            assert TAGS[code] not in base['steps']
            for keep in ('vaneSpans','inductionSpans','boardSpans'):
                assert base.get(keep)==drive['cars'][code].get(keep)
            draws[code]=check_rows(old,new,spans,code)
        else:
            assert all(np.array_equal(a,b) for a,b in zip(old,new,strict=True))
            draws[code]=dict(vertices=len(old[0]),triangles=len(old[1]))
    kits={}
    for code,slot,name in [('AMR26',4,'AMR26.fit'),('R26',9,'Atelier.fit'),
                           ('RB22',3,'RB22.fit'),('VF-26',8,'VF-26.fit')]:
        old,new=[extract((d/name).read_bytes(),'mesh',car,slot) for d,car in ((previous,x),(proposed,y))]
        if code=='AMR26':
            a,b=read_block(old,0),read_block(new,0)
            assert all(np.array_equal(u,z)for u,z in zip(a,b,strict=True))
            spans=spans_for(code,drive['kits'][code])
            kit=check_rows(read_block(old,1),read_block(new,1),spans,code)
            assert kit['changes']==draws[code]['changes']
            kits[code]=dict(kit,previous=fingerprint(old),current=fingerprint(new))
        else:
            assert old==new,code
            kits[code]=dict(unchanged=fingerprint(new))
    return dict(previous=fingerprint(x),current=fingerprint(y),size=len(y),
                examiner=fingerprint(Path(__file__).read_bytes()),draws=draws,kits=kits,
                totalVertices=sum(s['vertices']for s in draws.values()),
                totalTriangles=sum(s['triangles']for s in draws.values()))


def verify(root,dest,drive,current):
    parent=json.loads((root/'Checks/VaneDelta.json').read_bytes())
    data=json.loads((dest/'Checks/RollDelta.json').read_bytes())
    assert data['examiner']==fingerprint(Path(__file__).read_bytes())
    assert data['previous']==parent['current'] and data['current']==current==drive['mesh']
    assert len(data['draws'])==12 and len(data['kits'])==4
    for key in ('totalVertices','totalTriangles','size'):
        assert data[key]==parent[key]
    for code,tag in TAGS.items():
        row=data['draws'][code]
        car=drive['cars'][code]
        assert car['steps'][tag]==fingerprint((root/'Checks'/(code+'-'+tag+'.json')).read_bytes())
        assert row['spans']==spans_for(code,car) and 0<row['moved']<row['vertices']
    for code,record in data['kits'].items():
        if code=='AMR26':
            assert record['spans']==spans_for(code,drive['kits'][code])
            assert record['previous']==parent['kits'][code]['unchanged']!=record['current']
            assert record['changes']==data['draws'][code]['changes']
        else:
            assert record==parent['kits'][code]
    issued_drive=dict(drive,mesh=parent['current'])
    return verify_parent(root,root,issued_drive,parent['current'])
