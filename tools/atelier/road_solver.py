"""Fit bounded powers of real light groups to small registered regions.

Optional local photometry. Each process consumes one linear Cycles exposure.
The road surface and sky are weak constraints. No image, spatial correction,
or reference coordinate is needed by the renderer to use the fitted powers.
"""
from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np
import OpenEXR
from scipy.ndimage import gaussian_filter
from scipy.optimize import least_squares

from grid import GRID
from photometry import readings
from profile_solver import display
from road_meter import BANDS, BOXES, FRAME


def sample(file,car,photo):
    info=json.loads(file.with_suffix('.json').read_bytes())
    if info['code']!=car.code.replace(' ','-') or info['view']!='angle':
        raise ValueError('Wrong chassis or camera group')
    if info['look']!='AgX - Medium High Contrast':
        raise ValueError('Display transform mismatch')
    w,h=info['width'],info['height']
    if 9*w!=16*h:raise ValueError('Road image must be 16:9')
    boxes=dict(zip(BANDS,BOXES[car.id],strict=True))
    src=readings(photo,boxes,frame=FRAME)
    wanted=np.array([src[k]['levels'] for k in BANDS])
    pixels=np.arange(w*h).reshape(h,w)
    sample=[]
    cuts=[0]
    rng=np.random.default_rng(1509)
    for name in BANDS:
        parts=[]
        for box in boxes[name]:
            x,y,u,v=np.rint(np.array(box)*w/FRAME[0]).astype(int)
            parts.append(pixels[y:v,x:u].reshape(-1))
        ix=np.concatenate(parts)
        if len(ix)<32:raise ValueError((name,'Empty sample'))
        if len(ix)>2016:ix=rng.choice(ix,2016,replace=False)
        sample.append(ix)
        cuts.append(cuts[-1]+len(ix))
    index=np.concatenate(sample)
    groups=info['groups']
    names=list(groups)+['World']
    ids=[g['id'] for g in groups.values()]+['World']
    with OpenEXR.File(str(file)) as exr:
        channels={n:ch for i in range(len(exr.parts)) for n,ch in exr.channels(i).items()}
        def linear(tag):
            key=next(k for k in channels if k==tag or k.endswith('.'+tag))
            data=channels[key].pixels[:,:,:3]
            if data.shape!=(h,w,3):raise ValueError(key)
            rgb=gaussian_filter(np.maximum(data,0.),(.75,.75,0))
            return rgb.reshape(-1,3)[index].astype(float)*2.**info['ev']
        lights=np.stack([linear('Combined_'+key) for key in ids],axis=2)
        # Brake lights, horizon signs and glowing pit surfaces stay fixed.
        fixed=np.maximum(0.,linear('Combined')-lights.sum(axis=2))
    return names,lights,fixed,wanted,cuts


def fit(file,car,photo):
    names,lights,fixed,wanted,cuts=sample(file,car,photo)
    n=len(names)
    weights=np.outer([.99,1.,.97,.42,.17],[.67,1.11,.929,.544])
    limits=np.array([.93 if g=='Late sun' else 1.21 if g=='World' else 1.64 for g in names])
    penalty=np.full(n,8.21)
    levels=np.array([.1,.5,.9,.98])
    def evaluate(q):
        gain=np.exp2(q)
        pred,grad=display(lights@gain+fixed)
        slope=np.einsum('ij,ijk->ik',grad,lights)*gain*np.log(2.)
        vals=[];jac=[]
        for a,b in zip(cuts,cuts[1:]):
            rank=np.argsort(pred[a:b])+a
            delta=max(1,round(.013*(b-a)))
            ids=np.clip(np.rint(levels*(b-a-1)).astype(int)[:,None]+
                        np.arange(-delta,delta+1),0,b-a-1)
            vals.append(pred[rank[ids]].mean(axis=1))
            jac.append(slope[rank[ids]].mean(axis=1))
        return np.array(vals),np.array(jac)
    def residual(q):
        vals,_=evaluate(q)
        return np.r_[((vals-wanted)*weights).ravel(),penalty*q]
    def jacobian(q):
        _,jac=evaluate(q)
        return np.vstack(((jac*weights[:,:,None]).reshape(-1,n),np.diag(penalty)))
    origin=np.zeros(n)
    result=least_squares(residual,origin,jac=jacobian,loss='soft_l1',f_scale=11.4,
                         max_nfev=48,bounds=(-limits,limits))
    def score(q):
        vals,_=evaluate(q)
        return np.mean(abs(vals[:3]-wanted[:3]))
    before=score(origin)
    # Small changes are not distinguishable from exposure noise.
    q=result.x if score(result.x)<before-.45 else origin
    factors={k:round(float(v),4) for k,v in zip(names,np.exp2(q),strict=True)}
    return dict(powers=factors,expectedMAE=[round(float(score(u)),3) for u in (origin,q)])


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('file',type=Path)
    p.add_argument('photo',type=Path)
    p.add_argument('--code',choices=[c.code.replace(' ','-') for c in GRID],required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    model=next(c for c in GRID if c.code.replace(' ','-')==args.code)
    row=fit(args.file,model,args.photo)
    args.out.write_text(json.dumps(row,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print(args.code,'estimated (fit only)',row['expectedMAE'])
