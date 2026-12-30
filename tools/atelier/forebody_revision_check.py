"""Exercise a measured local re-fit prior to any installation.

Check the complete car and its contact trace and restrict changes to the post,
camera foot and the front cap plus its associated hardware. A failing car
never promotes or invalidates the standing installed assembly.
"""
import json,sys,os,gc,traceback
from argparse import ArgumentParser
from pathlib import Path
from hashlib import sha256

import numpy as np
os.environ.setdefault('ATELIER_SERIES','track')
from forebody_correction import setting,CROWN,BLADE
from forebody_checks import verify,number,placed,changed_indices,sample
from forebody_release import read,save,code
from grid import GRID


def revision(c,before):
    ident=code(c)
    with setting('first'):
        base=placed(c,'volume')
    with setting('fitted'):
        mounted=placed(c,'volume')
        modified=changed_indices(base,mounted)
        details=[]
        for i in modified:
            a,b=base[i],mounted[i]
            assert a.name==b.name
            u,v=sample(a)[0],sample(b)[0]
            move=(v-u).reshape(-1,3)
            d=np.linalg.norm(move,axis=1)
            details.append(dict(index=i,name=a.name,distance=round(float(d.max()),5),
                                moved=int(np.count_nonzero(d>.0001))))
            if b.name=='Halo post':
                top=a.data[0][5:]-b.data[0][5:]
                if ident=='W17':
                    assert np.all(top[:,:,[0,2]]==0.) and np.all(top[0]==0.)
                    assert top[:,:,1].min()>=0. and top[:,:,1].max()<=18.00001
                else:assert np.all(top==0.)
            if b.name in ('Halo','Halo fairing','Halo crown vane'):
                assert ident=='W17'
                limit={'Halo':18.,'Halo fairing':24.,'Halo crown vane':59.}[b.name]
                assert d.max()<=limit+.001 and b.group==6
            if b.name=='Survival cell and nose':
                src,dst=a.data[0],b.data[0]
                assert ident in CROWN
                assert np.array_equal(src[:,:,[0,2]],dst[:,:,[0,2]])
                rings=np.flatnonzero(np.any(src!=dst,axis=(1,2)))
                assert list(rings)==sorted(CROWN[ident]),(ident,rings)
        del base,mounted
        after=verify(c,sweep=True,solid=True,pairs=True)
    a=after['now']
    b=before['now']
    assert a['halo']['meanPx']<b['halo']['meanPx'],(ident,'blade')
    assert np.max(abs(np.array(a['depth'])[-4:]-b['depth'][-4:]))<.001
    assert abs(a['legDeg']-b['legDeg'])<6.
    assert before['sight']['misses']==after['sight']['misses']
    assert before['sight']['blocked']==after['sight']['blocked']
    check=after['contact']
    assert set(check['added'])==set(before['contact']['added']),(ident,'contact change',check)
    assert set(check['released'])==set(before['contact']['released']),(ident,'release change',check)
    assert after['sweep']['contactTrace']==before['sweep']['contactTrace'],(ident,'trace')
    if ident not in CROWN:assert a['noseMM']==b['noseMM']
    return dict(inspection=after,changes=details,blade=BLADE[ident],crown=CROWN.get(ident,{}))


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('fore',type=Path)
    p.add_argument('checks',type=Path)
    p.add_argument('cars',nargs='*')
    opts=p.parse_args()
    failures=[]
    old=read(opts.fore/'Inspection.json')
    for c in GRID:
        ident=code(c)
        if opts.cars and ident not in opts.cars:continue
        print('Assess',ident,flush=True)
        try:
            q=revision(c,old[ident])
            row=json.loads(json.dumps(q,default=number,allow_nan=False))
            save(opts.checks/(ident+'-revision.json'),row)
            print('Accepted',ident,[p['name']for p in q['changes']],flush=True)
        except Exception:
            traceback.print_exc()
            failures.append(ident)
        gc.collect()
    if failures:raise ValueError(failures)
