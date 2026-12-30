"""Index the exact existing painted faces for the new cockpit hardware.

No triangle soup is cached. These tables contain face ranges, signatures
and bounds. The studio can keep the UV and material assignments from the
original source, while taking the machined shapes from the Halo library.
"""
import os,sys,json
from hashlib import sha256
from argparse import ArgumentParser
from pathlib import Path
from collections import defaultdict
import numpy as np
from forebody_joint_plate import get,sha,write_json,SWATCH
from forebody_photograph import setup,mounted

COVER={'Halo','Halo post','Halo fairing','Halo crown vane','Halo foot',
       'Halo retention collar','Halo retention pin','Nose camera'}
SOCKET={'Cockpit shoulder rail','AMR26 raised shoulder','Cockpit return'}


def plan(root,code,with_seats=False):
    from forebody_front_package import glb,shared
    from forebody_panels import category
    from geometry import sample
    c,stock=mounted(code)
    cells=shared()
    pieces=cells+stock
    bands=defaultdict(list)
    labels=COVER|(SOCKET if with_seats else set())
    jobs={}
    inputs={}
    for key in ['Mount','Arc']+(['Sockets']if with_seats else []):
        file=root/'Checks'/(code+'-'+key+'.json')
        rec=get(file)
        assert sha(root/rec['file'])==rec['sha256']
        for q in rec['items']:
            if q['part']not in labels:continue
            k=q['id']
            assert pieces[k].name==q['part']and q['replace']and k not in jobs
            jobs[k]=dict(id=k,part=q['part'],volume=q['volume'],source=key,group=q['group'])
        inputs[file.name]=sha(file)
    assert set(jobs)=={j for j,p in enumerate(pieces)if p.name in labels}
    doc=get(root/'Checks'/(code+'-Display.json'))
    cuts={(r['group'],r['type']):r['omit']for r in doc['cuts']}
    # Use original addresses even on the four cars whose post had an
    # earlier revision. The sparse update preserves all UV indices.
    prior=glb.specific
    try:
        glb.specific=lambda car:stock if c is car else prior(car)
        panels=iter(glb.panels(c))
        for i,p in enumerate(pieces):
            n=1
            if p.material in glb.PAINTED or p.name=='Slick' or any(m in glb.PAINTED for _,m in p.lining):
                n+=len(p.lining)+2*int(bool(sample(p)[2]))
            for _ in range(n):
                q=next(panels)
                bands[q.group,category(q)].append((i,q))
        assert next(panels,None)is None
    finally:glb.specific=prior
    result=[]
    for (g,mat),segments in bands.items():
        if not any(i in jobs for i,_ in segments):continue
        bounds=defaultdict(list)
        cursor=vcount=0
        spans=[]
        verts=[];faces=[]
        for i,p in segments:
            end=cursor+len(p.f)
            point=np.ascontiguousarray(p.v[:,[0,2,1]])
            point[:,1]*=-1.
            if i in jobs:
                bounds[i].append(point)
                if spans and spans[-1]['id']==i:spans[-1]['end']=end
                else:spans.append(dict(id=i,start=cursor,end=end))
            faces.append(p.f.astype('i')+vcount);verts.append(point)
            cursor=end;vcount+=len(point)
        skip=cuts.get((g,mat),[])
        for q in spans:
            i=q['id']
            xyz=np.vstack(bounds[i])
            q['bounds']=(np.array([xyz.min(0),xyz.max(0)])*1000).round(4).tolist()
            replaced=[(a,b,ids)for a,b,ids in skip if a<q['end'] and b>q['start']]
            if replaced:
                assert len(replaced)==1 and replaced[0]==(q['start'],q['end'],[i])
                assert g in (3,4)and mat=='paint' and code in ('MCL40','AMR26')
                q['detached']=True
                q['installed']=[0,q['end']-q['start']]
                continue
            offset=sum(b-a for a,b,_ in skip if b<=q['start'])
            q['installed']=[q['start']-offset,q['end']-offset]
        u=np.vstack(verts).astype('f')
        f=np.vstack(faces).astype('i')
        for q in spans:
            f0=f[q['start']:q['end']]
            q['surface']=sha256(np.ascontiguousarray(u[f0])).hexdigest()
        result.append(dict(group=g,type=mat,verts=len(u),faces=len(f),spans=spans,
                    omit=skip,geometry=sha256(u).hexdigest(),indices=sha256(f).hexdigest()))
    served=[v['id']for q in result for v in q['spans']]
    assert sorted(set(served))==sorted(jobs)
    return dict(code=code,jobs=list(jobs.values()),panels=result,source=inputs,
                process=sha(Path(__file__)),shift=-c.front*.001)


if __name__=='__main__':
    ap=ArgumentParser()
    ap.add_argument('root',type=Path)
    ap.add_argument('latest',type=Path)
    ap.add_argument('codes',nargs='+',choices=SWATCH)
    ap.add_argument('--seats',action='store_true')
    args=ap.parse_args()
    assert __debug__ and args.latest==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    setup(args.root)
    for code in args.codes:
        guide=plan(args.root,code,args.seats)
        dst=args.latest/'checks'/(code+'-Register.json')
        write_json(dst,guide)
        print('Indexed',code,len(guide['jobs']),[(p['group'],p['type'],[s['id'] for s in p['spans']])for p in guide['panels']],flush=True)
