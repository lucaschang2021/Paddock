"""Polygon provenance for live, non-destructive trim in the painted studio.
No geometry or texture data is baked here. Offsets refer to the full,
unmodified panel stream in metres and the original per-material face order.
"""
from pathlib import Path
from hashlib import sha256
from collections import defaultdict
import os,sys,json
import numpy as np
os.environ.setdefault('ATELIER_SERIES','track')
from forebody_rim_package import CARS,read,use,shared,specific,digest,panels,sample
from forebody_panels import category,arrays
from glb import PAINTED

def sheets(root,code):
    kit=read(root/'Checks'/(code+'-Rear.json'))
    assert kit['sha256']==digest(root/kit['file'])
    # Old complete parts have to be removed on *all* their materials,
    # including inner lining and independent UV seam/cap panels.
    target={q['id']:q for q in kit['items'] if q['replace']}
    stream=defaultdict(list)
    # The studio keeps the seven optical pieces as separate objects.
    with use('volume'):
        car=CARS[code]
        parts=shared()+specific(car)
        packet=iter(panels(car))
        for i,p in enumerate(parts):
            count=1
            if p.material in PAINTED or p.name=='Slick' or any(m in PAINTED for _,m in p.lining):
                count+=len(p.lining)+2*int(bool(sample(p)[2]))
            for j in range(count):
                tile=next(packet)
                k=str(tile.group)+'-'+str(category(tile))
                if i in target:
                    assert p.name==target[i]['part'] and tile.group==target[i]['group']
                stream[k].append((i,tile))
        assert next(packet,None)is None
    records={}
    found=set()
    for key,tiles in stream.items():
        if not any(i in target for i,p in tiles):continue
        pts,f=arrays([p for i,p in tiles])[key]
        # Each section is validated using original face indices and positions,
        # so a new tessellation, composition or slide cannot void the cut.
        cur=0
        strips=[]
        for i,p in tiles:
            stop=cur+len(p.f)
            if i in target:
                found.add(i)
                if strips and strips[-1]['id']==i and strips[-1]['end']==cur:
                    strips[-1]['end']=stop
                else:strips.append(dict(id=i,start=cur,end=stop))
            cur=stop
        assert cur==len(f)
        for s in strips:
            t=f[s['start']:s['end']]
            ix=np.unique(t.ravel())
            s.update(triangles=sha256(t.astype('<i4')).hexdigest(),landmarks=[
                [int(k),*map(float,pts[k,:3])] for k in ix[np.linspace(0,len(ix)-1,9,dtype='i')]])
        records[key]=dict(points=len(pts),faces=len(f),items=strips,paint=key.endswith('-paint'))
    assert found==set(target) and len(found)==kit['parts']-12
    for item in target.values():
        if item['role']==13:
            assert any(s['id']==item['id'] and g['paint']for g in records.values() for s in g['items'])
    return dict(front=car.front*.001,stock=kit['geometry'],sha256=kit['sha256'],records=records)

if __name__=='__main__':
    root=Path(sys.argv[1])
    assert __debug__ and root.name=='Forebody'
    report=sheets(root,sys.argv[2])
    print('ATELIER_INDEX_V1')
    print(json.dumps(report,allow_nan=False,separators=(',',':')))
