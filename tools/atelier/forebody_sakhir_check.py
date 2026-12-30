"""Check each interchangeable airbox against STEP, packed buffers and Embree."""
from hashlib import sha256
import json
from pathlib import Path
import numpy as np

import track_fit
from ray_tree import read_block
from forebody_sakhir_fit import verify,digest
from track_sakhir_mobile import ROWS,author_hashes

HERE=Path(__file__).resolve().parent


def checked(code,root,receipts,buffers,drive):
    slot=ROWS[code]
    def report(t):
        return json.loads((receipts/'Checks'/(code+'-'+t+'.json')).read_bytes())
    path=root/'Checks'/(code+'-Sakhir.json')
    spec=json.loads(path.read_bytes())
    verify(root,spec)
    receipt=report('Change')
    record=report('ChangeRays')
    assert receipt['code']==spec['code']==code and receipt['slot']==slot
    assert receipt['kit']==digest(path) and receipt['step']==spec['sha256']
    assert receipt['sources']==author_hashes()
    file=buffers/(code+'.fit')
    data=file.read_bytes()
    assert len(data)==receipt['size'] and receipt['file']==file.name
    assert sha256(data).hexdigest()==receipt['sha256']
    parent_mesh=None
    variant=None
    for ext,(_,count,old,n,source,target) in track_fit.records(data,slot).items():
        raw=(buffers/('Atelier.'+ext)).read_bytes()
        item=receipt['archives'][ext]
        assert item==dict(old=old,new=n,instructions=count,source=source.hex(),target=target.hex())
        packed=track_fit.extract(data,ext,raw,slot)
        assert len(packed)==n and sha256(packed).digest()==target
        if ext=='mesh':
            parent_mesh=raw
            variant=packed
            assert item['source']==drive['mesh']
        else:
            pos=16 if ext in ('light','rays') else 20
            assert packed[pos:pos+32].hex()==receipt['archives']['mesh']['target']
    for key,ext in [('geometry','mesh'),('light','light'),('trees','rays')]:
        assert record[key]==receipt['archives'][ext]['target']
    for k,f in [('shader','ray.glsl'),('assembly','ray.js'),('shading','secondary.glsl')]:
        assert record[k]==digest(HERE/f)
    assert record['reference']=='Embree' and record['cameraViews']==[0,4,5,11,12]
    a,=record['results']
    assert a['code']==code and a['count']==record['occupied']>20000
    assert a['hit']==record['secondaryHits']>5000
    assert a['maxErrorMM']<1. and not any(a[k] for k in ('wrong','extra','missing','overflow','tag'))
    assert all(np.array_equal(u,v)for u,v in zip(read_block(parent_mesh,0),read_block(variant,0),strict=True))
    v,f=read_block(parent_mesh,slot+1)
    w,g=read_block(variant,1)
    assert len(w)==receipt['vertices'] and len(g)==receipt['triangles']
    assert len(v)==receipt['originalVertices'] and len(f)==receipt['oldTriangles']
    start,stop=receipt['foilVertices']
    i,j=receipt['foilFaces']
    assert stop-start==2800 and j-i==5144 and np.all(w[start:stop,6]==160)
    assert g[i:j].min()>=start and g[i:j].max()<stop
    mask=np.ones(len(v),bool)
    if code=='RB22':
        assert len(w)==len(v) and len(f)-len(g)==128
        assert np.array_equal(f[:i],g[:i]) and np.array_equal(f[i+5272:],g[j:])
        assert f[i:i+5272].min()>=start and f[i:i+5272].max()<stop
        mask[start:stop]=False
    else:
        assert start==len(v) and stop==len(w) and i==len(f)
        assert np.array_equal(g[:i],f)
        for tag in ('Duct','Scoop'):
            assert digest(root/'Checks'/(code+'-'+tag+'.json'))==receipt['entries'][tag]
        group=drive['cars'][code]['ductSpans']
        for span,actual in zip(group,receipt['wideEntry'].values(),strict=True):
            assert actual['vertices']==span['vertices'] and actual['part']==span['name']
            x,y=span['vertices']
            assert np.array_equal(v[x:y,6],w[x:y,6]) and np.any(v[x:y,:3]!=w[x:y,:3])
            mask[x:y]=False
    assert mask.sum()==receipt['retainedVertices']
    assert np.array_equal(v[mask,:7],w[:len(v),:7][mask])
    assert len(receipt['assembly'])==2
    for part in receipt['assembly']:
        assert part['minBite']>0. and part['capMin']>0. and part['probes']>=800
        assert part['mobileArea']>0. and part['mobileFaces']==2572
    return dict(archive=receipt['sha256'],check=digest(receipts/'Checks'/(code+'-Change.json')),
                rays=digest(receipts/'Checks'/(code+'-ChangeRays.json')),kit=receipt['kit'],
                occupied=record['occupied'],reflected=record['secondaryHits'],maximumMM=a['maxErrorMM'])
