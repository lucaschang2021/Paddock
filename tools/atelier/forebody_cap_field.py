"""Compose the cap and the earlier sparse overlay without changing the signed Front reader."""
import base64
from hashlib import sha256
import numpy as np
from forebody_front_field import fields,read,digest,hasharr,rotate


def latest(root,code):
    record=read(root/'Checks'/(code+'-Cap.json'))
    assert record['code']==code and all(digest(root/k)==h for k,h in record['source'].items())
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

def increment(folder,code):
    """Change the installed chassis only. A prior edition can touch the
    same vertices. Compose in the source index space, never by distance.
    The original closing faces, UV chart, wing and Halo are preserved.
    """
    current=latest(folder,code)
    earlier=fields(folder,code)if (folder/'Checks'/(code+'-Front.json')).is_file()else {}
    assert set(earlier)<=set(current)
    amended=[]
    for key,b in current.items():
        if key not in earlier:
            amended.append(b)
            continue
        a=earlier[key]
        assert a['dims']==b['dims']and a['name']==b['name']
        ids,first=np.unique(np.r_[a['ids'],b['ids']],return_index=True)
        ia,ib=(np.searchsorted(ids,k['ids'])for k in (a,b))
        q={k:b[k]for k in ('name','key','dims','digest')}
        for old,new in [('old','new'),('prior','normal')]:
            base=np.vstack((a[old],b[old]))[first]
            assert np.array_equal(base[ia],a[old])and np.array_equal(base[ib],b[old])
            x=base.copy();y=base.copy()
            x[ia]=a[new];y[ib]=b[new]
            q[old]=x;q[new]=y
        mask=(q['old']!=q['new']).any(1)|(q['normal']!=q['prior']).any(1)
        for attr in ('old','new','prior','normal'):q[attr]=q[attr][mask]
        q['ids']=ids[mask]
        ci=np.array([],'i')
        ca,cb=(s.get('corners',ci) for s in (a,b))
        if len(ca)+len(cb):
            idx,ref=np.unique(np.r_[ca,cb],return_index=True)
            before=np.r_[a.get('oldCorner',ci),b.get('oldCorner',ci)][ref]
            old,new=before.copy(),before.copy()
            for target,tag,idset in ((old,a,ca),(new,b,cb)):
                where=np.searchsorted(idx,idset)
                assert np.array_equal(target[where],tag.get('oldCorner',ci))
                target[where]=tag.get('newCorner',ci)
            sel=old!=new
            if sel.any():
                q.update(corners=idx[sel],oldCorner=old[sel],newCorner=new[sel])
                assert mask.any()
        if mask.any():amended.append(q)
    channels={entry['name']:entry for entry in amended}
    assert len(channels)==len(amended)
    assert set(channels)==({'0-paint','0-0','0-8'}if code=='VCARB-03'else {'0-paint'})
    guide=channels.pop('0-paint')
    guide['returns']=list(channels.values())
    return guide


def on_car(sc,guide,after=False):
    """Locate the pigment, lip and inner duct after prior disassembly.

    Four earlier returns remove face ranges *after* the nose. Bind a
    shortened strip only if every participating coordinate still matches.
    The signed front editor subsequently checks normals and triangle order.
    """
    from forebody_front_field import coordinates
    result={}
    for source in [guide,*guide.get('returns',[])]:
        rule=source.copy()
        if source['name']!='0-paint':
            target=source['new' if after else 'old']
            hit=[]
            for ob in sc.objects:
                if ob.type!='MESH' or ob.hide_render or not ob.name.startswith('Chassis'):continue
                v,f=len(ob.data.vertices),len(ob.data.polygons)
                if v<=max(source['ids'])or v>source['dims'][0]or f>source['dims'][1]:continue
                if np.max(np.abs(coordinates(ob.data)[source['ids']]-target))<.00000042:
                    hit.append((ob,v,f))
            if len(hit)!=1:raise ValueError((source['key'],source['dims'],len(hit),
                [(o.name,len(o.data.vertices),len(o.data.polygons))for o in sc.objects
                    if o.type=='MESH'and o.name.startswith('Chassis')]))
            ob,v,f=hit[0]
            rule['dims']=[v,f]
        result[rule['key']]=rule
    return result
