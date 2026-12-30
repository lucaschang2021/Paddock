"""Publish the removable nose-instrument pair without rebaking vehicle paint.

Run only after forebody_optics_check.py. Validate the candidate file on disk
before its atomic replacement. One staging path, no copies of the 8K layers.
The linked scenes themselves do not depend on the CAD or glTF files.
"""
from argparse import ArgumentParser
from pathlib import Path
from hashlib import sha256
import os
os.environ.setdefault('ATELIER_SERIES','track')
import json
import gc
import struct
from assembly import GROUPS,shared,specific
from edition import TRACK
from grid import GRID
from forebody_mould import use
from forebody_checks import number
from forebody_delivery import dimensions,model_file,connections
from forebody_press import packing
from glb import Binary,panels
from colourways import colours
from step import export


def read(path):
    return json.loads(path.read_bytes())


def save(path,value):
    pending=path.with_suffix('.pending')
    assert not pending.is_symlink() and not path.is_symlink()
    pending.write_text(json.dumps(value,ensure_ascii=False,indent=1,default=number,allow_nan=False),encoding='utf8')
    pending.replace(path)


def code(c):
    return c.code.replace(' ','-')


def hashfile(path):
    with path.open('rb') as f:
        from hashlib import file_digest
        return file_digest(f,'sha256').hexdigest()


def reuse_images(c,binary,source,*,circuit=None):
    inks={}
    with source.open('rb') as f:
        magic,version,n,length,chunk=struct.unpack('<4sIII4s',f.read(20))
        assert magic==b'glTF' and version==2 and chunk==b'JSON' and n==source.stat().st_size
        doc=json.loads(f.read(length))
        assert doc['asset']['extras']['code']==c.code
        first=28+length
        assert len(doc['images'])==len(doc['textures'])>=10
        for i,item in enumerate(doc['images']):
            assert item['mimeType']=='image/png'
            name=item['name']
            blob=doc['bufferViews'][item['bufferView']]
            f.seek(first+blob.get('byteOffset',0))
            data=f.read(blob['byteLength'])
            assert len(data)==blob['byteLength']
            if circuit is not None and name in ('circuit','circuit-rm','circuit-film'):
                data=(circuit/(name+'.png')).read_bytes()
            assert data[:8]==bytes.fromhex('89504e470d0a1a0a')
            assert name not in inks
            inks[name]=sha256(data).hexdigest()
            if name.endswith('-film'):
                layer=binary.layers.index(name[:-5])
                binary.films[layer]=i
            assert binary.view(data)==item['bufferView']
        assert all(z in inks and z+'-rm' in inks for z in binary.layers)
        binary.doc['textures']=doc['textures']
        binary.doc['images']=doc['images']
    return inks


def rebuild(c,source,staged):
    items=list(panels(c))
    packing(c,items,8192)
    binary=Binary(c,colours(c.id)['mixes'])
    hashes=reuse_images(c,binary,source)
    for i in range(len(GROUPS)):
        binary.group(c,i,[p for p in items if p.group==i])
    binary.save(staged)
    return hashes


def publish(root,tmp,c,mode,apply):
    ident=code(c)
    master=read(root/'Inspection.json')[ident]
    old=read(root/(mode+'.json'))[ident]
    base=read(root/'Grid.json')[GRID.index(c)]
    manifest=base
    part=shared()+specific(c)
    assert all(p.name.startswith('Camera 2 ')for p in part[-7:])
    if mode=='Connections':
        record=connections(c,part)
    else:
        ext='.step' if mode=='Dimensions' else '.glb'
        name=ident+ext
        target=root/name
        candidate=tmp/name
        assert not candidate.is_symlink() and not candidate.exists()
        assert target.is_file() and not target.is_symlink()
        origin=hashfile(target)
        # Resume only already verified individual atomic installations.
        if origin!=old['sha256']:
            receipt=tmp/(ident+'-'+mode+'.json')
            assert receipt.is_file(),(ident,mode,'unexpected host revision')
            saved=read(receipt)
            assert saved['row']['sha256']==origin
            return saved
        try:
            if mode=='Dimensions':
                manifest=export(c,tmp)
                record=dimensions(c,part,manifest,candidate)
                assert record['solids']==old['solids']+7
                for k in ('length','width','wheelbase','height'):
                    assert abs(record[k]-old[k])<.001
            else:
                inks=rebuild(c,target,candidate)
                gc.collect()
                record=model_file(c,part,candidate,master['sight'])
                assert record['variants']==old['variants']==5
                assert record['triangles']>old['triangles']
                record['paintSHA256']=inks
            report=dict(row=record,prior=origin,grid=manifest)
            assert hashfile(candidate)==record['sha256'] and hashfile(target)==origin
            if apply:
                save(tmp/(ident+'-'+mode+'.json'),report)
                candidate.replace(target)
            return report
        finally:
            if candidate.exists() and not candidate.is_symlink() and candidate.parent.resolve()==tmp:
                candidate.unlink()
    return dict(row=record)


def run(root,tmp,mode,only,apply):
    assert TRACK and __debug__ and root.is_dir() and tmp.is_dir() and tmp!=root
    assert root.drive.lower()==tmp.drive.lower()
    assert not apply or not only
    if apply:
        proof=read(root/'Optics.json')
        assert len(proof)==11 and all(row['optics']['occlusions']==0 for row in proof.values())
    report={}
    with use('equipped'):
        for c in GRID:
            ident=code(c)
            if only and ident not in only:continue
            print('Inspect',mode,ident,flush=True)
            batch=publish(root,tmp,c,mode,apply)
            report[ident]=batch
            res=batch['row']
            print('Checked',ident,res.get('solids',res.get('triangles',res.get('parts'))),flush=True)
            gc.collect()
    if apply:
        assert len(report)==len(GRID)
        if mode=='Dimensions':save(root/'Grid.json',[report[code(c)]['grid']for c in GRID])
        if mode!='Connections':
            save(root/('Previous'+mode+'.json'),{k:v['prior'] for k,v in report.items()})
        save(root/(mode+'.json'),{k:v['row'] for k,v in report.items()})
        for key in report:
            f=tmp/(key+'-'+mode+'.json')
            if f.is_file() and not f.is_symlink() and f.parent.resolve()==tmp:f.unlink()


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('temp',type=Path)
    parser.add_argument('mode',choices=('Dimensions','Surfaces','Connections'))
    parser.add_argument('--only',nargs='+')
    parser.add_argument('--install',action='store_true')
    a=parser.parse_args()
    run(a.root.resolve(),a.temp.resolve(),a.mode,a.only,a.install)
