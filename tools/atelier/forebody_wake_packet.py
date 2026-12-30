"""Transfer the reopened wake solids and register old faces for replacement."""
from collections import defaultdict
from pathlib import Path
from hashlib import sha256
import json,sys,io
import numpy as np
from forebody_wake_cut import CAR,GROUPS,reimport,data,digest,shared,specific
from forebody_joint_mesh import tessellate
from forebody_panels import category
from geometry import sample
import glb


def bands(root,items):
    """The unmodified display addresses, grouped as authored by the GLB writer."""
    targets={r['id']:r for r in items}
    sources=shared()+specific(CAR)
    cuts=json.loads((root/'Checks/RB22-Display.json').read_bytes())['cuts']
    assert not any(q['group']==7 and q['omit']for q in cuts)
    stream=iter(glb.panels(CAR))
    counts=defaultdict(lambda:[0,0])
    layers=defaultdict(list)
    for i,p in enumerate(sources):
        n=1
        if p.material in glb.PAINTED or p.name=='Slick'or any(m in glb.PAINTED for _,m in p.lining):
            n+=len(p.lining)+2*int(bool(sample(p)[2]))
        for _ in range(n):
            panel=next(stream)
            if p.group!=7:continue
            assert panel.group==7
            k=category(panel)
            tally=counts[k]
            if i in targets:
                point=np.ascontiguousarray(panel.v[:,[0,2,1]],dtype='f')
                point[:,1]*=-1.
                tri=point[panel.f]
                if layers[k]and layers[k][-1][0]==i:
                    layers[k][-1][-1].append(tri)
                else:layers[k].append([i,tally[1],[tri]])
            tally[0]+=len(panel.v)
            tally[1]+=len(panel.f)
    assert next(stream,None)is None
    result=[];served=[]
    for key,segments in layers.items():
        spans=[]
        for i,start,arrays in segments:
            section=np.vstack(arrays)
            pair=[section.min(axis=(0,1)),section.max(axis=(0,1))]
            spans.append(dict(id=i,start=start,end=start+len(section),installed=[start,start+len(section)],
                bounds=np.round(np.array(pair)*1000,4).tolist(),surface=sha256(np.ascontiguousarray(section)).hexdigest()))
            served.append(i)
        n,m=counts[key]
        result.append(dict(group=7,type=key if key=='paint'else int(key),verts=n,faces=m,spans=spans))
    assert sorted(served)==sorted(targets)
    return result


def packet(root):
    info=data(root)
    work=reimport(root/info['file'],CAR,info['items'],**GROUPS)
    panels=bands(root,info['items'])
    parts=[];pack={}
    for r in info['items']:
        shape=work[r['local']]
        row,(v,f,n,_)=tessellate(shape,r['part'])
        assert abs(row['exact']/r['volume']-1.)<.000002
        i=r['id']
        row.update(id=i,name=r['part'],part=r['part'],group=7,title=r['title'],material=r['material'])
        parts.append(row)
        for k,a in zip('vfn',(v,f,n),strict=True):pack[str(i)+k]=a
    record=dict(code='RB22',source=info['sha256'],script=digest(Path(__file__)),
                jobs=parts,panels=panels,shift=-CAR.front*.001)
    pack['manifest']=np.frombuffer(json.dumps(record,allow_nan=False).encode(),dtype='u1')
    return record,pack


if __name__=='__main__':
    rec,product=packet(Path(sys.argv[1]))
    if '--inspect' in sys.argv:
        print([(q['type'],q['verts'],q['faces'],len(q['spans']))for q in rec['panels']])
        for q in rec['jobs']:
            print(q['id'],q['name'],q['triangles'],round(q['error'],6),q['fallbackCount'])
    else:
        binary=io.BytesIO()
        np.savez(binary,**product)
        sys.stdout.buffer.write(binary.getvalue())
