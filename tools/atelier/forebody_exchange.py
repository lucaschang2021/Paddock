"""Thin glTF 2.0 overlays for the installed cars.

The .glb is also a legal external byte buffer. All retained meshes,
material variants and original textures refer to byte ranges
there. The new binary contains only changed components. No absolute URI,
copied texture, script or Blender installation required in the viewer.
"""
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json,os,struct,sys
import numpy as np
os.environ.setdefault('ATELIER_SERIES','track')
from glb import FINISHES,PAINTED,panels,sample
from forebody_panels import category
from forebody_rim_package import CARS,read,use,shared,specific,digest
from edition import TRACK

DTYPES={5123:'<u2',5125:'<u4',5126:'<f4'}
DIMS={'VEC3':3,'VEC2':2,'SCALAR':1}

def load_glb(path):
    data=path.read_bytes()
    magic,version,size,n,tag=struct.unpack_from('<5I',data)
    assert (magic,version,size,tag)==(0x46546C67,2,len(data),0x4E4F534A)
    doc=json.loads(data[20:20+n])
    start=28+n
    assert struct.unpack_from('<II',data,start-8)==(size-start,0x004E4942)
    assert len(doc['buffers'])==1 and start+doc['buffers'][0]['byteLength']<=size
    assert len(doc['extensions']['KHR_materials_variants']['variants'])==5
    return doc,memoryview(data),start

def attr(doc,buffers,key):
    a=doc['accessors'][key]
    v=doc['bufferViews'][a['bufferView']]
    offset=v.get('byteOffset',0)+a.get('byteOffset',0)
    dtype=np.dtype(DTYPES[a['componentType']])
    n=a['count']*DIMS[a['type']]
    assert 'byteStride'not in v and offset%dtype.itemsize==0
    assert a.get('byteOffset',0)+n*dtype.itemsize<=v['byteLength']
    return np.frombuffer(buffers[v['buffer']],dtype,n,offset).reshape(a['count'],-1)

def layout(car,rear,rim,stock,buf):
    # Bind to the exact equipped GLB. The pre-fit studio lacks seven camera
    # parts and cannot supply a trustworthy index order for the packed file.
    window={q['id']:q for q in [*rear['items'],*rim['items']]if q['replace']}
    bymat={v[0]:k for k,v in FINISHES.items()}
    bymat.update({'Livery.circuit':'paint','Slick.circuit':'tire'})
    slots={(g,bymat[stock['materials'][p['material']]['name']]):(n,p)
           for g,mesh in enumerate(stock['meshes'])for n,p in enumerate(mesh['primitives'])}
    assert len(slots)==sum(len(mesh['primitives'])for mesh in stock['meshes'])
    rows=defaultdict(list)
    with use('equipped'):
        items=shared()+specific(car)
        parts=iter(panels(car))
        for key,piece in enumerate(items):
            num=1
            if piece.material in PAINTED or piece.name=='Slick' or any(m in PAINTED for _,m in piece.lining):
                num+=len(piece.lining)+2*int(bool(sample(piece)[2]))
            for _ in range(num):
                section=next(parts)
                if key in window:
                    assert piece.name==window[key]['part'] and section.group==window[key]['group']
                rows[section.group,category(section)].append((key,section))
        assert next(parts,None)is None
    found=set()
    spans={}
    assert set(rows)==set(slots)
    for (group,kind),series in rows.items():
        if not any(i in window for i,_ in series):continue
        n,prim=slots[group,kind]
        pts=attr(stock,[buf],prim['attributes']['POSITION'])
        fs=attr(stock,[buf],prim['indices']).reshape(-1,3)
        start=0
        cursor=0
        cuts=[]
        for i,panel in series:
            stop=start+len(panel.f)
            a=cursor+len(panel.v)
            assert np.array_equal(fs[start:stop],cursor+panel.f),(group,kind,i,'topology')
            assert np.array_equal(pts[cursor:a],panel.v[:,:3]),(group,kind,i,'points')
            if i in window:
                found.add(i)
                if cuts and cuts[-1][1]==start:
                    cuts[-1][1]=stop
                    if i!=cuts[-1][2][-1]:cuts[-1][2].append(i)
                else:cuts.append([start,stop,[i]])
            cursor=a
            start=stop
        assert cursor==len(pts) and start==len(fs)
        spans[group,n]=dict(group=group,slot=n,type=kind,verts=len(pts),faces=len(fs),
                            omit=cuts,indices=sha256(fs.astype('<i4')).hexdigest(),
                            xyz=sha256(pts).hexdigest())
    assert set(window)==found
    return spans

def keep_ranges(n,omit):
    i=0
    for lo,hi,ids in omit:
        assert len(ids)>0 and i<=lo<hi<=n
        if i<lo:yield i,lo
        i=hi
    if i<n:yield i,n

def separate(doc,spans):
    for g,mesh in enumerate(doc['meshes']):
        out=[]
        for slot,primitive in enumerate(mesh['primitives']):
            ref=spans.get((g,slot))
            if ref is None:
                out.append(primitive)
                continue
            key=primitive['indices']
            base=doc['accessors'][key]
            assert base['count']==ref['faces']*3 and base['type']=='SCALAR'
            stride=np.dtype(DTYPES[base['componentType']]).itemsize
            for lo,hi in keep_ranges(ref['faces'],ref['omit']):
                subset=dict(base,byteOffset=base.get('byteOffset',0)+lo*3*stride,count=(hi-lo)*3)
                subset.pop('min',None)
                subset.pop('max',None)
                out.append(dict(primitive,indices=len(doc['accessors'])))
                doc['accessors'].append(subset)
        assert out
        mesh['primitives']=out

def add(doc,b,data,position=False):
    a=np.ascontiguousarray(data)
    width=a.shape[1]
    b.extend(bytes(-len(b)%4))
    v=dict(buffer=1,byteOffset=len(b),byteLength=a.nbytes,target=34963 if width==1 else 34962)
    b.extend(a.tobytes())
    ref=dict(bufferView=len(doc['bufferViews']),count=len(a),componentType={v:k for k,v in DTYPES.items()}[a.dtype.str],
             type={v:k for k,v in DIMS.items()}[width])
    if position:ref.update(min=a.min(0).tolist(),max=a.max(0).tolist())
    doc['bufferViews'].append(v)
    doc['accessors'].append(ref)
    return len(doc['accessors'])-1

def install(doc,stock,rear,rim,pack):
    raw=bytearray()
    mids={p['name']:k for k,p in enumerate(doc['materials'])}
    paint=next(p for m in stock['meshes']for p in m['primitives']if p['material']==mids['Livery.circuit'])
    clear=deepcopy(doc['materials'][mids['Twill carbon']])
    metal,rough,weight,depth=pack['resin'].tolist()
    clear['name']='Cured return'
    clear['pbrMetallicRoughness']['metallicFactor']=metal
    clear['pbrMetallicRoughness']['roughnessFactor']=.21+.54*rough
    clear['extensions']['KHR_materials_clearcoat']=dict(clearcoatFactor=weight,clearcoatRoughnessFactor=rough)
    clear['extras']=dict(towRelief=depth)
    rim_id=len(doc['materials'])
    doc['materials'].append(clear)
    specials={}
    for key,hexcode,scatter,metallic in [('Titanium','ACADA8',.278,.91),('Black ox','494946',.255,.89),
                                          ('Bearing','C4B396',.223,.94)]:
        srgb=np.frombuffer(bytes.fromhex(hexcode),np.uint8)/255.
        rgb=np.where(srgb>.04045,((srgb+.055)/1.055)**2.4,srgb/12.92)
        specials[key]=len(doc['materials'])
        doc['materials'].append(dict(name='Rear • '+key,pbrMetallicRoughness=dict(
            baseColorFactor=[*rgb.tolist(),1.],metallicFactor=metallic,roughnessFactor=scatter)))
    records=[]
    def place(title,part,primitives):
        idx=len(doc['meshes'])
        assert idx==len(doc['nodes'])
        doc['nodes'].append(dict(mesh=idx,name=title,extras=part))
        doc['scenes'][doc['scene']]['nodes'].append(idx)
        doc['meshes'].append(dict(name=title,primitives=primitives))
    def emit(token,material):
        v=pack[token+'p']
        f=pack[token+'f']
        assert v.dtype==np.float32 and f.dtype==np.uint32 and f.max()<len(v)
        assert np.isfinite(v).all() and np.abs(np.linalg.norm(v[:,3:6],axis=1)-1.).max()<1e-5
        assert (v.shape[1]==8)==(material==mids['Livery.circuit'])
        assert np.unique(f).size==len(v)
        vtx=dict(POSITION=add(doc,raw,v[:,:3],True),NORMAL=add(doc,raw,v[:,3:6]))
        prim=dict(material=material,attributes=vtx)
        if v.shape[1]==8:
            vtx['TEXCOORD_0']=add(doc,raw,v[:,6:])
            prim['extensions']=deepcopy(paint['extensions'])
        indices=f.reshape(-1,1).astype('<u2' if len(v)<65536 else '<u4')
        prim['indices']=add(doc,raw,indices)
        records.append(dict(token=token,triangles=len(f),vertices=len(v),
                          geometry=sha256(v.tobytes()+f.tobytes()).hexdigest()))
        return prim
    for item in rear['items']:
        k=item['id']
        prefix=str(k)+'-'
        pieces=[]
        if item['role']==13:
            if prefix+'0p'in pack:pieces.append(emit(prefix+'0',mids['Inner lining']))
            if prefix+'2p'in pack:pieces.append(emit(prefix+'2',mids['Twill carbon']))
            pieces.append(emit(prefix+'1',mids['Livery.circuit']))
        else:
            role=item['role']
            if role in (0,1,2,4,5,12):slot=mids[FINISHES[item['material']][0]]
            elif role in (3,7,11):slot=specials['Black ox']
            else:slot=specials['Bearing'if role==10 else 'Titanium']
            pieces.append(emit(prefix+'0',slot))
        place(item['title'],dict(group=item['group'],part=k,role=item['role']),pieces)
    place('Front wing • outboard returns',dict(group=1,parts=[s['id']for s in rim['items']]),[emit('r',rim_id)])
    raw.extend(bytes(-len(raw)%4))
    return raw,records

def check(root,code,doc,raw,receipt):
    path=root/(code+'.glb')
    stock,original,start=load_glb(path)
    assert len(doc['buffers'])==2 and len(doc['meshes'])==len(doc['nodes'])
    assert doc['buffers'][0]==dict(uri=path.name,byteLength=len(original))
    assert doc['buffers'][1]==dict(uri=code+'-Display.bin',byteLength=len(raw))
    assert len(raw)<len(original)*.45,(code,len(raw),len(original))
    assert doc['images']==stock['images'] and doc['extensions']==stock['extensions']
    assert doc['materials'][:-4]==stock['materials']
    assert all(v==dict(o,byteOffset=o.get('byteOffset',0)+start)
        for v,o in zip(doc['bufferViews'],stock['bufferViews']))
    assert doc['accessors'][:len(stock['accessors'])]==stock['accessors']
    buffers=[original,raw]
    assert all(v['byteOffset']%4==0 and v['byteOffset']+v['byteLength']<=len(buffers[v['buffer']])
               for v in doc['bufferViews'])
    for i in range(len(stock['accessors'])):
        assert np.array_equal(attr(doc,buffers,i),attr(stock,[original[start:]],i))
    base=len(stock['meshes'])
    cuts={(s['group'],s['slot']):s for s in receipt['cuts']}
    retained=omitted=total=0
    for g,mesh in enumerate(stock['meshes']):
        actual=iter(doc['meshes'][g]['primitives'])
        for j,p in enumerate(mesh['primitives']):
            f=attr(stock,[original[start:]],p['indices']).reshape(-1,3)
            total+=len(f)
            rec=cuts.get((g,j))
            if rec is None:
                assert p==next(actual)
                retained+=len(f)
                continue
            assert rec['indices']==sha256(f.astype('<i4')).hexdigest()
            assert rec['xyz']==sha256(attr(stock,[original[start:]],p['attributes']['POSITION'])).hexdigest()
            for lo,hi in keep_ranges(len(f),rec['omit']):
                piece=next(actual)
                assert piece==dict(p,indices=piece['indices'])
                assert np.array_equal(attr(doc,buffers,piece['indices']).reshape(-1,3),f[lo:hi])
                retained+=hi-lo
            omitted+=sum(b-a for a,b,_ in rec['omit'])
        assert next(actual,None)is None
    assert retained+omitted==total and omitted>0
    count=0
    patches=iter(receipt['blocks'])
    for mesh in doc['meshes'][base:]:
        for pr in mesh['primitives']:
            block=next(patches)
            a=pr['attributes']
            v=np.column_stack([attr(doc,buffers,a[k])for k in ('POSITION','NORMAL','TEXCOORD_0')if k in a])
            f=attr(doc,buffers,pr['indices']).astype('<u4').reshape(-1,3)
            assert sha256(v.tobytes()+f.tobytes()).hexdigest()==block['geometry']
            assert f.max()<len(v) and v.shape[0]==block['vertices'] and len(f)==block['triangles']
            if 'TEXCOORD_0'in a:
                assert len(pr['extensions']['KHR_materials_variants']['mappings'])==5
                assert np.max(np.ptp(v[f,6:],axis=1))<.065
            count+=len(f)
    assert next(patches,None)is None
    return dict(preserved=retained,removed=omitted,installed=count,total=retained+count)

def sources(root,code):
    scripts=[Path(__file__),Path(__file__).with_name('forebody_display_capture.py')]
    paths=[root/(code+'.glb'),*(root/'Checks'/(code+'-'+k+'.json') for k in ('Rear','Rim','Finish'))]
    return {p.name:digest(p)for p in paths+scripts}

def build(root,work,code,mode):
    assert TRACK and root.name=='Forebody'and work.name=='latest' and code in CARS
    path=root/(code+'.glb')
    docpath=root/(code+'-Display.gltf')
    meshpath=docpath.with_suffix('.bin')
    ledger=root/'Checks'/(code+'-Display.json')
    assert not any(x.is_symlink()for x in (path,docpath,meshpath,ledger))
    sig=sources(root,code)
    if mode=='verify' or (ledger.is_file() and mode!='refresh'):
        record=read(ledger)
        assert record['sources']==sig and record['file']==docpath.name and record['buffer']==meshpath.name
        assert record['sha256']==digest(docpath) and record['binary']==digest(meshpath)
        assert record['triangles']==check(root,code,read(docpath),meshpath.read_bytes(),record)
        print('Verified',code,record['triangles'],flush=True)
        return
    if mode=='refresh':
        old=read(ledger)
        assert old['sha256']==digest(docpath) and old['binary']==digest(meshpath)
        assert all(old['sources'][n]==v for n,v in sig.items()if not n.endswith('.py'))
    else:assert not docpath.exists()and not meshpath.exists()
    rear=read(root/'Checks'/(code+'-Rear.json'))
    rim=read(root/'Checks'/(code+'-Rim.json'))
    finish=read(root/'Checks'/(code+'-Finish.json'))
    assert rim['body']==sig[path.name]==read(root/'Surfaces.json')[code]['sha256']
    base,original,start=load_glb(path)
    spans=layout(CARS[code],rear,rim,base,original[start:])
    doc=deepcopy(base)
    doc['buffers'][0]=dict(uri=path.name,byteLength=len(original))
    for v in doc['bufferViews']:v['byteOffset']=v.get('byteOffset',0)+start
    separate(doc,spans)
    with np.load(work/'profile'/'Mounted.npz',allow_pickle=False)as pack:
        assert str(pack['sig'])==finish['sha256']
        binary,parts=install(doc,base,rear,rim,pack)
    doc['buffers'].append(dict(uri=meshpath.name,byteLength=len(binary)))
    doc['asset']['extras']['installed']=dict(rear=rear['sha256'],rim=rim['sha256'],source=sig[path.name])
    text=json.dumps(doc,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf8')
    record=dict(file=docpath.name,buffer=meshpath.name,original=path.name,sha256=sha256(text).hexdigest(),
                binary=sha256(binary).hexdigest(),sources=sig,baseMeshes=len(base['meshes']),
                bytes=len(binary),cuts=list(spans.values()),blocks=parts)
    record['triangles']=check(root,code,json.loads(text),binary,record)
    print('Assembled',code,len(binary),'extra bytes',record['triangles'],flush=True)
    if mode=='refresh':
        # Only renew provenance after the current recipe reproduced every
        # byte of the existing geometry and the exact same face masks.
        assert record==dict(old,sources=sig) and sources(root,code)==sig
        tmp=ledger.with_suffix('.pending')
        assert not tmp.is_symlink() and not tmp.exists()
        tmp.write_text(json.dumps(record,indent=1,allow_nan=False),encoding='utf8')
        tmp.replace(ledger)
    if mode=='export':
        assert sources(root,code)==sig
        for p,data in [(meshpath,binary),(docpath,text),(ledger,json.dumps(record,indent=1,allow_nan=False).encode())]:
            tmp=p.with_suffix('.partial')
            assert not tmp.is_symlink()and not tmp.exists()and not p.exists()
            tmp.write_bytes(data)
            assert tmp.read_bytes()==data
            tmp.replace(p)
        assert read(ledger)==record
        assert read(docpath)==doc and digest(meshpath)==record['binary']

if __name__=='__main__':
    root,work,mode,*codes=sys.argv[1:]
    assert __debug__ and mode in ('export','test','verify','refresh')
    for code in codes:build(Path(root).resolve(),Path(work).resolve(),code,mode)
