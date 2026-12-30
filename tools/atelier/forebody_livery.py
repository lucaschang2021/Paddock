"""Register the exact pigment/film deltas on the existing Blender library.

Only a nonempty rectangle of the 8K plate survives in the linked scene.
No image scaling, geometry edits or second GLB file are needed.
"""
from argparse import ArgumentParser
from pathlib import Path
from hashlib import sha256
import os
import json
import io
import numpy as np
from PIL import Image,ImageChops,ImageFilter
os.environ.setdefault('ATELIER_SERIES','track')
from forebody_mould import use
import glb
from grid import GRID
from track_glb_check import decode


def fields(blob):
    doc,data=decode(blob)
    for name in ('circuit','circuit-rm'):
        image=next(d for d in doc['images'] if d['name']==name)
        yield bytes(data[image['bufferView']])


def embedded(layer):
    return Image.open(io.BytesIO(layer)).convert('RGB')


def cut(model,code,src,work,study):
    old=tuple(fields(model.read_bytes()))
    new=tuple((src/(name+'.png')).read_bytes() for name in ('circuit','circuit-rm'))
    # Block by channel to avoid retaining any full uncompressed 8K atlas.
    change=Image.new('L',(8192,8192),0)
    for a,b in zip(old,new,strict=True):
        before,after=embedded(a),embedded(b)
        for k in 'RGB':
            d=ImageChops.difference(before.getchannel(k),after.getchannel(k))
            change=ImageChops.lighter(change,d)
        del before,after
    change=change.point([0]+[255]*255)
    count=change.histogram()[-1]
    rect=change.getbbox()
    assert count<4500000 and (rect or code.endswith('-correction')),(code,count,rect)
    # The only non-identical areas are on the nose and its side print.
    bounds=change.getbbox()
    sizes=[]
    patches=[]
    def split(area):
        x,y,r,b=area
        q=change.crop(area).getbbox()
        if not q:return
        x,y,r,b=x+q[0],y+q[1],x+q[2],y+q[3]
        if (r-x)*(b-y)<6_000_000:
            patches.append((max(0,x-5),max(0,y-5),min(8192,r+5),min(8192,b+5)))
            return
        if r-x>b-y:
            mid=(x+r)//2
            split((x,y,mid,b))
            split((mid,y,r,b))
        else:
            mid=(y+b)//2
            split((x,y,r,mid))
            split((x,mid,r,b))
    if rect and code!='SF-26':
        split(rect)
    # SF-26 uses a higher resolution dedicated inlay in Blender. Its
    # circuit atlas is still checked below before the GLB is published.
    for key,content in zip(('paint','response'),new,strict=True):
        if not patches:break
        source=embedded(content)
        for i,region in enumerate(patches):
            mask=change.crop(region).filter(ImageFilter.MaxFilter(5))
            image=source.crop(region)
            image.putalpha(mask)
            suffix='-'+str(i) if i else ''
            name=work/(code+'-wrap-'+key+suffix+'.png')
            assert not name.is_symlink()
            image.save(name,compress_level=5)
            sizes.append(name.stat().st_size)
        del source
    print('Patches',patches,flush=True)
    rec=dict(code=code,pixels=count,box=bounds,boxes=patches,base=[sha256(p).hexdigest()for p in old],
             pressed=[sha256(p).hexdigest()for p in new],packed=sizes)
    (study/(code+'-transfer.json')).write_text(json.dumps(rec,indent=1),encoding='utf8')
    print(code,'changed',count,'rect',bounds,'packed',sizes,flush=True)


def stamp(c,work,folder,root,study,commit):
    code=c.code.replace(' ','-')
    model=root/(code+'.glb')
    with use('volume'):
        items=list(glb.panels(c))
        glb.assign_charts(c,items,8192)
        try:
            if not commit:
                glb.bake(folder,GRID.index(c),items,8192,c,[])
                cut(model,code,folder,work,study)
                return
            prev=json.loads((study/(code+'-transfer.json')).read_bytes())
            assert prev['base']==[sha256(x).hexdigest()for x in fields(model.read_bytes())]
            # The production brush is identical; the other four layers keep
            # their separate clear-coat stack and untouched colourways.
            def verify_maps(path):
                stamps=[sha256(x).hexdigest()for x in fields(path.read_bytes())]
                assert stamps==prev['pressed'],(code,'circuit pass differs from approved proof')
            glb.write_panels(GRID.index(c),c,root,folder,8192,items,True,proof=verify_maps)
        finally:
            glb.release_maps(folder)


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('area',type=Path)
    p.add_argument('codes',nargs='+')
    p.add_argument('--commit',action='store_true')
    args=p.parse_args()
    work=args.area/'latest/profile'
    study=args.area/'latest/checks'
    codes={c.code.replace(' ','-'):c for c in GRID}
    with glb.bake_space(work,args.area/'cache/bake') as folder:
        for code in args.codes:
            stamp(codes[code],work,folder,args.root,study,args.commit)
            assert not any(folder.iterdir())
