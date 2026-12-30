"""Sparse manufacturing change set from Track panels to the linked studio.
Run with ATELIER_SERIES=track, using the same geometry as STEP and mobile.
Transient .npz files live in the existing scratch directory. No image data.
"""
import os
from argparse import ArgumentParser
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
os.environ.setdefault('ATELIER_SERIES','track')
import numpy as np
from forebody_mould import use
from grid import GRID
import glb


def panel_arrays(c,variant):
    with use(variant):
        return arrays(list(glb.panels(c)))


def category(p):
    return ('tire' if p.mat==5 else 'paint') if p.uv is not None else p.mat


def arrays(items):
    blocks=defaultdict(list)
    for p in items:
        blocks[str(p.group)+'-'+str(category(p))].append((p.v,p.f))
    def flatten(entries):
        offsets=np.cumsum([0]+[len(v)for v,_ in entries[:-1]])
        pos=np.vstack([v for v,_ in entries])[:,[0,2,1,3,5,4]]
        pos[:,[1,4]]*=-1
        return pos,np.vstack([f.astype('i')+offset for (_,f),offset in zip(entries,offsets)]).astype('i')
    return {k:flatten(items)for k,items in blocks.items()}


def changes(c):
    return sparse(panel_arrays(c,'detail'),panel_arrays(c,'volume'))


def sparse(old,now):
    assert old.keys()==now.keys()
    data={}
    for key,(v,f) in now.items():
        u,g=old[key]
        assert (u.shape,g.shape)==(v.shape,f.shape),(key,u.shape,v.shape,g.shape,f.shape)
        delta=np.flatnonzero((v!=u).any(1))
        retessellated=np.flatnonzero((f!=g).any(1))
        if not len(delta) and not len(retessellated):continue
        assert np.isfinite(v).all()
        # Symmetric brake shrouds can have equal vertex and triangle counts.
        # Disambiguate by the original, unrounded vertex positions in the file.
        stem=f'{len(v)}x{len(f)}_{key}'
        assert len(delta)>0,stem
        data[stem]=np.column_stack((delta,u[delta,:3],v[delta])).astype('f')
        if len(retessellated):
            data[stem+'_caps']=np.column_stack((retessellated,f[retessellated])).astype('i')
        data[stem+'_hash']=np.frombuffer(sha256(np.ascontiguousarray(v[:,:3])).digest(),np.uint8)
        data[stem+'_faces']=np.frombuffer(sha256(f).digest(),np.uint8)
    return data


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('cars',nargs='*')
    args=parser.parse_args()
    assert args.directory.is_dir()
    choices={c.code.replace(' ','-'):c for c in GRID}
    for code in args.cars or choices:
        data=changes(choices[code])
        out=args.directory/(code+'-tub.npz')
        np.savez_compressed(out,**data)
        fields=[v for k,v in data.items() if k.count('_')==1]
        print(code,len(fields),'batches',sum(len(v)for v in fields),'changes',out.stat().st_size,flush=True)


if __name__=='__main__':
    main()
