"""Generate the sparse two-sided radiator collar patch and the rolling white fixture."""
from pathlib import Path
import sys
import numpy as np

from forebody_cowl import entry
from forebody_inlet import CODE, IDS, apply
from forebody_wall_fit import setup
from forebody_inlet_fit import read, digest, save, verify, fingerprint
from forebody_wall_packet import archive, gypsum


def paint(c, before, after):
    from forebody_front_package import panels
    source, result = panels(c,before), panels(c,after)
    assert source.keys()==result.keys()
    delta = {}
    for key, (p,f) in source.items():
        q,g = result[key]
        assert np.array_equal(f,g) and p.shape==q.shape
        ids = np.flatnonzero((p!=q).any(axis=1)).astype('i')
        if not len(ids):
            continue
        assert np.array_equal(p[:,6:],q[:,6:])
        assert 0 < len(ids) < len(p)
        data = dict(dims=np.asarray([len(p),len(f)],'i'), ids=ids,
                    old=p[ids,:3], new=q[ids,:3], prior=p[ids,3:6], normal=q[ids,3:6])
        delta.update({key+'_'+name:v for name,v in data.items()})
    keys = {q.split('_')[0] for q in delta}
    assert keys=={str(g)+'-'+m for m in ('paint','0','8') for g in (3,4)}
    print('Inlet vertices', {k:len(delta[k+'_ids']) for k in sorted(keys)}, flush=True)
    return delta


def run(root, work):
    from forebody_inlet_optics import survey
    setup(root)
    log=root/'Checks'/(CODE+'-Inlet.json')
    rec=read(log)
    verify(rec,root)
    c,old,_=entry(CODE)
    new=apply(old)
    for row in rec['items']:
        i=row['local']
        assert row['parent']==fingerprint(old[i].data[0]) and row['net']==fingerprint(new[i].data[0])
    registered=survey((work/'pack'/'Atelier.mesh').read_bytes(),c,old,new,work/'checks',work.parent/'shared'/'reference')
    a,b=registered['before'],registered['after']
    assert all(x>=y for x,y in zip(a['rim'],b['rim'],strict=True))
    for view, (iou,gap,*_) in b['liner'].items():
        assert iou>a['liner'][view][0] and gap<a['liner'][view][1]
    patch=root/(CODE+'-InletPatch.npz')
    clay=work/'profile'/(CODE+'-InletClay.npz')
    delta=paint(c,old,new)
    white=gypsum(c,old,new,IDS)
    for row in rec['items']:
        i=row['local']
        v=float(white[f'{i}_now_V'])
        print(row['id'],v,row['volume'],flush=True)
        assert abs(v/row['volume']-1.)<.004
    archive(patch,delta,False)
    archive(clay,white,True)
    plan=dict(code=CODE,source=rec['sha256'],checks=digest(log),patch=digest(patch),
              white=digest(clay),registered=registered,
              authors={p.name:digest(p) for p in (Path(__file__),Path(__file__).with_name('forebody_inlet_optics.py'))})
    target=work/'checks'/(CODE+'-InletPacket.json')
    if target.exists():
        assert plan==read(target)
    else:
        save(target,plan)
    print('Verified six shells', plan['patch'][:14],flush=True)


if __name__=='__main__':
    run(*(Path(p).resolve() for p in sys.argv[1:]))
