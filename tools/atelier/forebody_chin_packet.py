"""Sparse paint transfer and five re-imported metal/carbon bodies for A526."""
from pathlib import Path
from dataclasses import replace
import sys

import numpy as np
from forebody_arch import save
from forebody_wall_packet import archive, gypsum
from forebody_wall_fit import setup, inputs, digest, read
from forebody_chin import apply, CODE, IDS, GUIDES
from forebody_datum import fitted

HERE = Path(__file__).resolve().parent


def paint(car, old, new):
    from forebody_front_package import panels
    a, b = panels(car,old), panels(car,new)
    assert a.keys() == b.keys()
    fields = {}
    for name, (v,f) in a.items():
        p,t = b[name]
        assert v.shape == p.shape and f.shape == t.shape, name
        ids = np.flatnonzero(np.any(v != p,axis=1)).astype('i')
        corners = np.flatnonzero(f.ravel()!=t.ravel()).astype('i')
        if not len(ids):
            assert not len(corners)
            continue
        assert name.startswith('0-')
        block = dict(ids=ids, old=v[ids,:3], new=p[ids,:3], prior=v[ids,3:6], normal=p[ids,3:6],
                     dims=np.array([len(v),len(f)],'i'))
        if len(corners):
            block.update(corners=corners,oldCorner=f.ravel()[corners],newCorner=t.ravel()[corners])
        print('Paint',name,len(ids),len(corners),flush=True)
        fields.update({name+'_'+k:x for k,x in block.items()})
    assert '0-paint_ids' in fields
    return fields


def fine(parts):
    out=parts.copy()
    v, a, b = parts[0].data
    out[0] = replace(parts[0],data=(v,a*2,b*2))
    for j in IDS[1:]:
        p = parts[j]
        assert p.kind=='rod'
        out[j] = replace(p,data=(*p.data[:4],max(72,p.data[4]*4)))
    return out


def clay_skin(part):
    """The renderer uses float coordinates and smooth analytic rim normals.

    The display cap uses one of the old rim vertices for a fan. The 160-sample
    clay nose is too dense to quantize the same fan at 0.125 mm. Triangulate
    each planar ending in its own domain and test both windings in float32.
    The mobile model retains its original tessellator and packing checks.
    """
    from geometry import sample, cap
    from sculpt import strip
    net = part.data[0]
    rings, normals, closed = sample(replace(part,data=(net,18,5)))
    assert closed and part.seams and not part.lining
    xyz, axis, outside = strip(rings, normals)
    pos, vectors, faces = [xyz], [axis], [outside]
    for j, sign in ((0,-1),(-1,1)):
        rim = rings[j]
        tris, n = cap(rim)
        if not j:
            # A central pole keeps the multitude of tiny perimeter steps
            # at the convex tip away from nearly collinear ear triangles.
            size = len(rim)
            ids = np.arange(size)
            tris = np.column_stack((np.full(size,size),ids,np.roll(ids,-1)))
            rim = np.vstack((rim, rim.mean(0)))
            tris = tris[:, ::-1]
        a,b,c = rim.astype('f')[tris].transpose(1,0,2)
        assert np.min(np.cross(b-a,c-a)@(sign*n)) > 0.
        faces.append(tris+sum(len(x) for x in pos))
        pos.append(rim)
        vectors.append(np.broadcast_to(sign*n,rim.shape))
    v = np.column_stack((np.vstack(pos),np.vstack(vectors),np.full(sum(map(len,pos)),part.material)))
    f = np.vstack(faces)
    a,b,c = (v[f,:3]-v[0,:3]).transpose(1,0,2)
    if np.sum(np.cross(a,b)*c)<0:
        f = f[:,::-1]
        v[:,3:6] *= -1
    return replace(part,kind='installed',data=(v,f))


def clay(car, old, new, root, record):
    from forebody_chin_fit import ALL, KIT, reimport
    from forebody_service_packet import finish
    first, last = fine(old), fine(new)
    last[0] = clay_skin(new[0])
    data = gypsum(car,first,last,ALL)
    solids = reimport(root/record['file'],car,record['items'],**KIT)
    registry = {}
    for row in record['items']:
        i = row['local']
        tag = str(i)+'_now_'
        if not i:
            error = abs(float(data[tag+'V'])/row['volume']-1.)
            assert error < .0032
            registry[str(i)] = dict(vertices=len(data[tag+'P']), faces=len(data[tag+'S']), error=error)
            continue
        result,(v,f,n,_) = finish(solids[i], i in GUIDES)
        assert not result['fallbackCount'] and abs(result['exact']/row['volume']-1.) < 2.e-6
        ns = n.astype('d').reshape(-1,3)/32767.
        ns /= np.linalg.norm(ns,axis=1,keepdims=True)
        levels = np.unique(data[tag+'M'])
        assert len(levels) == 1
        points = v.astype('d')+np.array(result['origin'])
        points[:,0] -= car.front
        assert points[:,2].min() > 75.
        for k,array in zip('PFNSMV',(points*.001,f.ravel(),ns,np.full(len(f),3,'i'),
                                    np.full(len(f),levels[0]),result['mesh']),strict=True):
            data[tag+k] = np.asarray(array)
        registry[str(i)] = dict(faces=len(f),vertices=len(v),error=result['error'])
        print('Match STEP',i,len(f),flush=True)
    return data, registry


def run(root, work):
    setup(root)
    from forebody_chin_fit import verify, signature
    src = root/'Checks/A526-Chin.json'
    record = verify(root, read(src))
    car, _, stock, _ = inputs(root,CODE)
    old = fitted(CODE,stock)
    new = apply(car,old,pose=record['fit'])
    for row in record['items']:
        i = row['local']
        assert signature(old[i])==row['parent'] and signature(new[i])==row['net']
    fields = paint(car,old,new)
    white, stats = clay(car,old,new,root,record)
    patch = root/'A526-ChinPatch.npz'
    blank = work/'profile/A526-ChinClay.npz'
    archive(patch,fields,False)
    archive(blank,white,True)
    authors = {k:digest(HERE/k) for k in (Path(__file__).name,'forebody_service_packet.py',
                                         'forebody_joint_mesh.py','forebody_front_package.py')}
    plan = dict(code=CODE, source=record['sha256'], checks=digest(src), patch=digest(patch),
                white=digest(blank), clay=stats, authors=authors,
                lanes=sorted(k.partition('_')[0] for k in fields if k.endswith('_dims')))
    target = work/'checks/A526-ChinPacket.json'
    if target.exists():
        assert read(target)==plan
    else:
        save(target,plan)
    print('Packed', plan['lanes'], sum(r['faces'] for r in stats.values()),flush=True)


if __name__ == '__main__':
    run(*(Path(p).resolve() for p in sys.argv[1:]))
