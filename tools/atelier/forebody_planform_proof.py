"""Pixel and metric observations of the fitted display-car noses.

This script works on the same control points and STEP signatures used by
the assembly. The seven reference photographs stay in their local folder.
"""
from pathlib import Path
import sys,json
import numpy as np
if __name__=='__main__':
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))
from forebody_planform_survey import (compare,side,references,STUDIES,
                                      compare_existing,BASE,TRACES)
from forebody_planform_fit import verify,baseline,fingerprint,digest,read,DIES
from forebody_arch import save


def test(root,c):
    design=verify(root,c)
    car,old,new=baseline(root,c)
    n0,n1=(p[0].data[0]for p in (old,new))
    assert fingerprint(n0)==design['parent'] and fingerprint(n1)==design['net']
    print('Compare',c,flush=True)
    front={}
    for i,v in STUDIES.items():
        if v[0]!=c:continue
        f=compare(n0,n1,i)
        a,b=f['before'],f['after']
        assert b['rawError']['mean']<a['rawError']['mean']
        key='localError'
        assert b[key]['mean']<a[key]['mean'] and b['tipError']['mean']<a['tipError']['mean']
        print('Front',i,*[round(t[k]['mean'],3) for k in (key,'rawError')for t in (a,b)],flush=True)
        f.update(axis=v[-1],base=BASE[i])
        front[str(i)]=f
    other=compare_existing(c,old,new)
    flank=side((n0,n1)) if c=='A526'else None
    if flank:
        assert flank['after']['local']['mean']<flank['before']['local']['mean']*.45
    return dict(front=front,flank=flank,previousViews=other,source=design['sha256'],
                record=digest(root/'Checks'/(c+'-Planform.json')))


def run(root,photos,mode,codes):
    assert set(codes)==set(DIES) and mode in ('publish','verify','test')
    path=root/'Checks'/'NoseStudies.json'
    inputs=references(photos)
    scripts={f.name:digest(f)for f in [Path(__file__),Path(__file__).with_name('forebody_planform_survey.py')]}
    if mode=='verify':
        report=read(path)
        assert report['scripts']==scripts and report['refs']=={str(i):v for i,v in inputs.items()}
        for c in codes:
            section=report['cars'][c]
            assert section['record']==digest(root/'Checks'/(c+'-Planform.json'))
            assert section['source']==verify(root,c)['sha256']
        print('Registration verified',len(inputs),len(codes))
        return
    notes={c:test(root,c) for c in codes}
    proof=dict(cars=notes,refs=inputs,scripts=scripts,excluded={'4':'aft','7':'A525'})
    json.dumps(proof,allow_nan=False)
    if mode=='publish':
        assert not path.exists()
        save(path,proof)
        run(root,photos,'verify',codes)


if __name__=='__main__':
    assert __debug__
    run(Path(sys.argv[1]).resolve(),Path(sys.argv[3]).resolve(),sys.argv[2],sys.argv[4:])
