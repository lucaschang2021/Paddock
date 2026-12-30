"""Tessellate and bake the eleven offline display models. Run from any directory."""
import argparse
from pathlib import Path
import math
import struct
import time

import numpy as np

from mobile_geometry import common as shared, unique as specific
from geometry import sample, cap, unit
from grid import GRID

from edition import ASSETS, TRACK


def strip(p,n):
    count,around = p.shape[:2]
    ids = np.arange(count*around).reshape(count,around)
    ids = np.column_stack((ids,ids[:,0]))
    a,b,c,d = ids[:-1,:-1],ids[:-1,1:],ids[1:,1:],ids[1:,:-1]
    return p.reshape(-1,3), n.reshape(-1,3), np.stack([a,b,c,c,d,a],axis=-1).reshape(-1,3)


def recess_fan(rim,normal):
    """Use an existing rim vertex common to both display and source caps."""
    n=len(rim)
    i=np.arange(n)[:,None,None]
    steps=np.arange(1,n-1)
    pattern=np.column_stack((np.zeros(n-2,dtype='i'),steps,steps+1))
    fans=(i+pattern)%n
    def areas(points):
        a,b,c=np.moveaxis(points[fans],2,0)
        return np.cross(b-a,c-a)@normal
    grade=np.minimum(areas(rim),areas(np.rint(rim*8.)*.125)).min(axis=1)
    if max(grade)<=0.:
        raise ValueError('Rim requires a non-fan triangulation')
    return fans[grade.argmax()]


def part_mesh(piece):
    if piece.kind=='installed':
        # Packed car only. The STEP and print paths keep the manufactured parts.
        return piece.data
    if piece.kind=='machined':
        from track_plank import part_mesh as skim
        return skim(piece)
    p,n,closed = sample(piece)
    vertices,faces = [],[]
    count = 0

    def append(pos,norm,triangles,m):
        nonlocal count
        vertices.append(np.column_stack((pos,norm,np.full(len(pos),piece.group*32+m))))
        faces.append(triangles+count)
        count += len(pos)

    start = 0
    for limit,mat in piece.lining:
        end = limit*piece.data[1]
        append(*strip(p[start:end+1],n[start:end+1]),mat)
        start = end
    pos,norm,tri = strip(p[start:],n[start:])
    if piece.kind=='lathe' and not piece.data[-1]:
        tri = tri.reshape(-1,p.shape[1]*2,3)[::2].reshape(-1,3)
    append(pos,norm,tri,piece.material)
    if closed:
        for j,factor in ((0,-1),(-1,1)):
            rim = p[j]
            if piece.name in ("Mirror glass","Mirror back seal"):
                # The four exactly collinear knots of the ruled optical face
                # must survive 1/8 mm packing without clipping zero-area ears.
                normal=unit(np.cross(rim,np.roll(rim,-1,axis=0)).sum(axis=0))
                triangles=recess_fan(rim,normal)
            else:
                triangles, normal = cap(rim)
            if piece.packed_fan or (j==0 and piece.name=='Survival cell and nose' and (piece.lining or piece.seams)):
                triangles=recess_fan(rim,normal)
            if j==0:
                triangles = triangles[:,::-1]
            mat = piece.lining[0][1] if j==0 and piece.lining else piece.material
            append(rim, np.broadcast_to(normal*factor,rim.shape), triangles, mat)
    v = np.vstack(vertices)
    f = np.vstack(faces)
    # Use the signed volume to orient inner walls, reflected and revolved parts.
    aa,bb,cc = (v[f,:3]-v[0,:3]).transpose(1,0,2)
    volume = (np.cross(aa,bb)*cc).sum()/6
    if not np.isfinite(v).all() or abs(volume)<.001:
        raise ValueError(f'Invalid volume for {piece.name}: {volume}')
    if volume<0:
        f = f[:,::-1]
        v[:,3:6] *= -1
    return v,f


def combine(meshes):
    v,f = [],[]
    start = 0
    for rows,faces in meshes:
        v.append(rows)
        f.append(faces+start)
        start += len(rows)
    return np.vstack(v).astype(np.float32),np.vstack(f).astype(np.uint32)


def model(pieces,shadow_mask=None,layout=None):
    meshes = []
    for p in pieces:
        try:
            meshes.append(part_mesh(p))
            if layout is not None:
                v,f=meshes[-1]
                layout.append((p.name,len(v),len(f)))
            if shadow_mask is not None:
                # Pins are smaller than a panel vertex's interpolation area.
                # Let them receive occlusion without projecting a triangle-
                # sized shadow up to 90 mm wide onto the surrounding paint.
                cast = p.name not in ('Panel fastener seat','Panel fastener head','Hex socket',
                                      'Mirror trim screw','Front adjuster bezel','Front adjuster socket')
                shadow_mask.append(np.full(len(meshes[-1][1]),cast))
        except Exception as exc:
            raise ValueError(f'{p.group} / {p.name}') from exc
    return combine(meshes)


def place(rows,car):
    result = rows[:,:3].copy()
    g = rows[:,6].astype(int)//32
    result[(g==8)|(g==9),0] += car.front+1645
    return result


def occlusion(common,variant,car,first,samples,shadow_mask):
    v,f = combine((common,variant))
    begin = 0 if first else len(common[0])
    if not samples:
        return np.ones(len(v)-begin)
    from embreex.rtcore_scene import EmbreeScene
    from embreex.mesh_construction import TriangleMesh
    pos = place(v,car)
    scene = EmbreeScene()
    scene_mesh = TriangleMesh(scene,pos,f[np.concatenate(shadow_mask)].astype('int32'))
    normals = v[begin:,3:6]
    ao = np.zeros(len(normals))
    origin = (pos[begin:]+normals*.85).astype('f')
    # Rotated low discrepancy cosine-weighted hemisphere samples.
    other = np.zeros_like(normals)
    other[:,1] = 1
    other[np.abs(normals[:,1])>.96] = (1,0,0)
    tangent = np.cross(normals,other)
    tangent /= np.linalg.norm(tangent,axis=1,keepdims=True)
    bitangent = np.cross(normals,tangent)
    rotation = np.random.default_rng(128).random((len(normals),1))*math.tau
    for i in range(samples):
        angle = rotation+i*2.39996322973
        r = math.sqrt((i+.5)/samples)
        d = normals*math.sqrt(1-r*r) + r*(tangent*np.cos(angle)+bitangent*np.sin(angle))
        distance = scene.run(origin,d.astype('f'),query='DISTANCE')
        ao += np.clip(1-distance/550,0,1)
    return np.maximum(.185,1-ao/samples)


def encode(mesh,ao,ground=False,layout=None):
    v,f = mesh
    if ground:
        # The same loaded contact plane as the Cycles concrete, in mm.
        pad = np.array([[-4020,2.5,-2210,0,1,0,16],[-4020,2.5,2210,0,1,0,16],
                        [4020,2.5,2210,0,1,0,16],[4020,2.5,-2210,0,1,0,16]])
        v,f = combine((mesh,(pad,np.array([[0,1,2],[2,3,0]]))))
        ao = np.r_[ao,np.ones(4)]
    assert np.max(np.abs(v[:,:3]))<=4095 and f.max()<len(v)
    assert np.allclose(np.linalg.norm(v[:,3:6],axis=1),1,atol=.0001)
    quant = np.column_stack((v[:,:3]*8,v[:,3:6]*32767,v[:,6],ao*32767))
    data = np.rint(quant).astype('<i2')
    if TRACK and layout:
        from compact_faces import display_faces
        parts=[]
        u=w=0
        for name,vertices,faces in layout:
            block=data[u:u+vertices]
            local=f[w:w+faces]-u
            try:
                indices=display_faces(block,local,v[u:u+vertices])
            except ValueError as exc:
                raise ValueError((name,str(exc))) from exc
            parts.append(indices+u)
            u+=vertices
            w+=faces
        assert u==len(data)-4*ground and w==len(f)-2*ground
        if ground:parts.append(f[w:])
        f=np.vstack(parts)
    else:
        # Studio edition uses the original topology.
        p = data[:,:3].astype(np.int64)[f]
        keep = np.any(np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]),axis=1)
        f = f[keep]
    stride = 2 if len(data)<=65535 else 4
    payload = data.tobytes()+f.astype('<u'+str(stride)).tobytes()
    print(f'  {len(data):,} vertices / {len(f):,} triangles / {len(payload)/1e6:.2f} MB',flush=True)
    return (len(data),f.size,stride),payload


def build(target,samples):
    start = time.monotonic()
    fixed = shared()
    shared_shadows = []
    base_parts=[]
    common = model(fixed,shared_shadows,base_parts)
    blocks = []
    for i,car in enumerate(GRID):
        parts = specific(car)
        print(car.code,len(parts)+len(fixed),'solids',flush=True)
        shadows = shared_shadows.copy()
        body_parts=[]
        variant = model(parts,shadows,body_parts)
        ao = occlusion(common,variant,car,i==0,samples,shadows)
        if i==0:
            blocks.append(encode(common,ao[:len(common[0])],True,base_parts))
        blocks.append(encode(variant,ao[-len(variant[0]):],layout=body_parts))
    # One aligned directory record per draw. Entry 0 contains the reusable parts.
    blob = bytearray(16*(1+len(blocks)))
    struct.pack_into('<4I',blob,0,0x50444631,2,len(blocks),16)
    for i,(description,payload) in enumerate(blocks):
        struct.pack_into('<4I',blob,(i+1)*16,len(blob),*description)
        blob.extend(payload)
        blob.extend(bytes(-len(blob)%16))
    target.write_bytes(blob)
    print(f'{target}: {len(blob):,} bytes in {time.monotonic()-start:.1f}s')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--samples',type=int,default=128)
    parser.add_argument('--output',type=Path,default=ASSETS/'Atelier.mesh')
    options = parser.parse_args()
    build(options.output,options.samples)
