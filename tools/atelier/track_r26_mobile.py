"""Bind the switchable AMR26 and R26 Bahrain service kits to native and WebGL readers.

The variant has one common and one unique draw. The archived master and all
its measurements are immutable. Recompute indirect light, ground shadows,
proximity field, wet-floor visibility and the body tree from the actual kit.
No second fleet or Blender export is created.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import time

import numpy as np

from edition import ASSETS, TRACK
from grid import GRID
from mobile_geometry import common,unique
from sculpt import model,part_mesh,encode,occlusion
import irradiance as ir
import ray_tree as bv
import floor_light as floor
import wet_floor as wet
import distance_field as field
import track_fit as fit
from track_r26_kit import changes as sideboxes
from track_amr_kit import changes as vents

# Row in the original Track archive, kit receipt stem, source,
# model-specific CAD edits, pieces per side and delivery name.
ASSEMBLIES={
    'R26':(9,'R26-Bahrain','track_r26_kit.py',sideboxes,33,'Atelier.fit'),
    'AMR26':(4,'AMR26-Vents','track_amr_kit.py',vents,33,'AMR26.fit'),
}
HERE=Path(__file__).resolve().parent
PARENTS=fit.FORMATS


def data(ext):
    return (ASSETS/('Atelier.'+ext)).read_bytes()


def signature(piece,vertices):
    return piece.group,piece.name,sha256(np.ascontiguousarray(vertices)).digest()


def service_sources(car,changes,stock,*,finished=True):
    from mobile_geometry import INSTALLED,SURFACE
    for sign in (-1,1):
        for p,q,a,b in changes(car,sign):
            if SURFACE and finished and car.code=='AMR26':
                from forebody_live_seats import SERVICE,paired_source
                if p.name in SERVICE:
                    yield paired_source(car,p,stock)
                    continue
            if not INSTALLED or p.name!='AMR26 raised shoulder':
                yield signature(p,a),q
                continue
            # The removable section ends forward of the new rear pickup.
            # Index on the complete row, including the split edge normals.
            # No nearest-vertex interpolation across a panel split.
            from dataclasses import replace
            shoulder,=(part for part in stock if part.group==p.group and part.name==p.name)
            assert shoulder.kind=='installed'
            src,faces=part_mesh(shoulder)
            lookup={tuple(row):i for i,row in enumerate(src.round(7))}
            assert len(lookup)==len(src)
            moved=np.any(a!=b,axis=1)
            assert np.max(a[moved,0])<1100.
            dst=src.copy()
            keys=np.array([lookup[tuple(row)]for row in a[moved].round(7)])
            assert len(np.unique(keys))==len(keys)
            assert np.allclose(dst[keys],a[moved],rtol=0.,atol=1.e-6)
            dst[keys]=b[moved]
            assert np.array_equal(src[src[:,0]>1100.],dst[dst[:,0]>1100.])
            x,y,z=dst[faces,:3].transpose(1,0,2)
            assert np.all((np.cross(y-x,z-x)*dst[faces,3:6].sum(1)).sum(1)>0)
            yield signature(shoulder,src),replace(shoulder,data=(dst,faces))


def parts(car):
    _,_,_,changes,count,_=ASSEMBLIES[car.code]
    stock=unique(car)
    todo=dict(service_sources(car,changes,stock))
    keys={(g,n) for g,n,_ in todo}
    revised=stock.copy()
    indices={}
    for i,p in enumerate(stock):
        if (p.group,p.name) not in keys:continue
        q=todo.pop(signature(p,part_mesh(p)[0]),None)
        if q is None:continue
        revised[i]=q
        indices[i]=p
    assert not todo and Counter(p.group for p in indices.values())=={3:count,4:count}
    return revised,indices


def target(blocks):
    return b''.join(part for _,part in blocks)


def block(raw,index):
    start,n,faces,stride=fit.HEADER.unpack_from(raw,16*(index+1))
    count=n*16+faces*stride
    return (n,faces,stride),(start,raw[start:start+count+(-count)%16])


def bind(source,details,samples,slot):
    car=GRID[slot]
    common_masks=[]
    order=[]
    shared=model(common(),common_masks,order)
    ir.check_mesh(source,0,shared,order)
    revised,moved=parts(car)
    layout=[]
    masks=common_masks.copy()
    body=model(revised,masks,layout)
    print('Bahrain kit:',len(moved),'pieces',len(body[0]),'vertices',flush=True)
    ao=occlusion(shared,body,car,False,samples,masks)
    layout0,base=block(source,0)
    layout1,old=block(source,slot+1)
    layout2,draw=encode(body,ao,layout=layout)
    assert layout2[0]==layout1[0]
    head=fit.HEADER.pack(0x50444631,2,2,16)+fit.HEADER.pack(48,*layout0)
    head+=fit.HEADER.pack(48+len(base[1]),*layout2)
    blocks=[(None,head),base,(old[0],draw+bytes(-len(draw)%16))]
    raw=target(blocks)
    v0,f0=bv.read_block(source,slot+1)
    v,f=bv.read_block(raw,1)
    assert np.array_equal(v[:,6],v0[:,6]) and f.max()<len(v)
    changed=np.any(v[:,:6]!=v0[:,:6],axis=1)
    offset=0
    allowed=0
    for i,(_,n,_) in enumerate(layout):
        delta=changed[offset:offset+n]
        if i in moved:allowed+=n
        else:assert not delta.any(),(i,revised[i].name)
        offset+=n
    assert offset==len(v) and 15000<changed.sum()<=allowed
    # Independent quantisation check. Coordinates are packed to eighth-mm,
    # normals to signed 16-bit unit components. No substitute indexed hull.
    pos=abs(v[:,:3]/8-body[0][:,:3])
    normals=abs(v[:,3:6]/32767.-body[0][:,3:6])
    assert pos.max()<=.062501 and normals.max()<=.0000154
    assert set(np.unique(v[changed,6]//32))=={3,4}
    delta=v[:,:3].astype(int)-v0[:,:3]
    assert not np.any(v[:,1]<0) and np.max(abs(v[:,2]))<=7600
    details.update(pieces=len(moved),affectedVertices=allowed,changedVertices=int(changed.sum()),
                   changedAO=int(np.count_nonzero(v[:,7]!=v0[:,7])),triangles=len(f),
                   originalTriangles=len(f0),maxMovementMM=round(float(np.max(np.linalg.norm(delta,axis=1))/8),5),
                   coordinateErrorMM=round(float(pos.max()),7),normalError=round(float(normals.max()),9))
    return blocks,shared,body,masks


def lighting(blocks,header,mesh,shared,body,masks,stats,slot):
    car=GRID[slot]
    blob=target(blocks)
    start=time.monotonic()
    baked,light=ir.bake_assembly(car,shared,body,masks,32,96)
    assert (light[1]>.001).all() and (light[2]<ir.LIMITS).all()
    offsets=[fit.HEADER.unpack_from(mesh,(i+1)*16)[1] for i in range(slot+2)]
    base=48+4*(slot*offsets[0]+sum(offsets[1:-1]))
    assert len(baked)==4*(offsets[0]+offsets[-1])
    print('Light',round(time.monotonic()-start,1),'s',flush=True)
    result={'light':[(None,fit.HEADER.pack(0x314C5441,1,len(blob),1)+header),(base,baked)]}
    stats['illumination']=light.tolist()
    def ground():
        scene,shape=floor.assembly(0,blob,car=car)
        total,blocked=floor.exposure(scene,floor.slab(),16)
        ambient=floor.horizon(scene,floor.slab(),112)
        assert shape is not None
        return floor.encode(total,blocked,ambient).tobytes()
    for ext,mod,dims,channels,builder in (
        ('field',field,field.DIMS,1,lambda:field.field(car,shared,body)),
        ('wet',wet,(wet.WIDTH,wet.HEIGHT,wet.DEPTH),4,lambda:wet.visibility(shared,body,car)),
        ('shade',floor,(floor.WIDTH,floor.HEIGHT,floor.DEPTH),4,ground)):
        start=time.monotonic()
        sample=builder()
        src=data(ext)
        assert len(sample)==int(np.prod(dims))*channels
        assert struct.unpack_from('<5I',src)==(mod.MAGIC,11,*dims)
        head=struct.pack('<5I',mod.MAGIC,1,*dims)+header
        base=52+slot*len(sample)
        changed=np.count_nonzero(np.frombuffer(src,'u1',count=len(sample),offset=base)!=np.frombuffer(sample,'u1'))
        assert 0<changed<len(sample)
        stats[ext+'ChangedBytes']=int(changed)
        result[ext]=[(None,head),(base,sample)]
        print(ext,changed,round(time.monotonic()-start,1),'s',flush=True)
    return result


def trees(raw,signature,stats,slot):
    car=GRID[slot]
    src=data('rays')
    prefix=fit.HEADER.pack(bv.MAGIC,1,3,bv.WIDTH)+signature
    directory=b''
    writes=[]
    stats['trees']=[]
    for j,(label,v,f,ids) in enumerate(bv.chunks(raw,grid=[car])):
        root=j if j<2 else slot+2
        start,n,slots,faces=fit.HEADER.unpack_from(src,48+16*root)
        if j<2:
            assert faces==len(ids)
            b=src[start:start+n]
        else:
            t=bv.Tree(v,f,ids)
            slots=t.texels
            b=bytes(t.data)
            assert t.depth<64
        at=96+sum(len(b0) for _,b0 in writes)
        directory+=fit.HEADER.pack(at,len(b),slots,len(ids))
        writes.append((start,b))
        stats['trees'].append(dict(key=label,texels=slots,triangles=len(ids)))
    rows=bv.capacity(raw,stats['trees'])//bv.WIDTH
    assert 0<rows<=bv.WIDTH
    stats['rows']=rows
    return [(None,prefix+directory),*writes]


def publish(path,body):
    if path.is_file() and path.read_bytes()==body:return
    tmp=path.with_suffix(path.suffix+'.pending')
    with tmp.open('xb') as f:f.write(body)
    tmp.replace(path)


def generate(root,model='R26',*,basis=None):
    if not TRACK or not __debug__:raise ValueError('Use Track with assertions enabled')
    slot,kit_name,src,_,_,out=ASSEMBLIES[model]
    assert GRID[slot].code==model
    # The input kit may live in an immutable baseline. Keep Drive reports local.
    meta=(basis or root)/'Checks'/(kit_name+'.json')
    kit=json.loads(meta.read_bytes())
    assert kit['source'][src]==sha256((HERE/src).read_bytes()).hexdigest()
    anchors=('track_r26_mobile.py','track_fit.py',src,'ray_tree.py','irradiance.py',
             'distance_field.py','floor_light.py','wet_floor.py','sculpt.py','compact_faces.py')
    stats=dict(schema=1,model=model,slot=slot,kit=sha256(meta.read_bytes()).hexdigest(),
               sources={p:sha256((HERE/p).read_bytes()).hexdigest() for p in anchors})
    mesh=data('mesh')
    digest=sha256(mesh).digest()
    for key in PARENTS[1:]:
        start=16 if key in ('light','rays') else 20
        assert data(key)[start:start+32]==digest
    draw,shared,body,masks=bind(mesh,stats,128,slot)
    raw=target(draw)
    signature=sha256(raw).digest()
    result={'mesh':draw}
    result.update(lighting(draw,signature,mesh,shared,body,masks,stats,slot))
    del mesh,shared,body,masks
    result['rays']=trees(raw,signature,stats,slot)
    packed=fit.encode(data,result,slot)
    stats['archives']={k:dict(old=old,new=new,instructions=n,source=source.hex(),target=digest.hex())
               for k,(_,n,old,new,source,digest) in fit.records(packed,slot).items()}
    stats.update(size=len(packed),sha256=sha256(packed).hexdigest())
    print(model,stats['changedVertices'],'changed vertices',stats['rows'],'rows',len(packed),'bytes',flush=True)
    (root/'Checks').mkdir(exist_ok=True)
    publish(ASSETS/out,packed)
    publish(root/'Checks'/(model+'-Drive.json'),(json.dumps(stats,indent=2)+'\n').encode('utf8'))


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('track',type=Path)
    ap.add_argument('--car',choices=ASSEMBLIES,default='R26')
    ap.add_argument('--basis',type=Path,help='Read-only directory containing the original Checks kit')
    cli=ap.parse_args()
    generate(cli.track,cli.car,basis=cli.basis)
