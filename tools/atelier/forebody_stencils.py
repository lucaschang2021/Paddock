"""Repress the cockpit transfers on the installed forebody only.

Use the approved UV layout and the current shader, then repack the two
paint maps and their optional thin-film mask and preserve every geometry stream and variant by hash.
Only one transient, independently verified GLB is allowed, in shared/.
"""
import argparse,gc,os,json
from pathlib import Path
from hashlib import sha256
os.environ.setdefault('ATELIER_SERIES','track')
import glb
from grid import GRID
from forebody_mould import use
from forebody_delivery import model_file
from forebody_release import read,save,code,hashfile
from forebody_press import register
from forebody_livery import cut,fields
from track_glb_check import decode,film_from_metal
from PIL import Image
from assembly import shared,specific

MODELS=('W17','MCL40','AMR26','A526','FW48','VF-26','MAC-26')


def exchange(c,old,new,bake):
    doc,streams=decode(old.read_bytes())
    buffer=glb.Binary(c)
    previous=doc['bufferViews']
    buffer.doc=doc
    buffer.doc['bufferViews']=[]
    layers={'circuit','circuit-rm'}
    # A pigment change can also change where the thin film is present.
    # Read only this finish. All four alternate liveries retain their bytes.
    if any(v['name']=='circuit-film'for v in doc['images']):
        path=bake/'circuit-film.png'
        assert not path.is_symlink()and not path.exists()
        with Image.open(bake/'circuit-rm.png')as source:
            film=film_from_metal(source)
        assert film.size==(4096,4096)
        film.save(path,compress_level=6)
        layers.add('circuit-film')
    change={v['bufferView']:v['name'] for v in doc['images'] if v['name'] in layers}
    assert set(change.values())==layers and len(change)==len(layers)
    for i,s in enumerate(streams):
        data=(bake/(change[i]+'.png')).read_bytes() if i in change else s
        assert buffer.view(data)==i
        # Keep ARRAY_BUFFER/ELEMENT_ARRAY_BUFFER and any explicit targets.
        if 'target'in previous[i]:
            buffer.doc['bufferViews'][i]['target']=previous[i]['target']
        updated=buffer.doc['bufferViews'][i]
        assert updated.keys()==previous[i].keys()
        if i not in change:assert updated['byteLength']==previous[i]['byteLength']
    buffer.save(new)
    after,views=decode(new.read_bytes())
    assert after==buffer.doc and len(views)==len(streams)
    for i,(x,y) in enumerate(zip(streams,views,strict=True)):
        if i not in change:assert sha256(x).digest()==sha256(y).digest(),i
    return {v['name']:sha256(views[v['bufferView']]).hexdigest() for v in after['images']}


def shoulder(items,model,bake):
    """Accept both inverse shoulder colours only on the marked body panels."""
    import numpy as np
    from PIL import ImageDraw,ImageChops
    from forebody_livery import embedded
    allow=Image.new('L',(8192,8192))
    draw=ImageDraw.Draw(allow)
    # In mm, the pinstripe moves between X=-1789 and -707. Include
    # the signwriter's overscan and the bake gutter of each UV island.
    sides=set()
    for p in items:
        if p.uv is None or glb.GROUPS[p.group] not in ('Chassis','Sidepod left','Sidepod right'):continue
        point=p.v[:,:3]*1000
        x,y,z=point[p.f.reshape(-1,3)].transpose(2,0,1)
        inside=(x.max(1)>-1810)&(x.min(1)<-680)&(y.max(1)>452)&(y.min(1)<659)
        if not inside.any():continue
        sides.update(np.sign(z[inside].mean(1)).tolist())
        tri=p.uv[p.f.reshape(-1,3)[inside]]*8192
        for box in np.hstack((tri.min(1)-18,tri.max(1)+18)).astype(int):
            draw.rectangle(tuple(map(int,box)),fill=255)
    assert {-1,1}<=sides,sides
    for old,layer in zip(fields(model.read_bytes()),('circuit','circuit-rm'),strict=True):
        path=bake/(layer+'.png')
        from io import BytesIO
        with Image.open(BytesIO(old))as pic:before=pic.copy()
        with Image.open(path)as pic:after=pic.copy()
        assert before.mode==after.mode=='RGBA'
        # The 8-bit repeated bake can round a few peripheral antialiased
        # pixels differently. Restore them from the installed, checked map.
        for k in 'RGBA':
            d=ImageChops.difference(before.getchannel(k),after.getchannel(k))
            stray=ImageChops.subtract(d,allow).getextrema()[1]
            print('Discard peripheral difference',layer,k,stray,flush=True)
            assert stray<=3,(layer,k,stray)
        before.paste(after,(0,0),allow)
        before.save(path,compress_level=5)
        del before,after,d


def press(c,folder,project,bake,*,trim=False):
    name=code(c)
    entries=read(folder/'Surfaces.json')
    current=entries[name]
    file=folder/(name+'.glb')
    stage=project/'shared'/(name+'.glb')
    work=project/'latest'/'profile'
    study=project/'latest'/'checks'
    key=name+('-register' if trim else '-blade')
    receipt=study/(key+'-transfer.json')
    ledger=folder/('Register.json' if trim else 'Blade.json')
    log=read(ledger) if ledger.exists() else {}
    if trim:
        book=study/(name+'-revised-Surfaces.json')
        original=read(book)
        assert original['row']==current and name=='MAC-26'
        assert read(study/(name+'-studio.json')).get('edition')!='fitted' or name in log
    if name in log and log[name]['asset']==hashfile(file):
        assert entries[name]['sha256']==log[name]['asset']
        print('Verified',name,flush=True)
        return
    print('Transfer',name,flush=True)
    assert not stage.exists() and not stage.is_symlink()
    assert hashfile(file)==current['sha256'] and not file.is_symlink()
    try:
        items=list(glb.panels(c))
        if trim:
            # The production bake uses the original double precision charts.
            # Imported float32 UVs have small rounding differences over the
            # whole sheet. Reproduce the installed chart before comparison.
            from forebody_press import packing
            packing(c,items,8192)
        else:register(c,items,folder)
        glb.bake(bake,GRID.index(c),items,8192,c,[])
        if trim:shoulder(items,file,bake)
        del items
        gc.collect()
        cut(file,key,bake,work,study)
        info=read(receipt)
        assert 30<info['pixels']<(8192**2*.011 if trim else 180000),(name,info['pixels'])
        assert info['base']==[current['paintSHA256'][q]for q in ('circuit','circuit-rm')]
        maps=exchange(c,file,stage,bake)
        assert info['pressed']==[maps[t]for t in ('circuit','circuit-rm')]
        gc.collect()
        row=model_file(c,shared()+specific(c),stage,read(folder/'Inspection.json')[name]['sight'])
        row['paintSHA256']=maps
        assert row['triangles']==current['triangles'] and row['variants']==current['variants']==5
        assert all(maps[t]==v for t,v in current['paintSHA256'].items() if t not in ('circuit','circuit-rm','circuit-film'))
        assert hashfile(file)==current['sha256']
        log[name]=dict(transfer=info,previous=current['sha256'],asset=row['sha256'])
        entries[name]=row
        stage.replace(file)
        if trim:
            save(book,{**original,'row':row,'register':log[name]})
        save(ledger,log)
        save(folder/'Surfaces.json',entries)
        print('Fitted',name,info['pixels'],'texels',row['sha256'][:12],flush=True)
    finally:
        if stage.exists()and not stage.is_symlink():stage.unlink()
        glb.release_maps(bake)
        gc.collect()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('project',type=Path)
    p.add_argument('codes',nargs='*',choices=MODELS)
    p.add_argument('--trim',action='store_true',help='Register the Cadillac two-ink script after the geometry pass')
    o=p.parse_args()
    if o.trim:assert o.codes==['MAC-26']
    assert __debug__ and glb.TRACK
    with use('equipped'),glb.bake_space(o.project/'latest'/'profile',o.project/'cache'/'bake')as b:
        for name in (o.codes or MODELS):
            c=next(c for c in GRID if code(c)==name)
            press(c,o.root,o.project,b,trim=o.trim)
            assert not any(b.iterdir())