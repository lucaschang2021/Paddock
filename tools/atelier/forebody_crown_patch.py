"""Exact re-use of the MCL40 sparse glTF field, including the white model."""
from hashlib import sha256
from pathlib import Path
import base64,json
import numpy as np
from mathutils.kdtree import KDTree
import bpy

NAME='MCL40-Nose'
read=lambda f:json.loads(f.read_bytes())
digest=lambda f:sha256(f.read_bytes()).hexdigest()
PAINT='21030x38946_0-paint'

def field(root):
    note=read(root/'Checks'/(NAME+'.json'))
    info=note['display']
    assert digest(root/info['file'])==info['sha256'] and digest(root/note['step']['file'])==note['step']['sha256']
    assert digest(root/'MCL40-Display.gltf')==info['parent']
    doc=read(root/info['file'])
    assert list(info['patch'])==[PAINT]
    extra=info['patch'][PAINT]
    glb=(root/doc['buffers'][0]['uri']).read_bytes()
    assert sha256(glb).hexdigest()==doc['asset']['extras']['installed']['source']
    binary=base64.b64decode(doc['buffers'][2]['uri'].split(',')[1],validate=True)
    assert len(binary)==info['bytes']
    def coords(q):
        data=doc['accessors'][q]
        base=doc['bufferViews'][data['bufferView']]
        rec=data['sparse']
        key=doc['bufferViews'][rec['indices']['bufferView']]
        vals=doc['bufferViews'][rec['values']['bufferView']]
        assert base['buffer']==0 and key['buffer']==vals['buffer']==2
        assert rec['indices']['componentType']==5123 and rec['count']==extra['count']
        ids=np.frombuffer(binary,'<u2',rec['count'],key['byteOffset']).astype('i')
        orig=np.frombuffer(glb,'<f4',data['count']*3,base['byteOffset']).reshape(-1,3)
        values=np.frombuffer(binary,'<f4',rec['count']*3,vals['byteOffset']).reshape(-1,3)
        def rotate(a):
            x=a[:,[0,2,1]].copy()
            x[:,1]*=-1.
            return x
        return ids,rotate(orig[ids]),rotate(values)
    ids,before,after=coords(extra['accessors'][0])
    ix,prior,normals=coords(extra['accessors'][1])
    assert np.array_equal(ids,ix) and len(ids)==713
    assert np.array_equal(before[:,:2],after[:,:2])
    return dict(ids=ids,prior=prior,normal=normals,old=before,new=after,digest=info['sha256'])

def target(sc,white):
    if white:
        picked=[o for o in sc.objects if o.get('Part')=='Survival cell and nose']
    else:
        picked=[o for o in sc.objects if o.type=='MESH'and
                (len(o.data.vertices),len(o.data.polygons))==(21030,38946)]
    assert len(picked)==1,(sc.name,len(picked))
    return picked[0]

def locate(mesh,guide,white):
    data=np.empty((len(mesh.vertices),3),'f')
    mesh.vertices.foreach_get('co',data.ravel())
    if white:
        tree=KDTree(len(data))
        for i,p in enumerate(data):tree.insert(p,i)
        tree.balance()
        picks=[tree.find(p)for p in guide['old']+[1.545,0.,0.]]
        ids=np.array([i[1]for i in picks])
        assert len(np.unique(ids))==len(ids) and max(i[2]for i in picks)<.00000042
    else:ids=guide['ids']
    return ids,data

def edit(mesh,guide,white=False):
    idx,pts=locate(mesh,guide,white)
    shift=np.array([1.545,0.,0.] if white else [0.,0.,0.])
    assert abs(pts[idx]-(guide['old']+shift)).max()<.00000042
    faces=np.empty(len(mesh.loops),'i')
    mesh.loops.foreach_get('vertex_index',faces)
    n=np.empty((len(faces),3),'f')
    mesh.corner_normals.foreach_get('vector',n.ravel())
    mask=np.full(len(pts),-1,'i')
    mask[idx]=np.arange(len(idx))
    loops=mask[faces]
    touched=loops>=0
    assert len(np.unique(loops[touched]))==len(idx)
    seen=loops[touched]
    dots=(n[touched]*guide['prior'][seen]).sum(1)
    assert dots.min()>.9985,(white,float(dots.min()))
    # Keep X, lateral station, UV data, topology, cap and lower skin intact.
    pts[idx,2]=guide['new'][:,2]
    mesh.vertices.foreach_set('co',pts.ravel())
    n[touched]=guide['normal'][seen]
    mesh.update()
    mesh.normals_split_custom_set(n.tolist())
    mesh.update()
    assert mesh.has_custom_normals
    return idx

def check(ob,guide,white=False):
    mesh=ob.data
    points=np.empty((len(mesh.vertices),3),'f')
    mesh.vertices.foreach_get('co',points.ravel())
    ids=np.asarray(ob['Upper nodes'],dtype='i')
    assert len(ids)==len(guide['ids'])
    shift=[1.545,0,0]if white else [0.,0.,0.]
    err=float(abs(points[ids]-guide['new']-shift).max())
    assert err<.00000042,err
    ids0=np.empty(len(mesh.loops),'i')
    mesh.loops.foreach_get('vertex_index',ids0)
    normal=np.empty((len(ids0),3),'f')
    mesh.corner_normals.foreach_get('vector',normal.ravel())
    positions=np.full(len(points),-1,'i')
    positions[ids]=np.arange(len(ids))
    chosen=positions[ids0]
    test=chosen>=0
    dp=(normal[test]*guide['normal'][chosen[test]]).sum(1)
    assert dp.min()>.999 and np.isfinite(normal).all()
    p=points[ids0]
    # White cells have quads and end caps. Validate only edited polygons.
    mesh.calc_loop_triangles()
    f=np.empty((len(mesh.loop_triangles),3),'i')
    mesh.loop_triangles.foreach_get('loops',f.ravel())
    g=f[(chosen[f]>=0).any(1)]
    a,b,c=p[g].transpose(1,0,2).astype('d')
    u=np.cross(b-a,c-a)
    length=np.linalg.norm(u,axis=1)
    dot=(normal[g].mean(axis=1)*u).sum(axis=1)/length
    assert min(length)>1.e-14 and min(dot)>0.,(ob.name,min(length),min(dot))
    assert digest_uv(mesh)==ob['Original UVs']
    return dict(vertices=len(ids),triangles=len(g),minCos=float(min(dot)),maxMM=err*1000.,
                wiring=sha256(ids0).hexdigest(),uv=ob['Original UVs'])

def digest_uv(m):
    h=sha256()
    for uv in m.uv_layers:
        q=np.empty((len(m.loops),2),'f')
        uv.uv.foreach_get('vector',q.ravel())
        h.update(q)
    return h.hexdigest()

def install(ob,guide,white=False):
    assert not ob.library and not ob.data.library
    ob['Original UVs']=digest_uv(ob.data)
    ob['Upper nodes']=edit(ob.data,guide,white).tolist()
    ob['Crown source']=guide['digest']
    return check(ob,guide,white)
