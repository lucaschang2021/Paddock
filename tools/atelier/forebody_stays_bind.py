"""Surgical edit of the SF-26. Register the 64 original cap points and
the original split loop normals. Keep all other face numbers intact so
that decals and cockpit Geometry Nodes work without remapping.
"""
from forebody_front_field import coordinates,corner,indices,rotate,attach,digest,hasharr
from pathlib import Path
import subprocess,os,sys,json,io
import numpy as np
import bpy
from mathutils.kdtree import KDTree

SRC=Path(__file__).resolve().parent


def packet(root):
    p=SRC/'forebody_stays_packet.py'
    process=subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(p),str(root)],
                           check=True,stdout=subprocess.PIPE,cwd=SRC.parents[1],timeout=300)
    with np.load(io.BytesIO(process.stdout),allow_pickle=False)as archive:
        values=dict(archive)
    record=json.loads(values.pop('record').tobytes())
    assert record['code']=='SF-26'and record['script']==digest(p)
    assert record['checks']==digest(root/'Checks'/'SF-26-Pylons.json')
    assert record['asset']==digest(root/'SF-26-Pylons.step')
    return record,values

STAMP='SF-26 / Front bridge'
REVISION='SF-26-Pylons.step'


def tree(points):
    kd=KDTree(len(points))
    for j,v in enumerate(points):kd.insert(v,j)
    kd.balance()
    return kd


def matches(name,sc,blank,part):
    if not part:
        return name.startswith('0684  ')if blank else name.startswith('Chassis')and 'Livery'in name
    return name.startswith('%04d  '%(part+1))if blank else name.startswith('Front wing')


def datum(sc,blank,offset,x):
    pairs=[]
    for j in ((0,1617,1632,1663,1676)if blank else (0,1617)):
        p=x[str(j)+'old'][:,:3]if j else x['point'][:64]
        test=rotate(p)*.001+offset
        check=[test[0],test[len(test)//3],test[-1]]
        hit=[]
        for obj in sc.objects:
            if obj.type!='MESH'or obj.hide_render or not matches(obj.name,sc,blank,j):continue
            q=coordinates(obj.data)
            if all(np.min(((q-t)**2).sum(1))<4.e-13 for t in check):hit.append(obj)
        assert len(hit)==1,(sc.name,j,[s.name for s in hit])
        ob=hit[0]
        assert not ob.get(STAMP)and not ob.data.shape_keys
        pairs.append((j,ob))
    return pairs


def shift_leg(base,x,keys,offset):
    original=np.concatenate([x[str(i)+'old']for i in keys])
    changed=np.concatenate([x[str(i)+'new']for i in keys])
    before=rotate(original[:,:3])*.001+offset
    after=rotate(changed[:,:3])*.001+offset
    start=rotate(original[:,3:6])
    end=rotate(changed[:,3:6])
    lookup=tree(before)
    coord=coordinates(base)
    loops=indices(base)
    old=corner(base)
    normal=old.copy()
    # The two planar cap rings share positions with the side strips.
    # Match the correct split normal per loop in both welded and glTF forms.
    slots={}
    for j,v in enumerate(coord):
        hits=lookup.find_range(v,7.e-7)
        if not hits:continue
        ids=[k for _,k,_ in hits]
        assert np.max(abs(after[ids]-after[ids[0]]))<2.e-7
        slots[j]=ids
        coord[j]=after[ids[0]]
    subset=np.flatnonzero(np.isin(loops,list(slots)))
    expected=len(loops)if len(keys)==1 else 3*sum(len(x[str(i)+'faces'])for i in keys)
    assert len(subset)==expected,(base.name,len(subset),expected)
    worst=1.
    for i in subset:
        matches=slots[loops[i]]
        dot=start[matches]@old[i]
        worst=min(worst,float(dot.max()))
        normal[i]=end[matches[int(dot.argmax())]]
    assert worst>.99,(base.name,worst)
    assert len(slots)in(len(original),448,196),len(slots)
    mesh=base.copy()
    mesh.vertices.foreach_set('co',coord.ravel())
    mesh.update()
    mesh.normals_split_custom_set(normal)
    mesh.update()
    mesh.calc_loop_triangles()
    li=np.empty((len(mesh.loop_triangles),3),'i')
    mesh.loop_triangles.foreach_get('loops',li.ravel())
    use=np.isin(li,subset).any(1)
    t=li[use]
    a,b,c=coord[loops[t]].astype(float).transpose(1,0,2)
    orient=(np.cross(b-a,c-a)*corner(mesh)[t].mean(1)).sum(1)
    assert np.min(orient)>0.,(mesh.name,len(orient),np.sum(orient<=0))
    return mesh


def get(list_,name,dtype):
    v=np.empty(len(list_),dtype)
    list_.foreach_get(name,v)
    return v


def edges(mesh):
    v=np.empty((len(mesh.edges),2),'i')
    mesh.edges.foreach_get('vertices',v.ravel())
    return np.sort(v,axis=1)


def recess(base,x,offset,blank):
    points=coordinates(base)
    edge=rotate(x['point'])*.001+offset
    norms=rotate(x['normal'])
    tris=x['triangle']
    tip=int(x['tip'])
    clean=len(x['rim'])
    ids=indices(base)
    lengths=get(base.polygons,'loop_total','i')
    starts=get(base.polygons,'loop_start','i')
    cap=np.logical_and.reduceat(abs(points[ids,0]-edge[0,0])<7.e-7,starts)
    assert cap.sum()==62 and np.all(lengths[cap]==3)
    # Reuse the exact 62 polygon slots, so downstream node selections
    # remain stable. No UVs, material slots or masks elsewhere may move.
    lookup=tree(edge[:clean])
    meshids=np.flatnonzero(np.repeat(cap,lengths))
    rim=np.unique(ids[meshids])
    dst=np.full(len(edge),-1,'i')
    for j in rim:
        _,k,d=lookup.find(points[j])
        assert d<7.e-7 and dst[k]==-1
        dst[k]=j
    assert np.all(dst[:clean]>=0) and len(rim)==clean
    count=len(edge)-1-tip
    dst[clean:tip]=np.arange(len(points),len(points)+tip-clean)
    dst[tip:-1]=dst[tip-count:tip]
    dst[-1]=len(points)+tip-clean
    verts=np.vstack([points,edge[clean:tip],edge[-1:]]).astype('f')
    n=len(meshids)//3
    faces=np.r_[ids,dst[tris[n:]].ravel()]
    faces[meshids]=dst[tris[:n]].ravel()
    target=np.r_[meshids,np.arange(len(ids),len(faces))]
    normals=np.vstack([corner(base),np.zeros((len(faces)-len(ids),3),'f')])
    normals[target]=norms[tris].reshape(-1,3)
    size=len(tris)-n
    targetStarts=np.r_[starts,np.arange(len(ids),len(faces),3)].astype('i')
    assert len(targetStarts)==len(base.polygons)+size
    mesh=bpy.data.meshes.new('SF-26 / '+('Clay'if blank else 'Livery')+' / rolled aperture')
    mesh.vertices.add(len(verts));mesh.loops.add(len(faces));mesh.polygons.add(len(targetStarts))
    mesh.vertices.foreach_set('co',verts.ravel())
    mesh.loops.foreach_set('vertex_index',faces.astype('i'))
    mesh.polygons.foreach_set('loop_start',targetStarts)
    for m in base.materials:mesh.materials.append(m)
    for k,t in (('material_index','i'),('use_smooth','?')):
        values=get(base.polygons,k,t)
        if k=='use_smooth':values[cap]=True
        else:assert len(set(values[cap]))==1
        mesh.polygons.foreach_set(k,np.r_[values,np.full(size,values[cap][0],t)])
    mesh.update(calc_edges=True)
    assert not base.color_attributes
    for layer in base.uv_layers:
        uv=np.zeros((len(faces),2),'f')
        layer.uv.foreach_get('vector',uv[:len(ids)].ravel())
        # Continue the end-cap print toward the mouth along the front
        # projection. Copy the exact old values wherever the original
        # rim is shared with the replacement face.
        plane=np.column_stack([x['point'][:,1:3]-[196.06,0.],np.ones(len(edge))])
        start=np.column_stack([(points[ids[meshids],2]*1000.-196.06),
                               -points[ids[meshids],1]*1000.,np.ones(len(meshids))])
        fitted=plane@np.linalg.lstsq(start,uv[meshids],rcond=None)[0]
        for i in meshids:fitted[lookup.find(points[ids[i]])[1]]=uv[i]
        uv[target]=fitted[tris].reshape(-1,2)
        coat=mesh.uv_layers.new(name=layer.name,do_init=False)
        coat.uv.foreach_set('vector',uv.ravel())
        assert np.all(np.isfinite(uv))
    original=edges(base)[get(base.edges,'use_edge_sharp','?')]
    sharp=set(map(tuple,original))
    back=dst[tip:-1]
    sharp.update(tuple(sorted(pair))for pair in zip(back,np.roll(back,-1)))
    marks=np.array([tuple(e)in sharp for e in edges(mesh)],'?')
    mesh.edges.foreach_set('use_edge_sharp',marks)
    mesh.update()
    assert not mesh.validate(clean_customdata=False)
    assert np.array_equal(indices(mesh),faces)
    mesh.normals_split_custom_set(normals)
    mesh.update()
    assert (corner(mesh)[target]*normals[target]).sum(1).min()>.997
    return mesh



def mount(sc,record,x,replace,blank=False,pool=None):
    from forebody_liner_bind import NEW,COUNT
    if pool is None:pool={}
    offset=np.array([record['shift']if blank else 0.,0.,0.])
    pairs=datum(sc,blank,offset,x)
    assignments={}
    for k,old in pairs:
        base=old.data
        tag=(blank,k,base)
        if tag not in pool:
            if not k:
                mesh=recess(base,x,offset,blank)
            else:
                keys=[k]if blank else [1617,1632,1663,1676]
                mesh=shift_leg(base,x,keys,offset)
            pool[tag]=mesh
        obj=old.copy()
        mesh=pool[tag]
        attach(obj,mesh)
        obj[STAMP]=str(k or 683)
        obj['Front tooling']=record['asset']
        obj['Revised part']=REVISION
        if blank:
            job,=[row for row in record['jobs']if row['id']==(k or 683)]
            obj['Enclosed volume (mm3)']=job['volume']
            obj['Revision']='Rolled port and blade seats'
            obj['Front STEP']=REVISION
            from front_edition import normals
            check=normals(mesh)
            obj['Mesh volume (mm3)']=check['volume']
            if not k:
                obj['Mesh readback (mm3)']=check['volume']
                obj['Measurement']=hasharr(coordinates(mesh))
                obj['Loops']=hasharr(indices(mesh))
        if NEW in obj:
            assert not blank and k==0
            obj[COUNT]+=len(mesh.polygons)-len(base.polygons)
        assignments[old]=obj
    replace(sc.collection,assignments,'Bridge')
    bpy.context.view_layer.update()
    sc[STAMP]=record['asset']
    return examine(sc,record,blank)


def examine(sc,record,blank=False):
    assert sc[STAMP]==record['asset']
    graph=bpy.context.evaluated_depsgraph_get()
    stats={}
    for obj in sc.objects:
        if STAMP not in obj:continue
        key=obj[STAMP]
        assert key not in stats and obj['Front tooling']==record['asset']
        assert obj.visible_get() and obj.active_material and not obj.library
        m=obj.data
        ev=obj.evaluated_get(graph).data
        assert m.has_custom_normals and ev.has_custom_normals,(obj.name,m.has_custom_normals,ev.has_custom_normals)
        value=coordinates(m)
        assert np.isfinite(value).all()
        assert not m.library
        sig=dict(vertices=len(value),base=len(m.polygons),facets=len(ev.polygons),
                 xyz=hasharr(value),index=hasharr(indices(m)))
        if blank:
            from front_edition import normals
            stats_=normals(m)
            sig['volume']=round(float(stats_['volume']),2)
        if key=='683':
            p=coordinates(ev)
            v=p[:,0]-np.min(p[:,0])
            sel=(abs(v-.015)<.0000007)&(abs(p[:,1])<.017001)&(abs(p[:,2]-.1960625)<.005126)
            assert sel.sum()==41,(sc.name,sel.sum(),ev.name)
            assert len(m.uv_layers)==(0 if blank else 1)
            for layer in ev.uv_layers:
                v=np.empty((len(ev.loops),2),'f')
                layer.uv.foreach_get('vector',v.ravel())
                assert np.isfinite(v).all()
        stats[key]=sig
    assert sorted(map(int,stats))==([683,1617,1632,1663,1676]if blank else [683,1617])
    return stats
