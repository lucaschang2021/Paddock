"""Switchable photographic nose options for the two live renderers.

Keep the original six signed race archives unmodified. A single-car option
contains a checked PFT1 recipe for each of the mesh and its five auxiliary
archives. Variant identifiers occupy 100 + row, distinct from track options.
The hidden seats and quick-release recesses remain in the full-size model.
"""
from hashlib import sha256
from pathlib import Path
import os,sys,struct,json,time
from dataclasses import replace
import numpy as np
os.environ.update(ATELIER_SERIES='track',ATELIER_FOREBODY='equipped',
                  ATELIER_DRIVE_PASS='installed',ATELIER_BODY_PASS='surface',
                  ATELIER_SECTION_PASS='fitted',ATELIER_RETURN='fitted')
if __name__=='__main__':
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))
import track_r26_mobile as t
from track_fit import HEADER,ENTRY,OP,START,FORMATS,LITERAL,LIMIT
from forebody_front_package import fingerprint
from forebody_planform_fit import verify,read,digest
from forebody_planform import reform
from forebody_drive_check import closed,packed
ROWS={'R26':9,'MAC-26':10,'A526':5}
HERE=Path(__file__).resolve().parent


def encode_recipe(report,parts,slot):
    # This namespace is outside the four authenticated event option IDs.
    # Leave the original event encoder and all its receipts immutable.
    assert slot in ROWS.values() and set(parts)==set(FORMATS)
    out=bytearray(START)
    HEADER.pack_into(out,0,0x31544650,1,slot+100,len(FORMATS))
    report['archives']={}
    for i,name in enumerate(FORMATS):
        parent=t.data(name)
        chunks=parts[name]
        packet=t.target(chunks)
        assert 0<len(packet)<=LIMIT
        start=len(out)
        def literal(p):
            if p:
                out.extend(OP.pack(LITERAL,len(p)))
                out.extend(p)
        for offset,fresh in chunks:
            if offset is None or offset+len(fresh)>len(parent):
                literal(fresh)
                continue
            assert offset>=0
            values=np.frombuffer(parent,'B',count=len(fresh),offset=offset)
            equal=values==np.frombuffer(fresh,'B')
            runs=np.flatnonzero(np.diff(equal,prepend=False,append=False)).reshape(-1,2)
            at=0
            for a,b in runs[runs[:,1]-runs[:,0]>=23]:
                literal(fresh[at:a])
                out.extend(OP.pack(offset+int(a),int(b-a)))
                at=b
            literal(fresh[at:])
        h,g=sha256(parent).digest(),sha256(packet).digest()
        ENTRY.pack_into(out,HEADER.size+ENTRY.size*i,start,len(out)-start,len(parent),len(packet),h,g)
        report['archives'][name]=dict(bytes=len(out)-start,target=g.hex(),origin=h.hex())
    assert len(out)<=LIMIT
    return bytes(out)


def replay(payload,c,signed=None):
    slot=ROWS[c]
    assert START<len(payload)<=LIMIT and HEADER.unpack_from(payload)==(0x31544650,1,slot+100,len(FORMATS))
    end=START
    mesh_hash=None
    for i,kind in enumerate(FORMATS):
        p,n,length,size,h,g=ENTRY.unpack_from(payload,HEADER.size+i*ENTRY.size)
        assert p==end and OP.size<=n<=min(9*size,LIMIT) and 0<size<=LIMIT
        end=p+n
        assert end<=len(payload)
        data=memoryview(t.data(kind))
        assert length==len(data) and sha256(data).digest()==h
        raw=bytearray()
        while p<end:
            assert p+8<=end
            at,count=OP.unpack_from(payload,p)
            p+=OP.size
            assert 0<count<=size-len(raw)
            if at==LITERAL:
                assert p+count<=end
                raw+=payload[p:p+count]
                p+=count
            else:
                assert at+count<=length
                raw+=data[at:at+count]
        assert len(raw)==size and sha256(raw).digest()==g
        if signed:assert signed['archives'][kind]['target']==g.hex()
        if kind=='mesh':
            mesh_hash=g
            assert HEADER.unpack_from(raw)==(0x50444631,2,2,16)
            t.bv.read_block(raw,1)
        else:
            d=16 if kind in ('light','rays') else 20
            assert raw[d:d+32]==mesh_hash
        del raw,data
    assert end==len(payload)


def exchange(items,c,design):
    shell,=(j for j,p in enumerate(items)if p.name=='Survival cell and nose')
    original=items[shell]
    assert fingerprint(original.data[0])==design['parent']
    new=items.copy()
    new[shell]=reform(original,c)
    assert shell==0
    ids=[shell]
    if c=='A526':
        from forebody_planform_lift import install
        ids=install(items,new)
    assert fingerprint(new[shell].data[0])==design['net']
    return new,ids


def compute(source,stats,design,slot,trial=False):
    car=t.GRID[slot]
    common_masks=[]
    order=[]
    shared=t.model(t.common(),common_masks,order)
    t.ir.check_mesh(source,0,shared,order)
    revisions=t.unique(car)
    parts,ids=exchange(revisions,car.code,design)
    layout=[]
    masks=common_masks.copy()
    body=t.model(parts,masks,layout)
    print('Bind',car.code,len(body[0]),ids,flush=True)
    # Validate each small changed span by itself before the full light solve.
    old,faces=t.bv.read_block(source,slot+1)
    regions=np.zeros(len(old),bool)
    for j in ids:
        lo=sum(r[1] for r in layout[:j])
        hi=lo+layout[j][1]
        previous=packed(*t.part_mesh(revisions[j]))[0]
        assert np.array_equal(old[lo:hi,:7],previous),j
        current,tri=packed(*t.part_mesh(parts[j]))
        volume=closed(current,tri,parts[j].name)
        assert volume>0 and np.array_equal(previous[:,6],current[:,6])
        if j==ids[0]:
            assert np.array_equal(previous[:,0],current[:,0])
            ref=design['items'][0]['volume']
            assert abs(volume/ref-1.)<.006
        stats.setdefault('spans',[]).append(dict(start=lo,end=hi,name=parts[j].name,volume=volume))
        regions[lo:hi]=True
    if trial:return
    ao=t.occlusion(shared,body,car,False,128,masks)
    layout0,base=t.block(source,0)
    layout1,block=t.block(source,slot+1)
    layout2,draw=t.encode(body,ao,layout=layout)
    assert layout1[0]==layout2[0]
    head=HEADER.pack(0x50444631,2,2,16)+HEADER.pack(48,*layout0)
    head+=HEADER.pack(48+len(base[1]),*layout2)
    blocks=[(None,head),base,(block[0],draw+bytes(-len(draw)%16))]
    vertex,tables=t.bv.read_block(t.target(blocks),1)
    assert np.array_equal(old[:,6],vertex[:,6])
    assert np.array_equal(vertex[~regions,:7],old[~regions,:7])
    assert np.array_equal(faces[~regions[faces].any(1)],tables[~regions[tables].any(1)])
    lattice=abs(vertex[:,:3]/8-body[0][:,:3])
    pos=lattice[regions].max()
    # Only the newly machined spans undergo nearest 0.125 mm packing here.
    # Keep every other vertex byte-identical to the shipped track model.
    # Its topology safeguard had to take a neighbouring grid point at two
    # corners on the original A526 rear flap. Verify both locations by part.
    inherited=np.flatnonzero((lattice.max(1)>.062501)&~regions)
    limits=np.cumsum([part[1] for part in layout])
    names=[layout[int(np.searchsorted(limits,i,side='right'))][0] for i in inherited]
    assert names==(['Active rear flap']*2 if car.code=='A526' else []),names
    assert np.array_equal(vertex[inherited,:7],old[inherited,:7])
    assert lattice[~regions].max()<=.085001
    stats.update(unchangedExceptions=inherited.tolist(),unchangedMaxMM=float(lattice[~regions].max()))
    norm=abs(vertex[:,3:6]/32767.-body[0][:,3:6]).max()
    assert pos<=.062501 and norm<=.0000154 and np.all(vertex[:,1]>=0)
    changed=np.any(old[:,:6]!=vertex[:,:6],axis=1)
    stats.update(vertices=int(changed.sum()),maxErrorMM=float(pos),normalError=float(norm),
                 aoChanged=int(np.count_nonzero(vertex[:,7]!=old[:,7])),faces=len(tables))
    assert changed.sum()>100 and stats['aoChanged']>0
    return blocks,shared,body,masks

def generate(root,c,mode):
    assert __debug__ and t.TRACK and mode in ('test','publish','verify','recheck')
    slot=ROWS[c]
    assert t.GRID[slot].code==c
    stats_path=root/'Checks'/(c+'-PlanformDrive.json')
    output=t.ASSETS/(c+'-Nose.fit')
    assert output.resolve()==HERE.parents[1]/'Paddock'/'Resources'/'Track'/output.name
    design=verify(root,c)
    proof={'kit':digest(root/'Checks'/(c+'-Planform.json')),'file':output.name,
           'slot':slot,'code':c,'id':100+slot,'net':design['net'],'source':design['sha256'],
           'authors':{p:digest(HERE/p)for p in ('forebody_planform_drive.py',
            'forebody_planform_lift.py','track_fit.py','track_r26_mobile.py','sculpt.py','mobile_geometry.py',
            'compact_faces.py','ray_tree.py','irradiance.py','floor_light.py',
            'wet_floor.py','distance_field.py')}}
    if mode=='recheck':
        # Rebuild the mesh and replay all six signed streams. Accept a
        # validation change only when the installed data remain identical.
        ref=digest(stats_path)
        earlier=read(stats_path)
        assert stats_path.resolve()==stats_path and output.is_file()
        assert digest(output)==earlier['sha256']
        replay(output.read_bytes(),c,earlier)
        # Geometry provenance may now include a wider audit. The exact
        # input net, STEP asset, encoded mesh and other streams must agree.
        assert all(earlier[k]==v for k,v in proof.items() if k not in ('authors','kit'))
        assert all(earlier['authors'][k]==v for k,v in proof['authors'].items()
                   if k not in (Path(__file__).name,'forebody_planform_lift.py'))
        mesh=t.data('mesh')
        blocks,shared,body,masks=compute(mesh,proof,design,slot)
        assert sha256(t.target(blocks)).hexdigest()==earlier['archives']['mesh']['target']
        assert all(earlier[k]==v for k,v in proof.items() if k in earlier and k not in ('authors','kit'))
        report=(json.dumps(dict(earlier,**proof),indent=1,allow_nan=False)+'\n').encode()
        if stats_path.read_bytes()!=report:
            pending=stats_path.with_suffix('.pending')
            assert not pending.exists() and not pending.is_symlink()
            with pending.open('xb')as target:target.write(report)
            assert digest(stats_path)==ref and pending.read_bytes()==report
            pending.replace(stats_path)
        print('Confirmed existing mesh',c,proof['maxErrorMM'],flush=True)
        return
    if mode=='verify' or stats_path.exists():
        stats=read(stats_path)
        assert all(stats[k]==v for k,v in proof.items())
        assert digest(output)==stats['sha256']
        replay(output.read_bytes(),c,stats)
        print('Replayed',c,stats['vertices'],stats['size'],flush=True)
        return
    assert not output.exists() and not output.is_symlink()
    print('Load',c,flush=True)
    mesh=t.data('mesh')
    main=sha256(mesh).digest()
    for name in FORMATS[1:]:
        at=16 if name in ('light','rays')else 20
        assert t.data(name)[at:at+32]==main
    draw=compute(mesh,proof,design,slot,trial=mode=='test')
    if mode=='test':
        print('Local mesh',c,proof['spans'],flush=True)
        return
    blocks,shared,body,masks=draw
    del draw
    raw=t.target(blocks)
    sig=sha256(raw).digest()
    result={'mesh':blocks}
    result.update(t.lighting(blocks,sig,mesh,shared,body,masks,proof,slot))
    del mesh,shared,body,masks
    result['rays']=t.trees(raw,sig,proof,slot)
    data=encode_recipe(proof,result,slot)
    del result,raw
    replay(data,c,proof)
    proof.update(size=len(data),sha256=sha256(data).hexdigest())
    report=(json.dumps(proof,indent=1,allow_nan=False)+'\n').encode('utf8')
    assert not output.exists() and not stats_path.exists()
    t.publish(output,data)
    t.publish(stats_path,report)
    print('Drive',c,proof['vertices'],proof['maxErrorMM'],proof['size'],flush=True)


if __name__=='__main__':
    for code in sys.argv[3:]:
        generate(Path(sys.argv[1]).resolve(),code,sys.argv[2])
