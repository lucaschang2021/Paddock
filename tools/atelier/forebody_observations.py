"""Compare the existing oblique point sets to the actual packed, posed car.

All image coordinates use the original wheel calibration (768 by 432).
No photo is modified or embedded. A mark may correspond to a paint change,
an internal feature or a tangent hidden by another assembly. Never discard
a mark or use a two-dimensional offset to alter the assembled car.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import os
import numpy as np
os.environ.setdefault('ATELIER_SERIES','track')

from edition import ASSETS
from forebody_mould import use
from forebody_checks import placed,skin,GRID
from track_projection import lens
from track_outlines import SCALE,exposures,shell_paths,labels_at
from track_root_check import HALO
from track_bridge_check import NOSE
from ray_tree import read_block
from nose_registration import Fit,CAMERA
from sculpt import shared,specific,part_mesh


def packed(part):
    xyz,tri=part_mesh(part)
    return np.rint(xyz[:,:3].astype('f')*8.).astype(float)*.125,tri.astype('i')


def contents(raw,c):
    base,_=read_block(raw,0)
    labels=[]
    for part in shared():
        labels.extend([part.name]*len(part_mesh(part)[0]))
    labels.extend(['Floor catcher']*4)
    assert len(base)==len(labels)
    names=[]
    v,f=read_block(raw,GRID.index(c)+1)
    for part in specific(c):
        points,edges=packed(part)
        a=len(names)
        names.extend([part.name]*len(points))
        b=len(names)
        if part.name in HALO or part.name==NOSE:
            assert np.array_equal(v[a:b,:3],points*8),(c.id,part.name)
            tri=f[(f[:,0]>=a)&(f[:,0]<b)].astype('i')-a
            assert np.array_equal(edges,tri),(c.id,part.name,'faces')
    assert len(v)==len(names)
    one=np.asarray(names)
    def pick(mask):
        ids=np.flatnonzero(mask)
        tri=f[mask[f[:,0]]]
        assert mask[tri].all()
        return (v[ids,:3].astype(float)*.125,np.searchsorted(ids,tri).astype('i'))
    ids=np.flatnonzero(one==NOSE)
    assert ids[-1]-ids[0]+1==len(ids)
    return (ids[0],ids[-1]+1),labels+names,pick(one==NOSE),pick(np.isin(one,list(HALO)))


def project_contacts(c,fit,old,new,scene,xyz,tri,names):
    before,now=[fit.errors(p.data[0],contacts=True)for p in (old,new)]
    # Check both sides of the calculated tangent with first-hit rays
    # independent of the truncated shell used by Fit.
    points=np.array([p['hit'] for p in now])
    spots=np.stack([fit.p,points-fit.normal,points+fit.normal],axis=1)
    centre,axes,back,distance,ratio,anchor=lens(fit.pose)
    origin=centre+back*distance
    rays=(spots-anchor)@axes/ratio-back*distance
    casts=rays.reshape(-1,3)
    hit=scene.run(np.broadcast_to(origin*.001,casts.shape).astype('f'),casts.astype('f'))
    assert hit.min()>=-1 and hit.max()<len(tri)
    marks=[]
    for i,(a,b,indices) in enumerate(zip(before,now,hit.reshape(-1,3),strict=True)):
        visible=[names[tri[x,0]] if x>=0 else 'Sky' for x in indices]
        count=visible[1:].count(NOSE)
        kind='limit' if b['limit'] else ('masked','edge','inside')[count]
        xf=None
        if indices[0]>=0:
            u,v,w=xyz[tri[indices[0]]]
            plane=np.cross(v-u,w-u)
            scale=(plane@(u-origin))/(plane@rays[i,0])
            xf=round(float(origin[0]+scale*rays[i,0,0]-c.front),3)
        marks.append(dict(index=i+1,point=fit.p[i].tolist(),prior=a['offset'],priorHit=a['hit'],priorLimit=a['limit'],
                          **b,markXF=xf,first=visible[0],sides=visible[1:],reading=kind))
    return marks


def inspect(c,raw,record):
    fit=Fit(c)
    cam=CAMERA[c.id]
    old=skin(placed(c,'detail'))
    new=skin(placed(c,'volume'))
    shell,names,mounted,halo=contents(raw,c)
    for view,scene,labels,xyz,tri in exposures(raw,c,shell,names):
        if view!='angle':continue
        field=labels_at(c,cam,False,scene,labels)
        marks=project_contacts(c,fit,old,new,scene,xyz,tri,names)
        break
    paths={}
    coverage={}
    for key,part,h in [('body',mounted,False),('halo',halo,True),('prior',packed(old),False)]:
        paths[key],coverage[key]=shell_paths(c,cam,False,None if key=='prior' else field,part,hoop=h)
    assert paths['body']['clear'] and paths['halo']['clear'] and paths['prior']['prior']
    def mae(k,rows):
        return round(float(np.mean([abs(p[k])for p in rows])),5) if rows else None
    for key,tag in [('prior','prior'),('offset','current')]:
        assert abs(mae(key,marks)-record['camera'][tag]['obliquePx'])<.00002
    result=dict(model=c.code,paths=paths,coverage=coverage,points=marks,
                counts=dict(Counter(q['reading'] for q in marks)),scale=SCALE,lens=cam['lens'],
                full=[mae(k,marks) for k in ('prior','offset')])
    print(c.code,len(marks),result['counts'],result['full'],flush=True)
    return result


def run(folder,codes):
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    info=json.loads((folder/'Inspection.json').read_bytes())
    data={}
    from forebody_mould import inspection_edition
    with use(inspection_edition()):
        for c in GRID:
            code=c.code.replace(' ','-')
            if not codes or code in codes:
                data[code]=inspect(c,raw,info[code])
    if not codes:
        assert len(data)==len(info)==11
        report=dict(frame=[768,432],mesh=sha256(raw).hexdigest(),rows=data)
        dest=folder/'Oblique.json'
        assert not dest.is_symlink()
        temp=dest.with_suffix('.pending')
        assert not temp.is_symlink()
        temp.write_text(json.dumps(report,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf8')
        temp.replace(dest)


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('codes',nargs='*',help='Only print a subset without publishing')
    args=p.parse_args()
    run(args.folder,args.codes)
