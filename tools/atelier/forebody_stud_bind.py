"""Seats cut through the A526 film. Preserve split UVs and prior rest positions."""
from pathlib import Path
import numpy as np

from forebody_index import digest, read
import forebody_front_field as field

HERE=Path(__file__).resolve().parent
MODELS=('A526',)
ID='Recessed release'
WALL='A526 socket'
HEAD='Turned centre'
FIRST=1831
COUNT=6


def title(code):
    assert code in MODELS
    return 'Studs'


def label(code):
    return code+'-'+title(code)


def authors():
    return {p.name:digest(p) for p in (Path(__file__),HERE/'forebody_stud_pass.py',
                                      HERE/'forebody_stud_film.py',HERE/'forebody_satin.py',
                                      HERE/'forebody_front_field.py',HERE/'forebody_datum_bind.py')}


def jobs(root,plan):
    name=label(plan['code'])
    ledger=root/'Checks'/(name+'.json')
    doc=read(ledger)
    assert plan['checks']==digest(ledger) and plan['step']==doc['sha256']==digest(root/(name+'.step'))
    assert plan['patch']==digest(root/(name+'Patch.npz'))
    for item in (plan,doc):
        for file,sha in item['authors'].items():
            assert Path(file).name==file and digest(HERE/file)==sha,file
    assert len(doc['axes'])==COUNT==len(doc['seats'])
    for j,part in zip(plan['jobs'],doc['items'],strict=True):
        assert all(j[k]==v for k,v in part.items()) and j['net']==doc['net']
    assert [r['id'] for r in plan['jobs']]==[683,*range(FIRST,FIRST+COUNT)]
    return doc['axes']


def triangles(name,x,f,n,slots):
    import bpy
    assert len(x)>0 and f.shape[1]==3 and n.size==3*f.size
    assert np.isfinite(x).all() and np.isfinite(n).all()
    m=bpy.data.meshes.new(name)
    m.vertices.add(len(x))
    m.loops.add(f.size)
    m.polygons.add(len(f))
    m.vertices.foreach_set('co',np.ascontiguousarray(x,'f').ravel())
    m.loops.foreach_set('vertex_index',np.ascontiguousarray(f,'i').ravel())
    m.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
    m.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
    for s in slots:
        m.materials.append(s)
    m.update(calc_edges=True)
    assert not m.validate(clean_customdata=False)
    m.normals_split_custom_set(n.reshape(-1,3).tolist())
    m.update()
    assert np.array_equal(field.indices(m),f.ravel())
    return m


def points(orig,new):
    """Keep the vertex and facet addresses of the adjoining trim unchanged."""
    return np.vstack((orig[:990],new[:8643],orig[9633:],new[8643:]))


def facets(orig,new):
    return np.concatenate((orig[:1248],new[:16764],orig[18012:],new[16764:]))


def cut(m,z):
    import forebody_datum_bind as prior
    x=field.coordinates(m)
    f=field.indices(m).reshape(-1,3)
    print('Registration',m.name,len(x),len(f),np.abs(x[990:9633]-z['old']).max(),flush=True)
    assert len(m.uv_layers)==1 and len(m.materials)==1 and len(m.polygons)==len(f)
    assert np.abs(x[990:9633]-z['old']).max()<.0000007
    assert np.array_equal(f[1248:18012]-990,z['tri'])
    v=z['new']
    fresh=z['faces']
    keep=z['keep']
    source=z['source']+1248
    w=z['bary']
    u=np.empty((f.size,2),'f')
    m.uv_layers['Paint'].uv.foreach_get('vector',u.ravel())
    tex=u.reshape(-1,3,2)
    normals=field.corner(m).reshape(-1,3,3)
    transformed=np.zeros((*fresh.shape,2),'f')
    transformed[keep]=w@tex[source]
    n=np.zeros((*fresh.shape,3),'f')
    n[keep]=w@normals[source]
    n[~keep]=z['normals']
    n/=np.linalg.norm(n,axis=2,keepdims=True)
    rest=prior.displacement(m)
    warp=np.zeros_like(v)
    reference=w@(x[f[source]]+rest[f[source]])
    warp[fresh[keep]]=reference-v[fresh[keep]]
    assert abs((v+warp)[fresh[keep]]-reference).max()<.0000011
    # Leave every untouched vertex in exactly its previous position.
    same=abs(w-1.)<1.e-7
    a,b,c=np.nonzero(same)
    original=f[source[a],c]
    target=fresh[keep][a,b]
    assert abs(v[target]-x[original]).max()<.0000007
    v[target]=x[original]
    warp[target]=rest[original]
    transformed[keep.nonzero()[0][a],b]=tex[source[a],c]
    n[keep.nonzero()[0][a],b]=normals[source[a],c]
    mapped=np.where(fresh<8643,fresh+990,fresh-8643+len(x))
    out=triangles('A526 / keyed nose',points(x,v),facets(f,mapped),
                  facets(normals,n),m.materials)
    uv=out.uv_layers.new(name='Paint',do_init=False)
    uv.uv.foreach_set('vector',facets(tex,transformed).ravel())
    for prop in m.keys():
        out[prop]=m[prop]
    prior.insert(out,points(rest,warp))
    walls=out.attributes.new(WALL,'FLOAT','FACE')
    walls.data.foreach_set('value',facets(np.zeros(len(f),'f'),(~keep).astype('f')))
    out.update()
    q=field.coordinates(out)
    corners=field.corner(out).reshape(-1,3,3)
    assert np.array_equal(q[:990],x[:990]) and np.array_equal(q[9633:len(x)],x[9633:])
    t=q[mapped].astype('d')
    a,b,c=t.transpose(1,0,2)
    dot=(np.cross(b-a,c-a)*corners[facets(np.zeros(len(f),bool),np.ones(len(n),bool))].mean(1)).sum(1)
    print('Pocket surface',len(v),len(n),int(same.sum()),float(dot.min()),flush=True)
    assert dot.min()>0.
    return out


def components(row,axis,z,metals):
    import bpy
    key=str(row['local'])
    p,f,n=(z[key+t] for t in 'PFN')
    assert len(f)==row['triangles'] and len(p)==row['vertices']
    mid=p[f].mean(1)*1000+row['origin']-np.array(axis['centre'])
    d=mid@axis['axis']
    r=np.linalg.norm(mid-d[:,None]*axis['axis'],axis=1)
    assert abs(r.max()-10.51)<.05 and abs(d.min()+3.6)<.003 and d.max()<0.
    ix=np.select([(r<3.55)|(d<-1.48),((r>9.19)&(r<10.38))|((r>3.63)&(r<4.40)),
                  (r>8.46)&(r<9.19)],[0,2,3],default=1).astype('i')
    assert len(np.unique(ix))==4
    m=triangles(row['title'],p,f,n,metals)
    m.polygons.foreach_set('material_index',ix)
    m.update()
    ob=bpy.data.objects.new('A526 / '+row['title'],m)
    ob.location=np.array(row['origin'])*.001
    ob[HEAD]=row['id']
    ob['Part']=row['part']
    ob['Facets']=len(f)
    ob['Centre (mm)']=row['origin']
    ob['STEP volume (mm3)']=row['volume']
    return ob


def assembly(plan,path,axes):
    from forebody_stud_film import titanium
    metals=titanium()
    with np.load(path,allow_pickle=False) as z:
        return [components(q,s,z,metals)for q,s in zip(plan['jobs'][1:],axes,strict=True)]


def place(sc,pool,plan,white=False):
    import bpy
    roots=[g for g in sc.collection.children if g.name.endswith(' • Vehicle')]
    collection=roots[0] if len(roots)==1 and not white else sc.collection
    assert not collection.library and not any(HEAD in ob for ob in sc.objects)
    for ob in pool:
        if white:
            ob=ob.copy()
            ob.location.x+=plan['shift']
        collection.objects.link(ob)
    bpy.context.view_layer.update()


def hardware(sc,plan,white=False):
    heads={q[HEAD]:q for q in sc.objects if HEAD in q}
    assert len(heads)==COUNT
    result={}
    for row in plan['jobs'][1:]:
        ob=heads[row['id']]
        centre=np.array(row['origin'])*.001
        if white:
            centre[0]+=plan['shift']
        assert not ob.parent and abs(np.array(ob.matrix_world.translation)-centre).max()<.0000004
        m=ob.data
        assert not ob.hide_render and m.has_custom_normals and len(m.polygons)==row['triangles']
        assert len(m.materials)==4 and len(m.vertices)==row['vertices']
        result[str(row['id'])]=dict(points=field.hasharr(field.coordinates(m)),faces=len(m.polygons),
                                    wiring=field.hasharr(field.indices(m)))
    return result


def panel(sc):
    q,=(o for o in sc.objects if o.get('Terminal surface')=='0-paint')
    p,=(o for o in sc.objects if o.get('Pylon foot')=='1-0')
    return q,p


def dress(sc,path,exchange,cache,paint=True):
    import bpy
    from forebody_stud_film import enamel
    from forebody_satin import shader
    nose,foot=panel(sc)
    assert ID not in nose and ID not in foot
    new=nose.copy()
    key=nose.data
    if key not in cache:
        with np.load(path,allow_pickle=False) as z:
            cache[key]=cut(key,z)
    field.attach(new,cache[key])
    new[ID]=COUNT
    swaps={nose:new}
    if paint:
        a=nose.active_material
        if a not in cache:
            cache[a]=enamel(a,WALL)
        slot=new.material_slots[0]
        slot.link='OBJECT'
        slot.material=cache[a]
        ply=foot.copy()
        for slot in ply.material_slots:
            a=slot.material
            if a not in cache:
                cache[a]=shader(a,'A526',web=True)
            slot.link='OBJECT'
            slot.material=cache[a]
        ply[ID]='Satin'
        swaps[foot]=ply
    exchange(sc.collection,swaps,'A526 / cut film')
    bpy.context.view_layer.update()
    assert not set(swaps).intersection(sc.objects)


def inspect(sc,paint=True):
    import forebody_datum_bind as prior
    import forebody_satin as satin
    ob,foot=panel(sc)
    assert ob[ID]==COUNT and ob.data.has_custom_normals and not ob.library
    if paint:
        assert ob.active_material[WALL]=='A526' and foot[ID]=='Satin'
        assert all(s.material[satin.TAG]=='A526' for s in foot.material_slots)
    m=ob.data
    a=np.empty(len(m.polygons),'f')
    m.attributes[WALL].data.foreach_get('value',a)
    assert int(a.sum())==2064 and len(m.uv_layers)==1
    return dict(vertices=len(m.vertices),faces=len(m.polygons),cavity=int(a.sum()),
                points=field.hasharr(field.coordinates(m)),offsets=field.hasharr(prior.displacement(m)),
                texture=field.normal_stamp(m),wiring=field.hasharr(field.indices(m)))


def validate(root,deck):
    assert deck['code']=='A526' and 'spoon' in deck
    row=deck['studs']
    plan=row['packet']
    jobs(root,plan)
    assert row['authors']==authors() and set(row['groups'])==set('12345')
    groups=row['groups']
    assert all(r['heads']==groups['1']['heads']for r in groups.values())
    assert all(groups[k]==groups['1']for k in '234')
    assert groups['5']['skin']['683']['faces']==plan['jobs'][0]['triangles']
    assert groups['1']['skin']['cavity']==2064


def linked(sc,root,deck,exchange,paint=True):
    layer=deck['studs']
    plan=layer['packet']
    path=root/(label(plan['code'])+'Patch.npz')
    axes=jobs(root,plan)
    dress(sc,path,exchange,{},paint)
    place(sc,assembly(plan,path,axes),plan)
    match=layer['groups']['1']
    assert hardware(sc,plan)==match['heads']
    got=inspect(sc,paint)
    for key in ('cavity','offsets','vertices','faces'):
        assert got[key]==match['skin'][key],(sc.name,key)
