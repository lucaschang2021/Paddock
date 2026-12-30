"""Check six SF-26 and FW48 camera tabs and the single A526 main plane.

Check the previous inlet and nose signatures before accepting the new draw.
The corresponding bores are machined in the STEP and clay only. The
moving preview retains the same uncut but externally matched outer skins.
"""
from pathlib import Path
import json
import numpy as np

from forebody_throat_delta import fingerprint
from forebody_chin_delta import verify as verify_parent
from forebody_sf_vanes import TABS as ITALY
from forebody_fw_vanes import TABS as GROVE
from grid import GRID
from ray_tree import read_block
from track_fit import extract

from forebody_spoon import IDS as ALPINE

VANES={'SF-26':ITALY,'FW48':GROVE,'A526':ALPINE}


def step(code):
    return 'Spoon' if code=='A526' else 'Vanes'


def issued(root,code,items,hashes):
    if code=='A526':
        from forebody_spoon_fit import verify,signature
        path=root/'Checks/A526-Spoon.json'
        proof=verify(root,json.loads(path.read_bytes()))
        assert proof['parent']==hashes['Web']
        r,=proof['items']
        assert (r['local'],)==ALPINE
        p=items[r['local']]
        assert (p.name,p.material,p.group)==(r['part'],r['material'],r['group'])
        assert signature(p)==r['net']
        hashes[step(code)]=fingerprint(path.read_bytes())
        return
    from forebody_tcam import stamp
    if code=='SF-26':
        from forebody_sf_vane_fit import verify
    else:
        from forebody_fw_vane_fit import verify
    path=root/'Checks'/(code+'-Vanes.json')
    proof=verify(root,json.loads(path.read_bytes()))
    assert proof['previous']==hashes['Induction']
    assert [p['local'] for p in proof['items'][1:]]==list(VANES[code])
    for r in proof['items']:
        p=items[r['local']]
        assert (p.name,p.material,p.group)==(r['part'],r['material'],r['group'])
        assert stamp(p)==r['net']
    hashes['Vanes']=fingerprint(path.read_bytes())


def spans_for(code,car):
    spans=car['vaneSpans']
    assert [s['local'] for s in spans]==list(VANES[code])
    assert not {s['local'] for s in car.get('inductionSpans',[])}.intersection(VANES[code])
    return spans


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
        if code=='A526':
            assert j==964 and .01*(b-a)<int(chosen.sum())<.27*(b-a)
            zone=np.vstack((after[chosen],before[chosen]))/8.
            # The easing over the two shoulders crosses the nominal front
            # region at one ring on each side. Permit only three mirrored
            # samples per side in the following 10 mm, rechecking the
            # lattice step (1/8 mm) and its sign separately from the core.
            assert zone[:,0].min()>=-2910.1 and zone[:,0].max()<-2760.
            assert abs(zone[:,2]).max()<220.
            edge=chosen & (np.maximum(before[:,0],after[:,0])>=-2770*8)
            assert edge.sum()==6 and abs(delta[edge,0]).max()<=.125
            assert np.all(np.isin(delta[edge,1],[-.25,-.125]))
            strip=np.column_stack((before[edge],after[edge]))
            right=strip[strip[:,2]>0]
            left=strip[strip[:,2]<0]
            assert len(right)==3 and np.array_equal(right,left[::-1]*[1,1,-1,1,1,-1])
            assert delta[:,0].min()>=-16.5 and abs(delta[:,1]).max()<16.5 and not delta[:,2].any()
            changed[str(j)]=dict(moved=int(chosen.sum()),min=delta.min(axis=0).tolist(),
                                 max=delta.max(axis=0).tolist(),foremost=zone[:,0].min())
            continue
        assert int(chosen.sum())>.98*(b-a) and np.max(abs(delta))<190.
        side=-1 if j in (241,242,250) else 1
        assert np.all(after[:,2]*side>0)
        ymax=float(after[:,1].max())/8.
        zmax=float((after[:,2]*side).max())/8.
        if code=='SF-26':
            assert 989.<ymax<991. and 171.<zmax<173.
        elif j in (241,243):
            assert 1008.<ymax<1012. and 171.<zmax<174.
        else:
            assert 993.<ymax<997. and 169.<zmax<172.
        changed[str(j)]=dict(moved=int(chosen.sum()),min=delta.min(axis=0).tolist(),max=delta.max(axis=0).tolist(),
                             tipHeight=ymax,halfSpan=zmax)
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
        if code in VANES:
            spans=spans_for(code,drive['cars'][code])
            base=baseline['cars'][code]
            assert step(code) not in base['steps']
            keep='webSpans' if code=='A526' else 'inductionSpans'
            assert base[keep]==drive['cars'][code][keep]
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
    parent=json.loads((root/'Checks/ChinDelta.json').read_bytes())
    data=json.loads((dest/'Checks/VaneDelta.json').read_bytes())
    assert data['examiner']==fingerprint(Path(__file__).read_bytes())
    assert data['previous']==parent['current'] and data['current']==current==drive['mesh']
    assert len(data['draws'])==12 and len(data['kits'])==4
    for key in ('totalVertices','totalTriangles','size','kits'):
        assert data[key]==parent[key]
    for code in VANES:
        row=data['draws'][code]
        car=drive['cars'][code]
        assert car['steps'][step(code)]==fingerprint((root/'Checks'/(code+'-'+step(code)+'.json')).read_bytes())
        assert row['spans']==spans_for(code,car) and 0<row['moved']<row['vertices']
    issued_drive=dict(drive,mesh=parent['current'])
    return verify_parent(root,root,issued_drive,parent['current'])
