"""Gate the lower return before installing it. Retain the unchanged CAD,
white and UV streams, replace the four dark underside solids on each accepted
car and verify the original silhouette study independently of the new one.
"""
from pathlib import Path
from argparse import ArgumentParser
import json,os,struct,numpy as np
os.environ.setdefault('ATELIER_SERIES','track')
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
from forebody_checks import placed,mesh_verify,validate_solid,static_pairs,travel,changed_indices
from forebody_mould import use
from forebody_apron import PARTS,setting,REACH
from forebody_release import hashfile,code,save,read,GRID,rebuild,model_file
from forebody_correction import setting as crown
from forebody_panels import panel_arrays,sparse
from sculpt import part_mesh
from assembly import shared,specific,offset

def proof(c,root,project):
    k=code(c)
    amount=REACH[k]
    print('Check',k,amount,flush=True)
    study=project/'latest'/'checks'
    profile=project/'latest'/'profile'
    with setting(False):nominal=placed(c,'volume')
    ps=placed(c,'volume')
    indices=changed_indices(nominal,ps)
    assert len(indices)==4
    rows=[]
    for i in indices:
        p=ps[i]
        assert p.name in PARTS and p.group==1
        v,f=part_mesh(p)
        a,g=part_mesh(nominal[i])
        assert v.shape==a.shape and f.shape==g.shape
        volume=validate_solid(c,p)
        grade=mesh_verify(p,True)
        radius=(np.hypot(v[:,0]+offset(c,p.group)-c.front,v[:,1]-360.)).min()
        assert radius>462.5 and abs(v[:,2]).max()<=900.05
        assert np.max(abs(v[:,1:3]-a[:,1:3]))<.001
        assert v[:,1].min()>=74.99 and v[:,1].max()<=170.01
        rows.append(dict(index=i,grade=grade,volume=volume,minRadius=float(radius),
                         reach=float(np.max(v[:,0]-a[:,0]))))
    before=static_pairs(c,nominal,indices)[0]
    after=static_pairs(c,ps,indices)[0]
    assert before==after,(k,after-before,before-after)
    sweep=travel(c,ps)
    assert sweep['newContacts']==0
    shots=read(root/'Checks'/'RollStudy.json')[k]
    a,b=(np.array(shots[str(v)]['readings'],dtype=object) for v in (0,amount))
    assert np.all(a[:,3]>=b[:,3]) and np.sum(b[:,4])<np.sum(a[:,4]),(a,b)
    with crown('first'):
        raw=panel_arrays(c,'volume')
    fresh=panel_arrays(c,'volume')
    data=sparse(raw,fresh)
    tags=[t for t in data if t.count('_')==1]
    groups={t.split('_')[1] for t in tags}
    previous=read(study/(k+'-accepted.json'))
    assert all(t in tags for t in previous['panels'])
    assert '1-0'in groups,(k,groups)
    with setting(False):baseline=panel_arrays(c,'volume')
    delta=sparse(baseline,fresh)
    assert {t.split('_')[1] for t in delta if t.count('_')==1}=={'1-0'}
    path=profile/(k+'-apron.npz')
    assert not path.is_symlink()
    np.savez_compressed(path,**data)
    parent=read(root/'Surfaces.json')[k]['sha256']
    record={**previous,'file':path.name,'digest':hashfile(path),'panels':{t:len(data[t])for t in tags},
            'apron':dict(parent=parent,pairs=sorted(before),solids=rows,travel=sweep,parameter=amount,
                         covered=[int(s[:,3].sum())for s in (a,b)],excess=[int(s[:,4].sum())for s in (a,b)])}
    save(study/(k+'-apron.json'),record)
    print('Signed',k,round(max(x['reach'] for x in rows),2),record['apron']['excess'],flush=True)

def streams(p):
    from hashlib import sha256
    out={}
    with p.open('rb') as f:
        magic,version,n,length,chunk=struct.unpack('<4sIII4s',f.read(20))
        assert (magic,version,n,chunk)==(b'glTF',2,p.stat().st_size,b'JSON')
        doc=json.loads(f.read(length))
        for m in doc['meshes']:
            for j,prim in enumerate(m['primitives']):
                name=doc['materials'][prim['material']]['name']
                for ch,i in dict(index=prim['indices'],**prim['attributes']).items():
                    ac=doc['accessors'][i]
                    view=doc['bufferViews'][ac['bufferView']]
                    f.seek(28+length+view.get('byteOffset',0))
                    data=f.read(view['byteLength'])
                    key=(m['name'],name,j,ch)
                    out[key]=(sha256(data).hexdigest(),len(data),ac['count'])
    return out

def verify_streams(a,b):
    left,right=streams(a),streams(b)
    assert left.keys()==right.keys()
    delta=[]
    for key,val in left.items():
        if val==right[key]:continue
        assert val[1:]==right[key][1:]
        assert key[:2]==('Front wing','Twill carbon') and key[3] in ('POSITION','NORMAL','index'),key
        delta.append(key[3])
    assert 'POSITION' in delta and 'NORMAL' in delta
    return dict(changed=delta,unchanged=len(left)-len(delta))

def install(c,root,project):
    from forebody_seats import publish
    k=code(c)
    folder=project/'latest'/'checks'
    receipt=folder/(k+'-revised-Surfaces.json')
    card=folder/(k+'-apron.json')
    packet=read(card)
    check=packet['apron']
    assert packet['digest']==hashfile(project/'latest'/'profile'/packet['file'])
    assert check['parameter']==REACH[k] and check['travel']['newContacts']==0
    assert check['travel']['poses']==25 and len(check['solids'])==4
    surf=root/'Surfaces.json'
    archive=root/'Checks'/'Roll.json'
    series=read(archive)if archive.exists() else {}
    bulk=read(surf)
    prior=bulk[k]
    book=read(receipt)
    stage=project/'shared'/(k+'.glb')
    host=root/stage.name
    assert not host.is_symlink() and not stage.is_symlink() and not stage.exists()
    actual=hashfile(host)
    assert actual in (check['parent'],book['row']['sha256'])
    if actual==check['parent']:
        print('Checking streams',k,flush=True)
        assert prior['sha256']==actual
        try:
            inks=rebuild(c,host,stage)
            assert inks==prior['paintSHA256']
            verified=verify_streams(host,stage)
            row=model_file(c,shared()+specific(c),stage,read(root/'Inspection.json')[k]['sight'])
            row['paintSHA256']=inks
            for t in ('variants','filmMasks','paintedPrimitives','triangles','missed','blocked'):
                assert row[t]==prior[t],t
            assert row['sha256']==hashfile(stage)!=actual and hashfile(host)==actual
            book.update(row=row,streams=verified,returnMM=REACH[k])
            save(receipt,book)
            stage.replace(host)
        finally:
            if stage.is_file() and not stage.is_symlink() and stage.parent==project/'shared':
                stage.unlink()
    assert book['returnMM']==REACH[k] and hashfile(host)==book['row']['sha256']
    if prior!=book['row']:
        assert bulk==read(surf) and prior['sha256']==check['parent']
        bulk[k]=book['row']
        save(surf,bulk)
    publish(c,root,project,roll=REACH[k])
    installed=read(root/'Checks'/'Fits.json')[k]
    assert installed['asset']==hashfile(root/(k+'.step'))
    series[k]=dict(**check,streams=book['streams'],glb=book['row']['sha256'],step=installed['asset'])
    save(archive,series)
    save(folder/(k+'-accepted.json'),packet)
    print('Installed',k,series[k]['streams'],flush=True)

if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('project',type=Path)
    p.add_argument('mode',choices=('proof','install'))
    p.add_argument('names',nargs='*')
    o=p.parse_args()
    assert __debug__ and set(o.names)<=set(REACH)
    with use('equipped'),setting(True),crown('fitted'):
        for c in GRID:
            if code(c)not in (o.names or REACH):continue
            assert o.root.name=='Forebody' and o.project.name=='paddock_atelier'
            (proof if o.mode=='proof' else install)(c,o.root,o.project)
