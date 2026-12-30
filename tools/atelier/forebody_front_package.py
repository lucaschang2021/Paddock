"""Manufacture the measured front modules in a common coordinate system.

Original STEP, painted GLB, Display conversion, Workshop and Finish studies
are read only. Only the changed solids are written. The new glTF reads both
old buffers in place and adds sparse corrections for points, normals and
closing triangles. Geometry is measured after STEP reimport.
"""
import os,sys,json,base64
from pathlib import Path
from hashlib import sha256
import numpy as np
os.environ.setdefault('ATELIER_SERIES','track')
os.environ.update(ATELIER_FOREBODY='equipped',ATELIER_SECTION_PASS='fitted',ATELIER_RETURN='fitted')
from forebody_rear_package import CARS,export,reimport,volume,digest,read
from forebody_checks import (changed_indices,mesh_verify,validate_solid,travel,static_pairs,
                             skin,sample,part_mesh,section_report,bridges)
from forebody_contour import refine,surface,convert,points
from forebody_tip_roll import SETTINGS,apply as roll
from forebody_mould import use
from forebody_panels import sparse,arrays
from forebody_exchange import attr
from assembly import shared,specific,offset
from step import build
import glb

def revision(c,ps):
    code=c.code.replace(' ','-')
    if code=='MCL40':
        j,=[i for i,p in enumerate(ps)if p is skin(ps)]
        out=ps.copy()
        out[j]=refine(ps[j])
    elif code in SETTINGS:
        out=roll(c,ps)
    else:out=list(ps)
    if code in ('MCL40','AMR26'):
        from blade_outline_study import apply
        out=apply(c,out)
    if code in ('W17','AMR26'):
        from post_lens_study import apply
        out=apply(c,out)
    return out

def panels(c,parts):
    old=glb.specific
    try:
        glb.specific=lambda car:parts if car is c else old(car)
        return arrays(list(glb.panels(c)))
    finally:glb.specific=old

def fingerprint(v):
    return sha256(np.ascontiguousarray(v)).hexdigest()

def series(c,code,root,stock,new):
    previous=read(root/'Checks'/(code+'-Display.json'))
    base=root/previous['file']
    assert digest(base)==previous['sha256']
    doc=read(base)
    bufs=[(root/f['uri']).read_bytes() for f in doc['buffers']]
    assert len(bufs)==2 and sha256(bufs[1]).hexdigest()==previous['binary']
    a,b=panels(c,stock),panels(c,new)
    patch=sparse(a,b)
    z=bytearray()
    def put(value):
        z.extend(bytes(-len(z)%4))
        node=len(doc['bufferViews'])
        doc['bufferViews'].append(dict(buffer=2,byteOffset=len(z),byteLength=value.nbytes))
        z.extend(value.tobytes())
        return node
    def overlay(index,ids,values):
        dtype='<u2' if np.max(ids)<65536 else '<u4'
        ids=np.asarray(ids,dtype)
        view=doc['accessors'][index]
        assert 'sparse'not in view and len(ids) and max(ids)<view['count']
        assert len(ids)==len(values) and np.all(np.diff(ids.astype('int64'))>0)
        view['sparse']=dict(count=len(ids),indices=dict(bufferView=put(ids),
            componentType=5123 if ids.itemsize==2 else 5125),values=dict(bufferView=put(values)))
        test=attr(doc,bufs,index).copy()
        test[ids]=values.reshape(len(ids),-1)
        if 'min'in view:view['min']=test.min(0).tolist()
        if 'max'in view:view['max']=test.max(0).tolist()
        return test
    hits={}
    for key,q in patch.items():
        if key.count('_')!=1:continue
        segment=key.split('_')[1]
        g,k=segment.split('-')
        target='Livery.circuit' if k=='paint'else glb.FINISHES[int(k)][0]
        v,f=a[segment]
        end,tri=b[segment]
        series=doc['meshes'][int(g)]['primitives']
        index={o['attributes']['POSITION']:o for o in series if doc['materials'][o['material']]['name']==target}
        part,=index.values()
        col=part['attributes']
        ids=q[:,0].astype('i')
        old=attr(doc,bufs,col['POSITION'])
        assert np.max(np.abs(old-v[:,[0,2,1]]*[1.,1.,-1.]))<.0000001
        assert len(old)==len(v)
        record=dict(count=len(q),dims=[len(v),len(f)],accessors=[col['POSITION'],col['NORMAL']],
                    before=fingerprint(old),material=target,segment=segment,caps=0)
        for channel,xyz in [('POSITION',[4,6,5]),('NORMAL',[7,9,8])]:
            value=q[:,xyz].copy()
            value[:,2]*=-1.
            assert np.isfinite(value).all()
            if channel=='NORMAL':assert abs(np.linalg.norm(value,axis=1)-1.).max()<.00001
            result=overlay(col[channel],ids,value)
            m=end[:,[0,2,1]if channel=='POSITION'else[3,5,4]]*[1.,1.,-1.]
            assert np.abs(m-result).max()<(1.e-7 if channel=='POSITION'else .00001)
            record[channel.lower()]=fingerprint(result)
        if key+'_caps'in patch:
            # Only the planar closing triangles, keeping face and UV addresses.
            addr=part['indices']
            old=attr(doc,bufs,addr).reshape(-1)
            assert np.array_equal(old,f.ravel())
            ii=np.flatnonzero(old!=tri.ravel())
            repl=tri.ravel()[ii].astype(old.dtype)
            assert np.array_equal(repl,tri.ravel()[ii])
            assert np.array_equal(overlay(addr,ii,repl).ravel(),tri.ravel())
            record.update(indices=addr,caps=len(patch[key+'_caps']),corners=len(ii))
        hits[key]=record
    assert hits and len(z)<700000
    doc['buffers'].append(dict(uri='data:application/octet-stream;base64,'+base64.b64encode(z).decode(),byteLength=len(z)))
    doc['asset']['extras']['parent']=previous['sha256']
    data=json.dumps(doc,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
    return data,dict(file=code+'-Front.gltf',sha256=sha256(data).hexdigest(),patch=hits,
        parent=previous['sha256'],bytes=len(z),affected=sum(s['count']for s in hits.values()))

def sections(note,new,base,x0):
    curve,grade=surface(new)
    old,prior=surface(base)
    assert grade['poles']==prior['poles']
    u,U,v,V=curve.Bounds()
    lines=np.linspace(v,V,4097)
    X=np.array([curve.Value(u,float(t)).X()for t in lines])
    first=X.argmin()
    assert min(np.diff(X[first:]))>0
    cuts=[]
    for d in (2.,5.,10.,15.,20.,25.,30.,35.,35.5,45.,70.,100.,160.,235.,300.,425.,600.,710.,850.,1090.,1136.,1281.):
        x=x0+d
        n=first+int(np.searchsorted(X[first:],x))
        assert first<n<len(lines)
        lo,hi=lines[n-1:n+1]
        for i in range(42):
            t=float((lo+hi)*.5)
            if curve.Value(u,t).X()<x:lo=t
            else:hi=t
        a,b=(points(q,t,1024)for q in (old,curve))
        assert abs(b[:,0]-x).max()<1.e-5 and abs((a-b)[:,:2]).max()<1.e-5
        high,low=(fn(b[:,2])-fn(a[:,2]) for fn in (np.max,np.min))
        if d>=710:assert np.max(abs(a-b))<.0001
        cuts.append(dict(setback=d,old=np.ptp(a[:,2]),new=np.ptp(b[:,2]),upper=high,lower=low,width=np.ptp(b[:,1])))
    note.update(sections=cuts,surface=grade)

def build_module(root,temp,c,code,old,new,indices):
    work={}
    groups={}
    reports={}
    for i in indices:
        p=new[i]
        assert p.kind=='skin' and p.group in (0,1,6),(i,p.name,p.kind,p.group)
        vol=validate_solid(c,p)
        shape=build(p,offset(c,p.group))
        check=mesh_verify(p,True)
        ident='nose' if p.name=='Survival cell and nose'else 'wing'if p.group==1 else 'post'
        groups[i]=dict(nose=(0,14),wing=(1,15),post=(2,16))[ident]
        reports[i]=dict(solid=vol,mesh=check,net=fingerprint(p.data[0]),baseline=fingerprint(old[i].data[0]))
        work[i]=shape
        print('Validated',code,i,p.name,vol,flush=True)
    modules={g:title for g,title in enumerate(('Forebody shell','Wing and vane','Lower Halo'))
             if g in {n[0]for n in groups.values()}}
    desc=dict(study='Front details',modules=modules)
    packet=dict(work=work,parts=new,modes=groups,original=len(old))
    items=export(temp,c,packet,**desc)
    reopened=reimport(temp,c,items,**desc)
    assert set(reopened)==set(indices)
    for r in items:
        i=r['local']
        r.update(reports[i])
        assert r['replace'] and r['id']==len(shared())+i
        if r['sg']==0:sections(r,reopened[i],build(old[i],0),old[i].data[0][:,:,0].min())
    return dict(file=code+'-Front.step',sha256=digest(temp),items=items)

def links(root,c,code,old,new,indices):
    aa,ns=static_pairs(c,old,indices)
    ab,nt=static_pairs(c,new,indices)
    print('Static',code,ns,nt,len(aa),len(ab),'lost',sorted(aa-ab),'gained',sorted(ab-aa),flush=True)
    assert aa==ab,(aa-ab,ab-aa)
    base=travel(c,old)
    revised=travel(c,new)
    assert base==revised and revised['newContacts']==0 and revised['poses']==25
    print('Stops',code,revised['poses'],'no changes',flush=True)
    return dict(originalPairs=ns,revisedPairs=nt,contacts=sorted(ab),travel=revised)

def handoff(c,old,new,indices,directory):
    """Only changed components, transient while the new linked white scenes are being built."""
    from white_packet import crc_surface,appearance
    from white_audit import assembly
    fields={}
    for i in indices:
        for flag,p in [('before',old[i]),('now',new[i])]:
            parts,xyz,norm,tri,m,*_=assembly(c,parts=[p])
            v,f,n,size,paint,vol=crc_surface(p,xyz,norm,tri,appearance(p,m))
            stem=str(i)+'_'+flag+'_'
            v[:,0]-=c.front
            for k,val in [('P',v[:,[0,2,1]]*[.001,-.001,.001]),('F',f),('N',n[:,[0,2,1]]*[1.,-1.,1.]),
                           ('S',size),('M',paint),('V',vol)]:
                fields[stem+k]=np.asarray(val)
    code=c.code.replace(' ','-')
    out=directory/'profile'/(code+'-front-white.npz')
    temp=out.with_suffix('.pending')
    assert not out.is_symlink()and not temp.is_symlink()
    with temp.open('wb')as f:np.savez_compressed(f,**fields)
    with np.load(temp,allow_pickle=False)as z:assert all(np.array_equal(v,z[k])for k,v in fields.items())
    temp.replace(out)
    print('White handoff',code,out.stat().st_size,flush=True)

def main(root,directory,mode,code):
    c=CARS[code]
    label=code+'-Front'
    receipt=root/'Checks'/(label+'.json')
    outputs=[root/(label+ext)for ext in ('.step','.gltf')]+[receipt]
    temp=root/('.'+label+'-step.pending')
    assert not temp.is_symlink() and not temp.exists()
    if mode!='handoff':assert not any(p.exists()or p.is_symlink()for p in outputs)
    sys.path.insert(0,str(root/'Source'))
    with use('equipped'):
        old=specific(c)
        new=revision(c,old)
        indices=changed_indices(old,new)
        assert indices
        print('Selected',code,indices,flush=True)
        if mode=='handoff':
            entries=read(receipt)['step']['items']
            assert [r['local']for r in entries]==indices
            assert all(r['net']==fingerprint(new[r['local']].data[0])for r in entries)
            return handoff(c,old,new,indices,directory)
        content,record=series(c,code,root,old,new)
        print('Sparse',code,len(content),record['affected'],flush=True)
        if mode=='mesh':return
        try:
            model=build_module(root,temp,c,code,old,new,indices)
            phases=links(root,c,code,old,new,indices)
            if code in SETTINGS:
                proof=read(root/'Checks'/(code+'-Lip.json'))
                assert proof['before']['assembly']['travel']==phases['travel']
                assert proof['net']==fingerprint(skin(old).data[0])
                assert proof['changes']==json.loads(json.dumps(SETTINGS[code]))
                a=next(p for p in model['items']if p['sg']==0)
                for s in a['sections']:
                    if s['setback'] in proof['after']['x']:
                        j=proof['after']['x'].index(s['setback'])
                        assert abs(s['new']-proof['after']['heights'][j])<.008,(s,j)
            stamp=dict(code=code,display=record,step=model,checks=phases,source=digest(Path(__file__)),
                       shift=-c.front*.001,baseline=digest(root/(code+'.step')))
            raw=json.dumps(stamp,ensure_ascii=False,allow_nan=False,default=convert,indent=1).encode()
            if mode=='install':
                handoff(c,old,new,indices,directory)
                s,r=[p.with_suffix('.pending')for p in outputs[1:]]
                assert not any(p.exists()or p.is_symlink()for p in (r,s))
                s.write_bytes(content)
                r.write_bytes(raw)
                assert digest(s)==record['sha256']and digest(temp)==model['sha256']and read(r)==json.loads(raw)
                for a,b in zip([temp,s,r],outputs,strict=True):a.replace(b)
            print('Complete',mode,code,len(indices),'solids',len(content),flush=True)
        finally:
            if temp.parent==root and not temp.is_symlink()and temp.is_file():temp.unlink()

if __name__=='__main__':
    home,work,action,*cars=sys.argv[1:]
    assert __debug__ and action in ('mesh','test','install','handoff')and cars
    assert Path(home).name=='Forebody'and Path(work).name=='latest'
    for code in cars:main(Path(home),Path(work),action,code)
