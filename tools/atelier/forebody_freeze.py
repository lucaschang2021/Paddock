"""Verify that the final shoe correction has no footprint in immutable parts.

The eighth channel is ambient occlusion and changes with shadow receivers.
The other seven plus every triangle index are audited independently. No
copy of the old native mesh is needed after taking this receipt.
"""
from argparse import ArgumentParser
from pathlib import Path
from hashlib import sha256
import os,numpy as np
os.environ.setdefault('ATELIER_SERIES','track')
from forebody_apron import PARTS,REACH
from forebody_mould import use
from forebody_release import read,save,code,GRID
from edition import ASSETS
from ray_tree import read_block
from sculpt import specific,part_mesh

def fingerprint(raw,c,i):
    v,f=read_block(raw,i)
    active=np.zeros(len(v),dtype=bool)
    has_return=c is not None and code(c) in REACH
    if has_return:
        j=n=0
        for part in specific(c):
            size=len(part_mesh(part)[0])
            if part.name in PARTS:
                assert part.group==1
                active[j:j+size]=True
                n+=1
            j+=size
        assert j==len(v) and n==4
    moved=active[f]
    assert np.all(moved.min(1)==moved.max(1))
    a=moved[:,0]
    def digest(mask,ix):
        h=sha256(v[mask,:7].tobytes())
        h.update(f[ix].tobytes())
        return h.hexdigest()
    return dict(locked=digest(~active,~a),edited=digest(active,a),vertices=len(v),
                frozen=int((~active).sum()),faces=len(f),returnFaces=int(a.sum()))

def run(root,before):
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    binding=sha256(raw).hexdigest()
    path=root/'Checks'/'Stable.json'
    if before:
        assert binding==read(root/'Oblique.json')['mesh']
        if path.is_file():
            assert read(path)['base']==binding
            return
    keys=['Shared']+list(map(code,GRID))
    rows={k:fingerprint(raw,c,i)for i,(c,k)in enumerate(zip([None]+list(GRID),keys))}
    if before:
        save(path,dict(base=binding,original=rows))
        print('Frozen',binding)
        return
    receipt=read(path)
    assert binding!=receipt['base']
    diff=[]
    for k,v in rows.items():
        prior=receipt['original'][k]
        for field in ('vertices','locked','frozen'):
            assert v[field]==prior[field],(k,field)
        if prior['edited']!=v['edited']:diff.append(k)
    assert set(diff)==set(REACH)
    receipt.update(installed=binding,final=rows,updated=diff)
    save(path,receipt)
    print(sum(v['frozen']for v in rows.values()),'fixed;',sum(v['vertices']-v['frozen']for v in rows.values()),'in returns')

if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('--before',action='store_true')
    a=p.parse_args()
    with use('equipped'):run(a.root,a.before)
