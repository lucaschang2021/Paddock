"""Replace signed film, pylons and service parts in a local linked scene."""
import bpy
import numpy as np
from pathlib import Path
from collections import defaultdict
from forebody_surface import read,root,work,clay,digest,show,replace
import forebody_stud_bind as stud
import forebody_datum_bind as prior
import forebody_front_field as field

EDIT='Display profile'
STEP='Profile solid'
INK='Profile film'
LIB=Path(__file__).resolve().parent


def packet(code):
    meta=read(work/'checks'/(code+'-PlanformPacket.json'))
    assert meta['code']==code and meta['author']==digest(LIB/'forebody_planform_packet.py')
    assert meta['parent']==digest(root/'Checks'/(code+'-Surface.json'))
    assert meta['source']==digest(root/(code+'-Planform.step'))
    assert meta['net']==read(root/'Checks'/(code+'-Planform.json'))['net']
    path=work/'profile'/(code+'-Planform.npz')
    assert meta['packet']==digest(path)
    with np.load(path,allow_pickle=False)as z:
        return meta,{k:z[k]for k in z}


def solve_origin(q,old):
    # Undo the previous six cuts. Every parent corner still has a witness
    # on at least one outer triangle, including the separate UV islands.
    p=np.concatenate((q[1248:18012],q[len(q)-len(old['faces'])+16764:]))[old['keep']]
    w=old['bary'].astype('d')
    tri=old['tri'][old['source']]
    det=np.abs(np.linalg.det(w))
    ids=np.argsort(-det,kind='stable')
    ids=ids[det[ids]>.01]
    src,first=np.unique(tri[ids],return_index=True)
    assert np.array_equal(src,np.arange(8643))
    base=np.linalg.solve(w[ids],p[ids].astype('d')).reshape(-1,p.shape[2])[first]
    # Keep exact old corners in preference to averaged barycentric values.
    a,b,c=np.nonzero(np.abs(w-1.)<1.e-7)
    base[tri[a,c]]=p[a,b]
    delta=float(np.abs(w@base[tri]-p).max())
    assert delta<.0000014,delta
    return base.astype('f'),delta


def recut(m,z):
    x=field.coordinates(m)
    f=field.indices(m).reshape(-1,3)
    n=field.corner(m).reshape(-1,3,3)
    u=np.empty((len(m.loops),2),'f')
    m.uv_layers['Paint'].uv.foreach_get('vector',u.ravel())
    tex=u.reshape(-1,3,2)
    warp=prior.displacement(m)
    with np.load(root/'A526-StudsPatch.npz',allow_pickle=False)as a:
        old={k:a[k]for k in ('new','faces','keep','source','bary','tri')}
    n0=len(x)-len(old['new'])+8643
    f0=len(f)-len(old['faces'])+16764
    uv,err=solve_origin(tex,old)
    rest,dist=solve_origin((x+warp)[f],old)
    def insert(a,b):
        return np.concatenate((a[:1248],b,a[18012:f0]))
    v=np.vstack((x[:990],z['old'],x[9633:n0]))
    t=insert(f,z['tri']+990)
    uncut=stud.triangles('A526 / registration',v,t,
                          insert(n,z['tipNormals'][z['tri']]),m.materials)
    layer=uncut.uv_layers.new(name='Paint',do_init=False)
    layer.uv.foreach_set('vector',insert(tex,uv[z['tri']]).ravel())
    for prop in m.keys():
        uncut[prop]=m[prop]
    prior.insert(uncut,np.vstack((warp[:990],rest-z['old'],warp[9633:n0])))
    copy={k:z[k].copy()for k in ('new','bary','keep','old','faces','tri','source','normals')}
    mesh=stud.cut(uncut,copy)
    bpy.data.meshes.remove(uncut)
    assert stud.WALL in mesh.attributes and mesh.has_custom_normals
    mesh['UV transfer error']=err
    mesh['Print origin error']=dist
    print('Print reconstruction',err,dist,flush=True)
    return mesh


def film(sc,meta,z):
    code=meta['code']
    name='0-paint'
    if code=='A526':
        ob,_=stud.panel(sc)
        assert ob.get(stud.ID)==6 and set(meta['sectors'])=={name,'0-6','0-8'}
        mesh=recut(ob.data,z)
        revised=ob.copy()
        field.attach(revised,mesh)
    else:
        assert meta['sectors']==[name]
        rule={k.split('_')[1]:v for k,v in z.items() if k.startswith(name+'_')}
        rule.update(key=name,name=name,digest=meta['source'])
        ob=prior.carrier(sc,rule,False)
        mesh=field.shape(ob.data,rule)
        for k in ob.data.keys():
            if k not in mesh:mesh[k]=ob.data[k]
        revised=ob.copy()
        field.attach(revised,mesh)
        stats=field.check(revised,rule)
        if 'corners' not in rule:
            assert stats['uv']==field.normal_stamp(ob.data)
        else:
            # The planar end cap is triangulated again after rounding.
            # A reordered corner must track its original vertex and UV.
            old,new=field.indices(ob.data),field.indices(mesh)
            moved=np.flatnonzero(old!=new)
            assert np.array_equal(moved,rule['corners'])
            assert len(ob.data.uv_layers)==len(mesh.uv_layers)>0
            for layer in ob.data.uv_layers:
                a,b=(np.empty((len(old),2),'f')for _ in (0,1))
                layer.uv.foreach_get('vector',a.ravel())
                mesh.uv_layers[layer.name].uv.foreach_get('vector',b.ravel())
                assert np.array_equal(a[old==new],b[old==new])
                for vertex in np.unique(new[moved]):
                    prior_uv=np.unique(a[old==vertex],axis=0)
                    selected=b[moved[new[moved]==vertex]]
                    assert len(prior_uv)==1 and np.all(selected==prior_uv[0])
    assert revised.active_material==ob.active_material and not revised.library
    revised[INK]=meta['source']
    revised.name=code+' / Painted shell'
    mesh.name=code+' / Nose and survival cell'
    return ob,revised


def carrier(sc,points):
    # Resolve by all vertices, even if names were truncated during linking.
    size=len(points)
    found=[]
    for obj in sc.objects:
        if obj.type!='MESH' or obj.hide_render or len(obj.data.vertices)<size:continue
        if obj.data.uv_layers:continue
        x=field.coordinates(obj.data)
        for start in np.flatnonzero(abs(x-points[0]).max(1)<.00000052):
            end=start+size
            if end<=len(x) and max(abs(x[start:end]-points).ravel())<.00000052:
                found.append((obj,int(start),int(end)))
    if len(found)!=1:raise ValueError((sc.name,points.min(0),points.max(0),size,found))
    return found[0]


def release(old,entries,paints):
    # A wing carrier is a group of independent connected parts. Extract
    # exactly the hidden stock blanks so their fitted STEP replacements do
    # not leave extra geometry at the bottom of the nose.
    m=old.data
    assert not m.uv_layers and not m.shape_keys
    v=field.coordinates(m)
    f=field.indices(m).reshape(-1,3)
    assert len(f)==len(m.polygons)
    n=field.corner(m).reshape(-1,3,3)
    materials=np.empty(len(f),'i')
    m.polygons.foreach_get('material_index',materials)
    keep=np.ones(len(v),bool)
    for i,a,b,count in entries:
        assert keep[a:b].all()
        keep[a:b]=False
        matches=((f>=a)&(f<b)).all(1)
        assert matches.sum()==count,(i,int(matches.sum()),count)
        ids=np.unique(materials[matches])
        assert len(ids)==1,(i,ids)
        paints[i]=old.material_slots[int(ids[0])].material
    assert keep[f].all(1).sum()+sum(t[3] for t in entries)==len(f)
    if not keep.any():
        return None
    valid=keep[f].all(1)
    remap=np.cumsum(keep)-1
    geo=stud.triangles('Profile / '+m.name,v[keep],remap[f[valid]],n[valid],m.materials)
    geo.polygons.foreach_set('material_index',np.ascontiguousarray(materials[valid],'i'))
    for k in m.keys():
        geo[k]=m[k]
    changed=old.copy()
    field.attach(changed,geo)
    geo.update()
    assert np.array_equal(field.coordinates(geo),v[keep])
    return changed

def mounted(row,z,material,shift):
    i=row['local']
    v,f,n=(z[str(i)+key]for key in 'PFN')
    geo=stud.triangles(row['title'],v,f,n,[material])
    body=bpy.data.objects.new(row['title'],geo)
    body.location=np.asarray(row['origin'])*.001
    body.location.x+=shift
    body['Part']=row['part']
    body['STEP volume (mm3)']=row['volume']
    body['Approximation error']=row['delta']
    return body


def bind(sc,meta,z,blank=False,stash=None):
    show(sc)
    jobs=meta['jobs']
    shift=meta['shift'] if blank else 0.
    originals={}
    colors={}
    if stash is None:stash={}
    added=[]
    mapping={}
    if not blank:
        a,b=film(sc,meta,z)
        mapping[a]=b
        groups=defaultdict(list)
        for item in jobs:
            i=item['local']
            if not 0<i<1148:continue
            points=z[str(i)+'Match'].astype('f')/1000.
            ob,a,b=carrier(sc,points)
            groups[ob].append((i,a,b,item['parentFaces']))
        for old,entries in groups.items():
            changed=release(old,entries,colors)
            if changed is None:
                changed=bpy.data.objects.new('Seat origin / '+old.name,None)
                changed.empty_display_size=.001
                changed.hide_render=True
            mapping[old]=changed
    for row in jobs:
        i=row['local']
        if not i and not blank:continue
        old=None
        if i>=1148:
            old,=(q for q in sc.objects if q.get(stud.HEAD)==row['id'])
            if i not in stash:
                metals=[slot.material for slot in old.material_slots]
                stash[i]=stud.components(row,meta['axes'][i-1148],z,metals)
            obj=stash[i].copy()
            obj.location.x+=shift
        else:
            if blank:
                old=clay.component(sc,row)
                mat=old.active_material
            else:
                mat=colors[i]
            assert mat,(i,row['title'])
            obj=mounted(row,z,mat,shift)
        obj[STEP]=row['id']
        obj[EDIT]=meta['net']
        if old is not None:
            assert old not in mapping
            mapping[old]=obj
        else:added.append(obj)
    replace(sc.collection,mapping,'Profile')
    for item in added:sc.collection.objects.link(item)
    bpy.context.view_layer.update()
    assert not set(sc.objects)&set(mapping)
    sc[EDIT]=meta['net']
    return mapping,added


def observe(sc,meta,blank=False):
    show(sc)
    assert not any(p.is_missing for p in sc.objects)
    assert sc[EDIT]==meta['net']
    touched={a[STEP]:a for a in sc.objects if STEP in a}
    rows={}
    for job in meta['jobs']:
        i=job['id']
        if not blank and not job['local']:continue
        o=touched[i]
        assert o.visible_get() and not o.hide_render and o.active_material and not o.library
        m=o.data
        assert m.has_custom_normals and len(m.polygons)==job['triangles']
        assert len(m.vertices)==job['vertices'] and not o.parent
        origin=np.array(job['origin'])*.001
        if blank:origin[0]+=meta['shift']
        assert np.max(abs(np.array(o.matrix_world.translation)-origin))<.0000004
        xyz=field.coordinates(m)
        tri=field.indices(m).reshape(-1,3)
        a,b,c=xyz[tri].astype('d').transpose(1,0,2)
        cross=np.cross(b-a,c-a)
        signed=(a*np.cross(b,c)).sum()*1.e9/6.
        dot=(field.corner(m).reshape(-1,3,3).mean(1)*cross).sum(1)
        assert abs(signed/job['signed']-1.)<.00001 and dot.min()>0.,(i,signed,dot.min())
        rows[str(i)]=dict(v=field.hasharr(xyz),f=field.hasharr(tri),n=len(tri),mat=o.active_material.name)
    assert len(touched)==len(rows)
    if not blank:
        ink,=(o for o in sc.objects if INK in o)
        assert not ink.library and ink[INK]==meta['source'] and ink.active_material
        assert ink.data.has_custom_normals and ink.data.uv_layers.get('Paint')
        rows['ink']=dict(v=field.hasharr(field.coordinates(ink.data)),
                         f=field.hasharr(field.indices(ink.data)),uv=field.normal_stamp(ink.data))
        if meta['code']=='A526':
            attr=ink.data.attributes[stud.WALL]
            values=np.empty(len(attr.data),'f')
            attr.data.foreach_get('value',values)
            assert (values>0).sum()>1200
            rows['ink'].update(socket=int((values>0).sum()),rest=field.hasharr(prior.displacement(ink.data)))
    return rows
