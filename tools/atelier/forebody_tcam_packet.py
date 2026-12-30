"""Fit the rigid optics and pole nets to the previous UV die and indexed clay parts."""
from pathlib import Path
import sys
import numpy as np
from forebody_cowl import entry
from forebody_tcam import CODE, IDS, RIGID, HOUSING, apply, stamp
from forebody_wall_fit import setup
from forebody_arch import read, digest, save
from forebody_tcam_fit import verify
from forebody_tcam_survey import survey
from forebody_wall_packet import archive, gypsum


def paint(c, before, after):
    from forebody_front_package import panels
    source, result = panels(c,before), panels(c,after)
    assert source.keys()==result.keys()
    delta = {}
    for key, (p,f) in source.items():
        q,g = result[key]
        # Keep the previous planar cap fans for the optical hardware.
        # Check the new corner orientations against this exact connectivity.
        assert f.shape==g.shape and p.shape==q.shape
        triangle=q[f,:3].astype('d')
        a,b,c0=triangle.transpose(1,0,2)
        normals=q[f,3:6].astype('d').mean(axis=1)
        face=np.cross(b-a,c0-a)
        if key.startswith('5-'):
            assert np.all(np.sum(face*normals,axis=1)>0.),key
        ids = np.flatnonzero((p!=q).any(axis=1)).astype('i')
        if not len(ids):
            continue
        assert np.array_equal(p[:,6:],q[:,6:])
        assert 0 < len(ids) <= len(p)
        data = dict(dims=np.asarray([len(p),len(f)],'i'), ids=ids,
                    old=p[ids,:3], new=q[ids,:3], prior=p[ids,3:6], normal=q[ids,3:6])
        delta.update({key+'_'+name:v for name,v in data.items()})
    keys = {q.split('_')[0] for q in delta}
    assert keys=={'5-'+m for m in ('paint','0','8','6','7','23')}
    print('Telemetry vertices', {k:len(delta[k+'_ids']) for k in sorted(keys)}, flush=True)
    return delta


def run(root,work):
    setup(root)
    rec=root/'Checks/A526-Tower.json'
    ledger=read(rec)
    verify(root,ledger)
    c,old,_=entry(CODE)
    new=apply(c,old)
    for row in ledger['items']:
        i=row['local']
        assert row['parent']==stamp(old[i]) and row['net']==stamp(new[i])
    test=survey(c,old,new,work)
    delta=paint(c,old,new)
    white=gypsum(c,old,new,IDS)
    errors=[abs(float(white[f'{i}_now_V'])/float(white[f'{i}_before_V'])-1.) for i in RIGID]
    print('Sampled volume deviation',max(errors),flush=True)
    assert max(errors)<.0007
    change=float(white[f'{HOUSING}_now_V'])/float(white[f'{HOUSING}_before_V'])-1.
    assert .01<change<.022
    patch=root/'A526-TowerPatch.npz'
    clay=work/'profile/A526-TowerClay.npz'
    archive(patch,delta,False)
    archive(clay,white,True)
    plan=dict(code=CODE,source=ledger['sha256'],checks=digest(rec),patch=digest(patch),
              white=digest(clay),registered=test,volumeDrift=max(errors),housingVolumeChange=change,
              authors={p.name:digest(p) for p in (Path(__file__),Path(__file__).with_name('forebody_tcam_survey.py'))})
    target=work/'checks/A526-TowerPacket.json'
    if target.exists():
        assert plan==read(target)
    else:
        save(target,plan)
    print('Checked six telemetry fields',plan['patch'][:16],flush=True)


if __name__=='__main__':
    run(*(Path(p).resolve() for p in sys.argv[1:]))
