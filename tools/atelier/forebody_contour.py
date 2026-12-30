"""MCL40 removable nose revision. Only the upper 13 controls of ring 9 move.

The base STEP, Display mesh and all four source scenes are immutable. A
sparse external glTF patch keeps every material, UV address and skin index
and uses the original GLB and Display buffer in place.
"""
from dataclasses import replace
from pathlib import Path
from hashlib import sha256
import base64,sys,json,os
import numpy as np
os.environ.setdefault('ATELIER_SERIES','track')
os.environ['ATELIER_SECTION_PASS']='fitted'
os.environ['ATELIER_FOREBODY']='equipped'
from forebody_mould import use,cubic_station
from forebody_rear_package import (CARS,digest,read,export,reimport,volume,
                                    shapes,TopoDS,TopAbs_FACE,BRep_Tool)
from forebody_checks import skin,mesh_verify,validate_solid,changed_indices,sample
from forebody_splines import surface_grade,points,Geom_BSplineSurface
from forebody_panels import arrays,sparse
from forebody_exchange import attr
from assembly import shared,specific
from step import build
import glb

CODE='MCL40'
CAR=CARS[CODE]
LABEL='MCL40-Nose'
META=dict(study='Front cap section',modules={0:'Full forebody'})

def refine(piece):
    net=piece.data[0].copy()
    assert piece.name=='Survival cell and nose' and net.shape==(27,32,3)
    np.testing.assert_allclose(net[9,8,1],261.92178261,atol=1.e-6,rtol=0.)
    np.testing.assert_allclose(net[7:10,0,0],[-2826.,-2821.,-2796.],atol=.001,rtol=0.)
    y=net[9,:,1]
    lift=np.maximum(y-max(y[1],y[15]),0.)
    lift[:2]=0.
    lift[15:]=0.
    y-=8.*(lift/cubic_station(lift).max())
    delta=net-piece.data[0]
    assert np.all(delta[9,2:15,1]<0) and np.count_nonzero(delta)==13
    result=replace(piece,data=(net,*piece.data[1:]))
    s,t=(sample(p)[0]for p in (piece,result))
    assert np.array_equal(s[:,:,::2],t[:,:,::2])
    assert np.array_equal(s[:,s.shape[1]//2:,:],t[:,s.shape[1]//2:,:])
    assert np.array_equal(s[s[:,:,0]>piece.seams[0][0]-30.],t[s[:,:,0]>piece.seams[0][0]-30.])
    return result

def surface(body):
    many=[BRep_Tool.Surface_s(TopoDS.Face(s))for s in shapes(body,TopAbs_FACE)]
    curve,=[q for q in many if isinstance(q,Geom_BSplineSurface)and q.IsUPeriodic()]
    check=surface_grade(curve)
    assert check['continuity']=='C2' and check['degree']==[3,3] and check['closure']<1.e-5,check
    return curve,check

def read_shape(shape,base,x0=-2826.):
    s,grade=surface(shape)
    old,prior=surface(base)
    assert grade['poles']==prior['poles']
    u,U,v,V=s.Bounds()
    ts=np.linspace(v,V,3073)
    X=np.array([s.Value(u,float(t)).X()for t in ts])
    start=int(X.argmin())
    assert min(np.diff(X[start:]))>0
    cuts=[]
    for d in (5,10,20,30,35.5,45,70,100,160,235,300,425,600,850,1090,1136,1281):
        x=x0+d
        n=start+int(np.searchsorted(X[start:],x))
        assert start<n<len(ts)
        lo,hi=ts[n-1:n+1]
        for i in range(44):
            t=float((lo+hi)*.5)
            if s.Value(u,t).X()<x:lo=t
            else:hi=t
        a,b=(points(q,t,1024)for q in (old,s))
        assert abs(b[:,0]-x).max()<1.e-5 and abs((a-b)[:,:2]).max()<1.e-5
        assert abs(a[:,2].min()-b[:,2].min())<.0001
        assert abs(np.ptp(a[:,1])-np.ptp(b[:,1]))<.0001
        shift=float(b[:,2].max()-a[:,2].max())
        assert -5.37<shift<.0001,(d,shift)
        if d>=1090:assert abs(shift)<.0001
        cuts.append(dict(setback=d,x=x,low=float(b[:,2].min()),before=float(a[:,2].max()),
                         after=float(b[:,2].max()),change=shift,width=float(np.ptp(b[:,1]))))
    assert -5.36<cuts[4]['change']<-5.30
    return dict(surface=grade,sections=cuts)

def tables(parts):
    # Keep the generator's own UV seam duplication and cap winding.
    source=glb.specific
    try:
        glb.specific=lambda car:parts if car is CAR else source(car)
        return arrays(list(glb.panels(CAR)))
    finally:glb.specific=source

def stepped(root,temp,stock,new,i):
    host=root/(LABEL+'.step')
    mesh=mesh_verify(new[i],True)
    validated=validate_solid(CAR,new[i])
    shape=build(new[i],0)
    base=build(stock[i],0)
    assert volume(shape)<volume(base)
    packet=dict(work={i:shape},parts=new,modes={i:(0,14)},original=len(stock))
    tmp=temp/'Contour.step'
    assert not tmp.is_symlink()
    items=export(tmp,CAR,packet,**META)
    item,=items
    assert item['id']==len(shared())+i and item['replace']
    reopened=reimport(tmp,CAR,items,**META)
    grade=read_shape(reopened[i],base)
    return tmp,dict(file=host.name,sha256=digest(tmp),item=item,**grade,
                    solid=validated,mesh=mesh,volumeBefore=volume(base))

def layers(root,patch):
    ref=read(root/'Checks'/(CODE+'-Display.json'))
    parent=root/ref['file']
    assert digest(parent)==ref['sha256']
    doc=read(parent)
    bufs=[(root/f['uri']).read_bytes()for f in doc['buffers']]
    z=bytearray()
    def put(values):
        z.extend(bytes(-len(z)%4))
        idx=len(doc['bufferViews'])
        doc['bufferViews'].append(dict(buffer=2,byteOffset=len(z),byteLength=values.nbytes))
        z.extend(values.tobytes())
        return idx
    hits={}
    assert not any(k.endswith('_caps')for k in patch)
    for key,q in patch.items():
        if key.count('_')!=1:continue
        group,kind=key.split('_')[-1].split('-')
        assert group=='0'
        name='Livery.circuit' if kind=='paint' else glb.FINISHES[int(kind)][0]
        series=doc['meshes'][int(group)]['primitives']
        idx={p['attributes']['POSITION']:p for p in series if doc['materials'][p['material']]['name']==name}
        p,=idx.values()
        cols=p['attributes']
        addr=cols['POSITION']
        pos=attr(doc,bufs,addr)
        ids=q[:,0].astype('<u2'if len(pos)<65536 else'<u4')
        assert len(np.unique(ids))==len(ids) and ids.max()<len(pos) and min(np.diff(ids.astype('i')))>0
        assert np.allclose(pos[ids],q[:,[1,3,2]]*[1.,1.,-1.],atol=1e-7,rtol=0)
        pts=q[:,[4,6,5]].copy()
        pts[:,2]*=-1.
        axis=q[:,[7,9,8]].copy()
        axis[:,2]*=-1.
        assert abs(pos[ids][:,[0,2]]-pts[:,[0,2]]).max()<1.e-7
        assert np.max(abs(pts[:,1]-pos[ids,1]))<.0054
        assert np.max(abs(np.linalg.norm(axis,axis=1)-1.))<.00001
        view=put(ids)
        for key2,new in (('POSITION',pts),('NORMAL',axis)):
            k=cols[key2]
            existing=doc['accessors'][k]
            assert 'sparse' not in existing and existing['componentType']==5126
            existing['sparse']=dict(count=len(ids),indices=dict(bufferView=view,componentType=5123 if ids.itemsize==2 else 5125),
                                    values=dict(bufferView=put(new)))
            if key2=='POSITION':
                data=pos.copy()
                data[ids]=new
                existing.update(min=data.min(0).tolist(),max=data.max(0).tolist())
        hits[key]=dict(count=len(q),accessors=[addr,cols['NORMAL']],old=sha256(pos).hexdigest(),
                       dims=[len(pos),int(key.split('_')[0].split('x')[1])])
    assert hits and len(z)<300000
    doc['buffers'].append(dict(uri='data:application/octet-stream;base64,'+base64.b64encode(z).decode(),byteLength=len(z)))
    doc['asset']['extras']['parent']=ref['sha256']
    text=json.dumps(doc,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
    return text,dict(file=LABEL+'.gltf',sha256=sha256(text).hexdigest(),patch=hits,parent=ref['sha256'],bytes=len(z))

def convert(q):
    if isinstance(q,np.ndarray):return q.tolist()
    if isinstance(q,np.generic):return q.item()
    raise TypeError(str(type(q)))

def run(root,work,mode):
    ident=root/'Checks'/(LABEL+'.json')
    verification=work/'checks'/'TipPair.json'
    data=read(verification)[CODE]
    assert data['proposal']['geometry']['lowerHalfMaxMM']==0.
    assert data['proposal']['assembly']['travel']==data['baseline']['assembly']['travel']
    with use('equipped'):
        stock=specific(CAR)
        body=skin(stock)
        new=stock.copy()
        k,=[i for i,p in enumerate(stock)if p is body]
        new[k]=refine(body)
        assert changed_indices(stock,new)==[k]
        tmp,cad=stepped(root,work/'profile',stock,new,k)
        patch=sparse(tables(stock),tables(new))
        content,display=layers(root,patch)
    record=dict(step=cad,display=display,checks=digest(verification),source=digest(Path(__file__)))
    note=json.dumps(record,allow_nan=False,ensure_ascii=False,indent=1,default=convert).encode()
    print('Reopened',cad['item']['title'],cad['surface'],cad['sections'][4],display['bytes'],list(display['patch']),flush=True)
    if mode=='install':
        outputs=[root/cad['file'],root/display['file'],ident]
        assert all(not p.is_symlink() and not p.exists()for p in outputs)
        n=outputs[1].with_suffix('.part')
        receipt=ident.with_suffix('.pending')
        assert not n.exists()and not n.is_symlink()and not receipt.exists()and not receipt.is_symlink()
        n.write_bytes(content)
        receipt.write_bytes(note)
        assert digest(n)==display['sha256'] and receipt.read_bytes()==note
        tmp.replace(outputs[0])
        n.replace(outputs[1])
        receipt.replace(outputs[2])
    else:tmp.unlink()

if __name__=='__main__':
    root,work,mode=sys.argv[1:]
    assert __debug__ and Path(root).name=='Forebody' and Path(work).name=='latest'and mode in ('install','test')
    run(Path(root).resolve(),Path(work).resolve(),mode)
