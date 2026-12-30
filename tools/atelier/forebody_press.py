"""Re-project the circuit inks onto the installed forebody.

The signed-off studio mesh shares the archived 8192 px UV layout. Retain its
islands, film masks, extra UV channels and paint variants. Rasterize the
actual replacement positions and normals, not a displacement of old ink.
"""
import os
from pathlib import Path
from argparse import ArgumentParser
from collections import defaultdict
import struct
import json
os.environ.setdefault('ATELIER_SERIES','track')
import numpy as np

from forebody_mould import use
from forebody_panels import category,arrays,panel_arrays,sparse
from grid import GRID
import glb


def packing(car,items,edge):
    """Reproduce the signed-off UV seams even without a prior GLB on disk.

    The linked Blender library shares the original UV set. Construct it from
    the old control nets. The circuit bake uses the installed XYZ + normals.
    """
    from forebody_mould import use
    with use('archive'):
        originals=list(glb.panels(car))
        glb.pack(originals,edge)
    from forebody_mould import selected
    tail=items[len(originals):]
    if selected()=='equipped':
        # The separate unpainted instrument pair has no atlas islands.
        assert len(tail)==7 and all(p.uv is None and p.group==0 for p in tail)
    else:
        assert not tail
    for a,b in zip(originals,items[:len(originals)],strict=True):
        assert (a.group,a.mat,len(a.v))==(b.group,b.mat,len(b.v))
        # The cap diagonals can flip when the closed end is refitted.
        # The UV set depends on the vertex order, not those diagonals.
        assert a.f.shape==b.f.shape and a.f.max()==b.f.max()
        assert (a.uv is None)==(b.uv is None)
        if b.uv is not None:
            assert a.uv.shape==b.uv.shape
            b.uv=a.uv


def register(c,items,reference):
    base=reference/(c.code.replace(' ','-')+'.glb')
    with base.open('rb') as f:
        magic,version,n,length,chunk=struct.unpack('<4sIII4s',f.read(20))
        assert magic==b'glTF' and version==2 and chunk==b'JSON' and n==base.stat().st_size
        doc=json.loads(f.read(length))
        assert doc['asset']['extras']['code']==c.code
        first=28+length
        def read(i):
            a=doc['accessors'][i]
            buf=doc['bufferViews'][a['bufferView']]
            w={'SCALAR':1,'VEC2':2,'VEC3':3}[a['type']]
            dt={5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
            assert not buf.get('byteStride') and not a.get('sparse')
            f.seek(first+buf.get('byteOffset',0)+a.get('byteOffset',0))
            return np.fromfile(f,dtype=dt,count=a['count']*w).reshape(-1,w)
        old={}
        for i,mesh in enumerate(doc['meshes']):
            pools=defaultdict(list)
            for panel in items:
                if panel.group==i:pools[category(panel)].append(panel)
            for (kind,parts),primitive in zip(pools.items(),mesh['primitives'],strict=True):
                attr=primitive['attributes']
                pos=read(attr['POSITION'])
                normal=read(attr['NORMAL'])
                g=read(primitive['indices']).reshape(-1,3).astype('i')
                assert len(pos)==sum(len(p.v)for p in parts)
                assert len(g)==sum(len(p.f)for p in parts)
                v=np.column_stack((pos,normal))[:,[0,2,1,3,5,4]]
                v[:,[1,4]]*=-1
                old[str(i)+'-'+str(kind)]=v,g
                if kind not in ('paint','tire'):
                    assert 'TEXCOORD_0' not in attr
                    continue
                k=0
                uv=read(attr['TEXCOORD_0'])
                for p in parts:
                    assert p.uv is not None
                    p.uv=uv[k:k+len(p.v)]
                    k+=len(p.v)
                assert k==len(uv)
    # The A526 baseline includes its separate signed-off mouth, pylons
    # and hardware. Its underlying studio UV layout remains unchanged.
    return panel_arrays(c,'detail') if c.id=='alpine' else old


def plates(c,reference,work,folder,final):
    code=c.code.replace(' ','-')
    print('Forming',code,flush=True)
    with use('volume'):
        items=list(glb.panels(c))
        old=register(c,items,reference)
        patches=sparse(old,arrays(items))
        print('Changed',len([k for k in patches if k.count('_')==1]),'batches',flush=True)
        np.savez_compressed(work/(code+'-tub.npz'),**patches)
        idx=GRID.index(c)
        if final:
            print('Circuit and optional paint sets',code,flush=True)
            glb.write_panels(idx,c,final,folder,8192,items,True)
        else:
            print('Trial atlas',code,flush=True)
            glb.bake(folder,idx,items,8192,c,[])
            for name in ('circuit','circuit-rm'):
                (folder/(name+'.png')).replace(work/(code+'-'+name+'.png'))


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('reference',type=Path)
    p.add_argument('work',type=Path)
    p.add_argument('bake',type=Path)
    p.add_argument('codes',nargs='+')
    p.add_argument('--final',type=Path)
    args=p.parse_args()
    if args.final:
        assert args.final.resolve()!=args.reference.resolve()
        args.final.mkdir(exist_ok=True,parents=True)
    lookup={c.code.replace(' ','-'):c for c in GRID}
    with glb.bake_space(args.work,args.bake) as folder:
        for code in args.codes:
            try:
                plates(lookup[code],args.reference,args.work,folder,args.final)
            finally:
                glb.release_maps(folder)
            assert not any(folder.iterdir())
            print('Complete',code,flush=True)


if __name__=='__main__':
    main()
