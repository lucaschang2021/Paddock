"""Blender binding of the measured station changes in the front glTF.
Use the same positions, normals and triangle indices in every paint scene.
A separate assembly of welded quads is used for the unpainted workshop.
"""
from pathlib import Path
from hashlib import sha256
import base64,json
import bpy
import numpy as np

def digest(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def hasharr(a):return sha256(np.ascontiguousarray(a)).hexdigest()
def rotate(a):
    x=a[:,[0,2,1]].copy()
    x[:,1]*=-1.
    return x

def fields(root,code):
    record=read(root/'Checks'/(code+'-Front.json'))
    info=record['display']
    assert digest(root/info['file'])==info['sha256']and digest(root/record['step']['file'])==record['step']['sha256']
    assert digest(root/(code+'-Display.gltf'))==info['parent']
    doc=read(root/info['file'])
    orig=(root/doc['buffers'][0]['uri']).read_bytes()
    assert sha256(orig).hexdigest()==doc['asset']['extras']['installed']['source']
    block=base64.b64decode(doc['buffers'][2]['uri'].split(',')[1],validate=True)
    assert len(block)==info['bytes']
    dtypes={5123:'<u2',5125:'<u4',5126:'<f4'}
    def items(key):
        a=doc['accessors'][key]
        width={'VEC3':3,'SCALAR':1}[a['type']]
        dtype=dtypes[a['componentType']]
        b=doc['bufferViews'][a['bufferView']]
        sparse=a['sparse']
        ia=sparse['indices']
        ib=doc['bufferViews'][ia['bufferView']]
        entries=doc['bufferViews'][sparse['values']['bufferView']]
        assert b['buffer']==0 and ib['buffer']==entries['buffer']==2
        ids=np.frombuffer(block,dtypes[ia['componentType']],sparse['count'],ib['byteOffset']).astype('i')
        count=a['count']
        assert ids.min()>=0 and ids.max()<count and (np.diff(ids)>0).all()
        x=np.frombuffer(orig,dtype,count*width,b['byteOffset']+a.get('byteOffset',0)).reshape(count,width)
        v=np.frombuffer(block,dtype,len(ids)*width,entries['byteOffset']).reshape(len(ids),width)
        assert np.isfinite(v).all()
        return ids,x,v
    rules={}
    for key,entry in info['patch'].items():
        ids,before,new=items(entry['accessors'][0])
        js,prior,normal=items(entry['accessors'][1])
        assert np.array_equal(ids,js) and len(ids)==entry['count']
        assert hasharr(before)==entry['before']
        for x,v,s in [(before,new,'position'),(prior,normal,'normal')]:
            a=x.copy()
            a[ids]=v
            assert hasharr(a)==entry[s]
        field=dict(ids=ids,old=rotate(before[ids]),new=rotate(new),prior=rotate(prior[ids]),
                   normal=rotate(normal),digest=info['sha256'],name=entry['segment'],
                   dims=entry['dims'],key=key)
        if entry['caps']:
            ci,source,repl=items(entry['indices'])
            field.update(corners=ci,oldCorner=source.ravel()[ci],newCorner=repl.ravel())
        rules[key]=field
    return rules

def coordinates(m):
    x=np.empty((len(m.vertices),3),'f')
    m.vertices.foreach_get('co',x.ravel())
    return x
def indices(m):
    x=np.empty(len(m.loops),'i')
    m.loops.foreach_get('vertex_index',x)
    return x
def corner(m):
    x=np.empty((len(m.loops),3),'f')
    m.corner_normals.foreach_get('vector',x.ravel())
    return x
def find(sc,rule,after=False):
    point=rule['new' if after else 'old']
    choices=[]
    for obj in sc.objects:
        if obj.type!='MESH' or obj.hide_render:continue
        m=obj.data
        if [len(m.vertices),len(m.polygons)]!=rule['dims']:continue
        if abs(coordinates(m)[rule['ids']]-point).max()<.00000042:choices.append(obj)
    assert len(choices)==1,(sc.name,rule['key'],[o.name for o in choices])
    return choices[0]

def retopo(base,pts,old,face,normal):
    # A new fan of triangles on the planar closing cap. Preserve each
    # physical corner's UV, material and smoothing flag, including seams.
    changed=old!=face
    use,first=np.unique(old,return_index=True)
    lookup=np.full(len(pts),-1,'i')
    lookup[use]=first
    assert np.all(lookup[face[changed]]>=0) and not base.color_attributes
    normal[changed]=normal[lookup[face[changed]]]
    mesh=bpy.data.meshes.new(base.name+' / Ledge')
    mesh.from_pydata(pts.tolist(),[],face.reshape(-1,3).tolist(),shade_flat=False)
    for value in base.materials:mesh.materials.append(value)
    for label,dtype in [('material_index','i'),('use_smooth','?')]:
        a=np.empty(len(base.polygons),dtype)
        base.polygons.foreach_get(label,a)
        mesh.polygons.foreach_set(label,a)
    for layer in base.uv_layers:
        uv=np.empty((len(old),2),'f')
        layer.uv.foreach_get('vector',uv.ravel())
        uv[changed]=uv[lookup[face[changed]]]
        target=mesh.uv_layers.new(name=layer.name,do_init=False)
        target.uv.foreach_set('vector',uv.ravel())
    mesh.update()
    assert not mesh.validate(clean_customdata=False)
    assert np.array_equal(indices(mesh),face)
    return mesh

def normal_stamp(m):
    h=sha256()
    for layer in m.uv_layers:
        a=np.empty((len(m.loops),2),'f')
        layer.uv.foreach_get('vector',a.ravel())
        h.update(a.tobytes())
    return h.hexdigest()

def shape(base,rule):
    pts=coordinates(base)
    ids=rule['ids']
    assert abs(pts[ids]-rule['old']).max()<.00000042
    old=indices(base)
    before=corner(base)
    lookup=np.full(len(pts),-1,'i')
    lookup[ids]=np.arange(len(ids))
    sel=lookup[old]
    touched=sel>=0
    dots=(before[touched]*rule['prior'][sel[touched]]).sum(1)
    assert dots.min()>.998,(base.name,float(dots.min()))
    pts[ids]=rule['new']
    face=old.copy()
    if 'corners'in rule:
        change=rule['corners']
        assert np.array_equal(old[change],rule['oldCorner'])
        face[change]=rule['newCorner']
        out=retopo(base,pts,old,face,before)
    else:
        out=base.copy()
        out.vertices.foreach_set('co',pts.ravel())
        assert normal_stamp(base)==normal_stamp(out)
    adjusted=lookup[face]
    active=adjusted>=0
    before[active]=rule['normal'][adjusted[active]]
    out.update()
    out.normals_split_custom_set(before.tolist())
    out.update()
    out['Bound module']=rule['digest']
    out['Bound segment']=rule['name']
    out['Front UV']=normal_stamp(out)
    out['Front triangles']=hasharr(face)
    assert np.array_equal(coordinates(out),pts)
    return out

def attach(ob,mesh):
    slots=[(a.link,a.material)for a in ob.material_slots]
    ob.data=mesh
    for q,(link,mat)in zip(ob.material_slots,slots,strict=True):
        if link=='OBJECT':q.link=link;q.material=mat
        assert q.material==mat

def check(ob,rule):
    m=ob.data
    assert not m.library and m.has_custom_normals and m['Bound module']==rule['digest']
    assert m['Front UV']==normal_stamp(m)
    p=coordinates(m)
    idx=indices(m)
    assert hasharr(idx)==m['Front triangles']
    if 'corners'in rule:assert np.array_equal(idx[rule['corners']],rule['newCorner'])
    ids=rule['ids']
    err=float(abs(p[ids]-rule['new']).max())
    assert err<.00000042
    n=corner(m)
    seen=np.full(len(p),-1,'i')
    seen[ids]=np.arange(len(ids))
    loc=seen[idx]
    hit=loc>=0
    assert len(np.unique(loc[hit]))==len(ids)
    dp=(n[hit]*rule['normal'][loc[hit]]).sum(1)
    assert dp.min()>.999 and np.isfinite(n).all()
    tri=idx.reshape(-1,3)
    use=(loc.reshape(-1,3)>=0).any(1)
    if 'corners'in rule:use[rule['corners']//3]=True
    a,b,c=p[tri[use]].astype('d').transpose(1,0,2)
    cross=np.cross(b-a,c-a)
    length=np.linalg.norm(cross,axis=1)
    cosine=(n.reshape(-1,3,3)[use].mean(1)*cross).sum(1)/length
    assert min(length)>1.e-14 and min(cosine)>0.,(m.name,float(min(length)),float(min(cosine)))
    return dict(vertices=len(ids),triangles=int(use.sum()),maxMM=err*1000.,dot=float(min(cosine)),
                uv=m['Front UV'],wiring=m['Front triangles'])

def apply_painted(scene,root,code,sign):
    total=0
    for guide in fields(root,code).values():
        assert guide['digest']==sign
        ob=find(scene,guide)
        prior=ob.data
        attach(ob,shape(prior,guide))
        total+=check(ob,guide)['vertices']
        if not prior.users and not prior.library:bpy.data.meshes.remove(prior)
    bpy.context.view_layer.update()
    return total
