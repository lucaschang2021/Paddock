"""Mobile Sakhir option. Preserve all unmodified draw spans and derive all six archives."""
from hashlib import sha256
from pathlib import Path
import json
import struct
import numpy as np
import track_r26_mobile as t
from geometry import Piece, sample
from sculpt import strip, recess_fan
from forebody_sakhir import stock, blade

HERE=Path(__file__).resolve().parent
ROWS={'RB22':3,'VF-26':8}


def seats(pieces):
    """Use the same 1/8 mm shell the mobile viewer can actually see."""
    from embreex.rtcore_scene import EmbreeScene
    from embreex.mesh_construction import TriangleMesh
    support=[p for p in pieces if p.name in ('Roll hoop intake','Engine cowling')]
    assert len(support)==2
    v,f=t.model(support)
    q=np.rint(v[:,:3]*8)*.125
    scene=EmbreeScene()
    hull=TriangleMesh(scene,np.ascontiguousarray(q*.001,'f'),f.astype('i'))
    def distance(xy,sign):
        assert hull is not None
        xy=np.asarray(xy).reshape(-1,2)
        o=np.column_stack((xy,np.full(len(xy),300.*sign)))
        d=np.tile([0.,0.,-sign],(len(xy),1)).astype('f')
        span=300.-1000.*scene.run(np.ascontiguousarray(o*.001,'f'),d,query='DISTANCE')
        assert np.all((span>75.)&(span<165.)),(span.min(),span.max())
        return span.astype(float)
    return distance


def aligned(skin, distance, sign):
    """Pull the skirt to the installed shell and keep its cap below the visible skin.

    The STEP halves are flush. The mobile seam uses a small underlap instead,
    so rounding the two independent shells to 0.125 mm cannot open a slit.
    """
    from forebody_checks import mesh_verify
    p,_,closed=sample(skin)
    assert closed and p.shape==(11,56,3)
    vertices,faces=t.part_mesh(skin)
    n=vertices[:p.size//3,3:6].reshape(p.shape)
    height=p[:,0,2]*sign
    assert np.allclose(p[:,:,2]*sign,height[:,None])
    def at(z):
        span=np.broadcast_to(z,(56,))
        i=np.clip(np.searchsorted(height,span)-1,0,len(height)-2)
        f=((span-height[i])/(height[i+1]-height[i]))[:,None]
        j=np.arange(56)
        def lerp(q):
            return q[i,j]*(1.-f)+q[i+1,j]*f
        normal=lerp(n)
        return lerp(p),normal/np.linalg.norm(normal,axis=1,keepdims=True)

    # Follow each generator, including chord and incidence. A common z-plane
    # on the inner edge pierces the opening on one side of the Haas.
    z=np.full(56,131.)
    for _ in range(12):
        z=distance(at(z)[0][:,:2],sign)-.74
    root=at(z)[0]
    residual=distance(root[:,:2],sign)-z
    assert abs(residual-.74).max()<.011
    stop=height[3]
    rows=[at(z+(stop-z)*a) for a in (0.,.022,.074,.19,.36,.58,.80,1.)]
    rows.extend((p[i],n[i]) for i in range(4,len(p)))
    assert len(rows)==15
    side,normal,tri=strip(*map(np.array,zip(*rows)))
    if np.cross(side[tri[0,1]]-side[tri[0,0]],side[tri[0,2]]-side[tri[0,0]])@normal[tri[0,0]]<0:
        tri=tri[:,::-1]

    # Bury the back face against the local shell instead of running a
    # flat closing disk through the duct. The ring budget preserves RB22's
    # following vertex indices exactly, including the whole camera assembly.
    center=root[:,:2].mean(0)
    back=[]
    for scale in np.linspace(1.,.27,9):
        xy=center+(root[:,:2]-center)*scale
        radius=distance(xy,sign)-(.74+1.68*min(1.,(1.-scale)*6.))
        back.append(np.column_stack((xy,sign*radius)))
    back[0]=root
    axis=np.array([0.,0.,-sign])
    inner,axes,cells=strip(np.array(back),np.broadcast_to(axis,np.shape(back)))
    def face(q,f):
        a,b,c=q[f].transpose(1,0,2)
        return np.cross(b-a,c-a)
    if (face(inner,cells)[0]@axis)<0:
        cells=cells[:,::-1]
    ring=back[-1]
    if (np.cross(ring,np.roll(ring,-1,axis=0)).sum(0)@axis)>0:
        cap=recess_fan(ring,axis)
    else:
        cap=recess_fan(ring,-axis)[:,::-1]
    cells=np.vstack((cells,cap+len(inner)-len(ring)))
    assert np.all(face(inner,cells)@axis>0.)
    # A shallow crease where the scoop meets the cowl can sit *between*
    # sample rays. Check packed triangles, not just the 56 rim knots.
    def cover(count):
        bary=np.array([(i,j,count-i-j) for i in range(count+1)
                      for j in range(count+1-i)],float)/count
        pts=np.rint(inner*8.)*.125
        sites=np.einsum('na,kaj->knj',bary,pts[cells]).reshape(-1,3)
        depth=distance(sites[:,:2],sign)-sites[:,2]*sign
        return depth.reshape(len(cells),-1)
    for _ in range(3):
        d=cover(16)
        excess=np.maximum(.33-d.min(1),0.)
        if not excess.any():break
        move=np.zeros(len(inner))
        np.maximum.at(move,cells.ravel(),np.repeat(excess+.11*(excess>0),3))
        inner[:,2]-=move*sign
    depth=cover(23)
    print('Back face',sign,depth.min(),depth.max(),flush=True)
    assert depth.min()>.065 and depth.max()<8.
    root=inner[:56]
    side[:56]=root
    outer=vertices[-56:]
    closing=faces[np.all(faces>=len(vertices)-56,axis=1)]-(len(vertices)-56)
    assert len(closing)==54
    u=np.vstack((side,inner,outer[:,:3]))
    w=np.vstack((normal,axes,outer[:,3:6]))
    verts=np.column_stack((u,w,np.full(len(u),160.)))
    polys=np.vstack((tri,cells+len(side),closing+len(side)+len(inner)))
    assert len(verts)==1400 and polys.max()<len(verts)
    item=Piece(skin.name,5,0,'installed',(verts,polys.astype('i')))
    stats=mesh_verify(item,True)
    # Inspect the installed rim after packing, including points between knots.
    edge=np.rint(root*8.)*.125
    sites=np.concatenate([a*edge+(1.-a)*np.roll(edge,1,axis=0) for a in np.arange(16)/16.])
    inside=distance(sites[:,:2],sign)-sites[:,2]*sign
    stats.update(minBite=float(inside.min()),maxBite=float(inside.max()),probes=len(sites),capSamples=depth.size,capMin=float(depth.min()),capMax=float(depth.max()))
    assert inside.min()>.065 and inside.max()<6.
    return item,stats


def wide_splitter(old,wide):
    """Keep the same end fans on the two planar ten-sided sections.

    A different projection can choose another valid fan centre. The
    replaceable moulding needs to share its index buffer with the race car.
    Confirm both caps and every triangle on each coordinate grid.
    """
    _,faces=t.part_mesh(old)
    v,f=t.part_mesh(wide)
    assert old.name==wide.name and len(v)==50 and f.shape==faces.shape==(56,3)
    assert np.array_equal(f[:40],faces[:40])
    for k in (0,1):
        rows=slice(40+8*k,48+8*k)
        ids=np.arange(30+k*10,40+k*10)
        assert np.ptp(v[ids,1])<1.e-9
        for triangles in (f,faces):
            assert np.array_equal(np.unique(triangles[rows]),ids)
    for xyz in (v[:,:3],np.rint(v[:,:3].astype('f')*8)*.125):
        values=[]
        for ix in (f,faces):
            a,b,c=(xyz.astype('d')-xyz[0])[ix].transpose(1,0,2)
            normal=np.cross(b-a,c-a)
            assert np.all((normal*v[ix,3:6].mean(1)).sum(1)>0.)
            values.append(np.einsum('ij,ij->',normal,a)/6.)
        assert values[0]>0. and abs(values[0]-values[1])<.00001
    return Piece(wide.name,wide.group,wide.material,'installed',(v,faces))


def exchange(car,parts):
    at=stock(parts,car.code)
    ids=at or [len(parts),len(parts)+1]
    update=list(parts)
    if car.code=='VF-26':
        from assembly import specific
        from forebody_vf_throat import arch,vane,LIP,LABEL
        from forebody_tcam import stamp
        i,=[i for i,x in enumerate(parts) if x.name=='Roll hoop intake']
        base=specific(car)[LIP]
        assert stamp(parts[i])==stamp(arch(base))
        update[i]=arch(base,True)
        for j,sign in enumerate((-1,1),-2):
            assert parts[j].name==LABEL and stamp(parts[j])==stamp(vane(sign,True))
            update[j]=wide_splitter(parts[j],vane(sign,True,True))
    cast=seats(update)
    reports=[]
    for i,sign in zip(ids,(-1,1),strict=True):
        q,report=aligned(blade(car.code,sign,True),cast,sign)
        if at:
            assert len(t.part_mesh(parts[i])[0])==len(t.part_mesh(q)[0])
            update[i]=q
        else:
            update.append(q)
        report.update(index=i,sign=sign)
        reports.append(report)
    return update,reports


def draw(mesh,stats,slot):
    car=t.GRID[slot]
    common_masks,order=[],[]
    shared=t.model(t.common(),common_masks,order)
    t.ir.check_mesh(mesh,0,shared,order)
    stock_parts=t.unique(car)
    updated,seams=exchange(car,stock_parts)
    changed={q['index'] for q in seams}
    layout=[]
    masks=common_masks.copy()
    body=t.model(updated,masks,layout)
    ao=t.occlusion(shared,body,car,False,128,masks)
    layout0,base=t.block(mesh,0)
    layout1,old=t.block(mesh,slot+1)
    layout2,packed=t.encode(body,ao,layout=layout)
    lead=t.fit.HEADER.pack(0x50444631,2,2,16)+t.fit.HEADER.pack(48,*layout0)
    lead+=t.fit.HEADER.pack(48+len(base[1]),*layout2)
    n0,n1=layout1[0],layout2[0]
    assert layout1[2]==layout2[2]==4 and n0<=n1
    start=old[0]
    blocks=[(None,lead),base,(start,packed[:16*n0])]
    if n1>n0:
        blocks.append((None,packed[16*n0:16*n1]))
    old_v,old_f=t.bv.read_block(mesh,slot+1)
    new_v=np.frombuffer(packed,'<i2',count=n1*8).reshape(-1,8)
    new_f=np.frombuffer(packed,'<u4',offset=16*n1).reshape(-1,3)
    # All following vertex offsets stay fixed in this edition. Triangles
    # are variable-length, so copy their suffix from its original position.
    a=sum(n for _,n,_ in layout[:min(changed)])
    b=a+sum(layout[i][1] for i in changed)
    assert sorted(changed)==[min(changed),min(changed)+1] and b-a==2800
    assert (n0==n1 and car.code=='RB22') or (a==n0 and b==n1 and car.code=='VF-26')
    def split(f):
        i,j=[int((f[:,0]<p).sum()) for p in (a,b)]
        assert np.all(f[:i]<a) and np.all((f[i:j]>=a)&(f[i:j]<b)) and np.all(f[j:]>=b)
        return i,j
    i0,j0=split(old_f)
    i1,j1=split(new_f)
    assert i1==i0 and np.array_equal(old_f[:i0],new_f[:i1])
    assert np.array_equal(old_f[j0:],new_f[j1:])
    permitted=np.zeros(n0,bool)
    permitted[a:b]=True
    sections={}
    if car.code=='VF-26':
        from forebody_vf_throat import LABEL
        assert len(stock_parts)==len(updated)-2
        cursor=0
        for index,(name,count,_) in enumerate(layout[:len(stock_parts)]):
            if name in (LABEL,'Roll hoop intake'):
                sections[str(index)]=dict(part=name,vertices=[cursor,cursor+count])
                permitted[cursor:cursor+count]=True
                assert np.array_equal(old_v[cursor:cursor+count,6],new_v[cursor:cursor+count,6])
                assert np.any(old_v[cursor:cursor+count,:3]!=new_v[cursor:cursor+count,:3])
            cursor+=count
        assert len(sections)==3 and permitted.sum()==3700 and cursor==a==n0
        stats['wideEntry']=sections
    assert np.array_equal(old_v[~permitted,:7],new_v[:n0,:7][~permitted])
    assert np.all(new_v[a:b,6]==160) and new_f.max()<len(new_v)
    assert np.all(new_v[:,1]>=0) and np.max(np.abs(new_v[:,2]))<=7600
    qa=abs(new_v[:,:3]/8.-body[0][:,:3])
    qn=abs(new_v[:,3:6]/32767.-body[0][:,3:6])
    assert qa.max()<=.062501 and qn.max()<=.0000154
    face_base=start+16*n0
    if i1:blocks.append((face_base,new_f[:i1].tobytes()))
    blocks.append((None,new_f[i1:j1].tobytes()))
    if j1<len(new_f):blocks.append((face_base+12*j0,new_f[j1:].tobytes()))
    if len(packed)%16:blocks.append((None,bytes(-len(packed)%16)))
    assert t.target(blocks)[len(lead)+len(base[1]):]==packed+bytes(-len(packed)%16)
    stats.update(assembly=seams,retainedVertices=int(n0-permitted.sum()),retainedTriangles=int(len(new_f)-(j1-i1)),
                 foilVertices=[a,b],foilFaces=[int(i1),int(j1)],oldTriangles=len(old_f),
                 triangles=len(new_f),coordinateErrorMM=float(qa.max()),normalError=float(qn.max()),
                 vertices=n1,originalVertices=n0,parts=len(updated),originalParts=len(stock_parts))
    print(car.code,'All other spans identical',stats['retainedVertices'],stats['retainedTriangles'],flush=True)
    return blocks,shared,body,masks


def lights(parts,digest,mesh,shared,body,masks,stats,slot):
    """The VF-26 has an additional vertex span. Use fitted, not stock, ranges."""
    car=t.GRID[slot]
    blob=t.target(parts)
    baked,light=t.ir.bake_assembly(car,shared,body,masks,32,96)
    assert (light[1]>.001).all() and (light[2]<t.ir.LIMITS).all()
    counts=[t.fit.HEADER.unpack_from(mesh,(j+1)*16)[1] for j in range(slot+2)]
    start=48+4*(slot*counts[0]+sum(counts[1:-1]))
    length=4*(counts[0]+counts[-1])
    assert len(baked)==4*(counts[0]+len(body[0]))>=length
    head=t.fit.HEADER.pack(0x314C5441,1,len(blob),1)+digest
    result={'light':[(None,head),(start,baked[:length])]}
    if len(baked)>length:
        result['light'].append((None,baked[length:]))
    stats['illumination']=light.tolist()
    print(car.code,'Indirect',len(baked),flush=True)

    def lighting_on_floor():
        scene,shape=t.floor.assembly(0,blob,car=car)
        plane=t.floor.slab()
        total,blocked=t.floor.exposure(scene,plane,16)
        ambient=t.floor.horizon(scene,plane,112)
        assert shape is not None
        return t.floor.encode(total,blocked,ambient).tobytes()

    for ext,mod,dims,channels,compute in (
        ('field',t.field,t.field.DIMS,1,lambda:t.field.field(car,shared,body)),
        ('wet',t.wet,(t.wet.WIDTH,t.wet.HEIGHT,t.wet.DEPTH),4,
         lambda:t.wet.visibility(shared,body,car)),
        ('shade',t.floor,(t.floor.WIDTH,t.floor.HEIGHT,t.floor.DEPTH),4,lighting_on_floor)):
        output=compute()
        src=t.data(ext)
        n=len(output)
        assert n==int(np.prod(dims))*channels and struct.unpack_from('<5I',src)==(mod.MAGIC,11,*dims)
        base=52+slot*n
        changed=int(np.count_nonzero(np.frombuffer(src,'u1',offset=base,count=n)!=np.frombuffer(output,'u1')))
        assert changed<n
        stats[ext+'ChangedBytes']=changed
        result[ext]=[(None,struct.pack('<5I',mod.MAGIC,1,*dims)+digest),(base,output)]
        print(car.code,ext,changed,flush=True)
    return result


def author_hashes():
    return {q:sha256((HERE/q).read_bytes()).hexdigest() for q in (
        'track_sakhir_mobile.py','forebody_sakhir.py','forebody_vf_throat.py','track_r26_mobile.py','track_fit.py',
        'ray_tree.py','irradiance.py','distance_field.py','floor_light.py','wet_floor.py',
        'sculpt.py','compact_faces.py','mobile_geometry.py')}


def generate(root,code,report=None):
    from forebody_sakhir_fit import verify,read,digest
    assert __debug__ and t.TRACK
    slot=ROWS[code]
    assert t.GRID[slot].code==code
    kit=root/'Checks'/(code+'-Sakhir.json')
    spec=read(kit)
    verify(root,spec)
    stats=dict(schema=1,code=code,slot=slot,kit=digest(kit),step=spec['sha256'],sources=author_hashes())
    if code=='VF-26':
        stats['entries']={key:digest(root/'Checks'/(code+'-'+key+'.json'))for key in ('Duct','Scoop')}
        assert read(root/'Checks'/(code+'-Scoop.json'))['sha256']==spec['origin']['VF-26-Scoop.step']
    mesh=t.data('mesh')
    sig=sha256(mesh).digest()
    for key in t.PARENTS[1:]:
        at=16 if key in ('light','rays') else 20
        assert t.data(key)[at:at+32]==sig
    parts,shared,body,masks=draw(mesh,stats,slot)
    raw=t.target(parts)
    signature=sha256(raw).digest()
    result={'mesh':parts}
    result.update(lights(parts,signature,mesh,shared,body,masks,stats,slot))
    del mesh,shared,body,masks
    result['rays']=t.trees(raw,signature,stats,slot)
    output=t.fit.encode(t.data,result,slot)
    assert len(output)<t.fit.LIMIT
    stats['archives']={k:dict(old=prev,new=n,instructions=ops,source=src.hex(),target=dst.hex())
            for k,(_,ops,prev,n,src,dst) in t.fit.records(output,slot).items()}
    stats.update(file=code+'.fit',size=len(output),sha256=sha256(output).hexdigest())
    target=(report or root)/'Checks'/(code+'-Change.json')
    t.publish(t.ASSETS/stats['file'],output)
    t.publish(target,(json.dumps(stats,indent=1,allow_nan=False)+'\n').encode('utf8'))
    print('Replayed six archives',code,stats['rows'],'rows',len(output),'bytes',flush=True)


if __name__=='__main__':
    from argparse import ArgumentParser
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('root',type=Path)
    ap.add_argument('--car',choices=ROWS)
    args=ap.parse_args()
    for c in ([args.car] if args.car else ROWS):
        generate(args.root.resolve(),c)
