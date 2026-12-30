"""Sparse RB22 outer shoulder and moving fastener packet. Preserve the printed die."""
from pathlib import Path
import sys
import numpy as np

from forebody_cowl import entry
from forebody_rb_flank import CODE, PANELS, IDS, apply, stamp
from forebody_wall_fit import setup
from forebody_arch import read, digest, save
from forebody_rb_fit import verify
from forebody_wall_packet import archive, gypsum


def paint(c, before, after):
    from forebody_front_package import panels
    source, result = panels(c,before), panels(c,after)
    assert source.keys()==result.keys()
    delta = {}
    for key, (p,f) in source.items():
        q,g = result[key]
        # Keep the previous planar cap fans for rigidly rotated hardware.
        # Check the new corner orientations against this exact connectivity.
        assert f.shape==g.shape and p.shape==q.shape
        triangle=q[f,:3].astype('d')
        a,b,c0=triangle.transpose(1,0,2)
        normals=q[f,3:6].astype('d').mean(axis=1)
        face=np.cross(b-a,c0-a)
        if key.startswith(('3-','4-')):
            assert np.all(np.sum(face*normals,axis=1)>0.),key
        ids = np.flatnonzero((p!=q).any(axis=1)).astype('i')
        if not len(ids):
            continue
        assert np.array_equal(p[:,6:],q[:,6:])
        assert 0 < len(ids) < len(p)
        data = dict(dims=np.asarray([len(p),len(f)],'i'), ids=ids,
                    old=p[ids,:3], new=q[ids,:3], prior=p[ids,3:6], normal=q[ids,3:6])
        delta.update({key+'_'+name:v for name,v in data.items()})
    keys = {q.split('_')[0] for q in delta}
    assert keys=={str(g)+'-'+m for m in ('paint','0','8','6','7') for g in (3,4)}
    print('Inlet vertices', {k:len(delta[k+'_ids']) for k in sorted(keys)}, flush=True)
    return delta


def run(root, work):
    from forebody_rb_sight import survey
    setup(root)
    log=root/'Checks'/(CODE+'-Inlet.json')
    rec=read(log)
    verify(root,rec)
    c,old,_=entry(CODE)
    new=apply(c,old)
    for row in rec['items']:
        i=row['local']
        assert row['parent']==stamp(old[i]) and row['net']==stamp(new[i])
    registered=survey(c,old[42],new[42],work/'checks',work.parent/'shared'/'reference')
    print('Plate',registered,flush=True)
    a,b=registered['before'],registered['after']
    assert b['China'][0]>a['China'][0] and b['Bahrain'][0]>a['Bahrain'][0]
    assert abs(b['Side'][2])<2. and abs(b['Side'][3])<2.5
    assert .75<b['China'][1]<1.16
    patch=root/(CODE+'-InletPatch.npz')
    clay=work/'profile'/(CODE+'-InletClay.npz')
    delta=paint(c,old,new)
    white=gypsum(c,old,new,IDS)
    variance=[]
    for row in rec['items']:
        i=row['local']
        v=float(white[f'{i}_now_V'])
        if i in PANELS:
            print(row['id'],v,row['volume'],flush=True)
            assert abs(v/row['volume']-1.)<.004
        else:
            # Polygonal threads are intentional. For rigid re-seating,
            # compare both sampled volumes, not an analytic round cylinder.
            before=float(white[f'{i}_before_V'])
            # At 600 mm from the origin a float32 coordinate has a
            # 61 nm ULP, appreciable on the 0.27 mm hex recess. Check
            # the actual rigid motion in double precision independently.
            a,b=old[i],new[i]
            if a.kind=='rod':
                assert a.data[2:]==b.data[2:]
                assert abs(np.linalg.norm(a.data[0]-a.data[1])-np.linalg.norm(b.data[0]-b.data[1]))<1.e-7
            else:
                from scipy.spatial.distance import pdist
                first,last=[pdist(p.data[0].reshape(-1,3)) for p in (a,b)]
                assert np.max(abs(first-last))<1.e-7
            variance.append(abs(v/before-1.))
            assert variance[-1]<.0006,(i,v,before)
    print('Peak sampled fastener volume delta',max(variance),flush=True)
    archive(patch,delta,False)
    archive(clay,white,True)
    plan=dict(code=CODE,source=rec['sha256'],checks=digest(log),patch=digest(patch),
              white=digest(clay),registered=registered,fastenerVolumeError=max(variance),
              authors={p.name:digest(p) for p in (Path(__file__),Path(__file__).with_name('forebody_rb_sight.py'))})
    target=work/'checks'/(CODE+'-InletPacket.json')
    if target.exists():
        assert plan==read(target)
    else:
        save(target,plan)
    print('Verified ten colour islands', plan['patch'][:14],flush=True)


if __name__=='__main__':
    run(*(Path(p).resolve() for p in sys.argv[1:]))
