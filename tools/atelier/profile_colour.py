"""Estimate bounded changes to daylight returns from registered side images.

Input is one 1200 px Cycles light-group capture and a full integration
of the original setup. Only emitter settings leave this calibration.
No texture, per-pixel multiplier, local colour transform or reference
image is embedded in a scene. Validate with a fresh Cycles integration.
"""
import argparse
import ast
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.optimize import least_squares
from profile_solver import GRID, LEVELS, LUT, LUMA, STUDIES, areas, digest, load_groups

from profile_return import FAMILIES
BODY=('rim','tyre','spine','sidepod','nose','wing')


def base_powers(code):
    # The Blender entry imports bpy. Only read its literal fixture schedule.
    src=Path(__file__).with_name('track_profiles.py')
    fields={st.targets[0].id:ast.literal_eval(st.value) for st in ast.parse(src.read_bytes()).body
            if isinstance(st,ast.Assign) and isinstance(st.targets[0],ast.Name)
            and st.targets[0].id in ('RETURN_NAMES','GAINS')}
    return dict(zip(fields['RETURN_NAMES'],fields['GAINS'][code],strict=True))


def transfer(rgb):
    """Camera look and analytic Jacobian w.r.t. linear RGB."""
    temp=np.maximum(1.+256.*rgb,1.)
    pos=np.log2(temp)*(31./14.)
    low=np.clip(pos.astype('i'),0,30)
    a=np.clip(pos-low,0,1)
    xyz=low[:,::-1]
    result=np.zeros_like(rgb)
    grad=np.zeros((len(rgb),3,3))
    for mask in range(8):
        ix=np.array([mask&1,(mask>>1)&1,(mask>>2)&1])
        mix=(a*ix+(1-a)*(1-ix))
        tab=LUT[tuple((xyz+ix[::-1]).T)]
        u,v,w=mix.T
        result+=tab*(u*v*w)[:,None]
        deriv=np.stack((v*w,w*u,u*v),axis=1)*(2*ix-1)
        grad+=tab[:,:,None]*deriv[:,None,:]
    gain=(256.*31./(14.*math.log(2.)))/temp
    gain[(pos>=31)|(rgb<0)]=0.
    grad*=gain[:,None,:]
    return result,grad


def observation(a):
    # Display-code differences. Chroma balances are differences from green.
    luma=a@LUMA
    rgb=a.mean(axis=0)
    return np.r_[np.percentile(luma,LEVELS*100),rgb,rgb[0]-rgb[1],rgb[2]-rgb[1]]


def regions_of(path,case,crop=False):
    frame=case['frame']
    with Image.open(path) as im:
        a=im.convert('RGB')
        if crop:
            start=(case['row']-1)*frame[1]
            a=a.crop((0,start,frame[0],start+frame[1]))
        else:
            if a.width*frame[1]!=a.height*frame[0]:raise ValueError(path)
            a=a.resize(frame,Image.Resampling.LANCZOS)
        return np.asarray(a,dtype=float)


def stats(car,photo,image,*,panels=None):
    case=STUDIES[car.id]
    ref=regions_of(photo,case,True)
    integrated=regions_of(image,case)
    masks=areas(car,case)
    if panels: masks.update(panels)
    return (list(masks),np.array([observation(ref[m]) for m in masks.values()]),
            np.array([observation(integrated[m]) for m in masks.values()]))


def score(diff):
    # The six published brightness zones, with the sidepod counted twice.
    w=(1,1,1,2,1,1)
    e=np.average(abs(diff[:6]),axis=0,weights=w)
    return dict(luma=round(float(e[:4].mean()),3),rgb=round(float(e[4:7].mean()),3),
                contrast=round(float(e[7:].mean()),3))


def response_guard(diff, jac):
    """Guard aggregate readings when a small specular patch dominates a fit.

    Return level, RGB, chroma and contrast errors with their derivatives.
    For a zero residual use the centre of the subgradient interval.
    """
    w=np.array((1.,1.,1.,2.,1.,1.))/7.
    data=diff[:6]
    variation=jac[:6]
    error=w@np.abs(data)
    grad=(np.sign(data)[:,:,None]*variation*w[:,None,None]).sum(axis=0)
    span=data[:,3]-data[:,0]
    levels=[error[:4].mean(),error[4:7].mean(),error[7:].mean(),w@abs(span)]
    derivatives=[grad[:4].mean(axis=0),grad[4:7].mean(axis=0),grad[7:].mean(axis=0),
                 (w*np.sign(span))@(variation[:,3]-variation[:,0])]
    return np.array(levels),np.array(derivatives)


def fit(code,root,baseline,photos,damping,mesh=None,emphasis=1.,guard=0.):
    if not math.isfinite(guard) or guard<0:
        raise ValueError('Guard weight must be finite and nonnegative')
    car=next(c for c in GRID if c.code.replace(' ','-')==code)
    panels=None
    if mesh:
        from profile_surfaces import panel_masks,quality
        panels=panel_masks(car,mesh.read_bytes())
    meta,names,L,dark,slices,_,sha=load_groups(root,code,car,photos,panels=panels)
    case=STUDIES[car.id]
    src=baseline/(code+'.png')
    record=json.loads(src.with_suffix('.json').read_bytes())
    if record['glb']!=meta['model'] or digest(src)!=record['png']:
        raise ValueError('Re-expose the current GLB first')
    masks,truth,initial=stats(car,photos[case['plate']-1],src,panels=panels)
    assert masks==list(slices) and tuple(masks[:6])==BODY
    powers=base_powers(code)
    n=len(names)
    # Each family has a temperature and a blue-return degree of freedom.
    # Neither the sun nor neutral ambient may be given an arbitrary hue.
    count=n+2*len(FAMILIES)
    transform=np.zeros((3,n,count))
    transform[:,:,:n]=np.eye(n)
    for j,family in enumerate(FAMILIES.values()):
        for key in family:
            if key not in names:continue
            idx=names.index(key)
            transform[:,idx,n+2*j]=(1.,.08,-.51)
            transform[:,idx,n+2*j+1]=(-.13,0.,1.)
    if set(names)-set(powers):raise ValueError(names)
    old=np.array([powers[k] for k in names])
    low=np.full(count,-1.92)
    high=np.full(count,1.94)
    for i,k in enumerate(names):
        low[i]=max(low[i],math.log2(.012/old[i]))
        high[i]=min(high[i],math.log2(6./old[i]))
        if k=='World':low[i],high[i]=-.705,.726
        if k=='Sakhir':low[i],high[i]=-.623,.591
        if k=='Kerb return':high[i]=.46
    low[n:]=(-.68,-.35,-.31,-.31,-.49,-.32)
    high[n:]=(.42,.94,.37,.37,.43,.68)
    if panels:
        # Reconstruct the real starting integral, including the reflectances
        # in the verified scene. Lock the chromaticity of every emitter.
        daylight=record['daylight']
        order=list(powers)
        if len(daylight['power'])!=len(order):
            raise ValueError('Outdated side lighting')
        prior=np.array([daylight['power'][order.index(k)] for k in names])
        old*=prior
        for family,items in FAMILIES.items():
            for key in items:
                if key in names:
                    L[:,:,names.index(key)]*=np.array(daylight['tint'][family])
        count=n
        transform=transform[:,:,:n]
        low=np.full(n,-3.4)
        high=np.minimum(1.1,np.log2(3.98/prior))
        for i,k in enumerate(names):
            if k=='World':low[i],high[i]=-.55,min(.45,high[i])
            if k=='Sakhir':low[i],high[i]=-.93,min(.6,high[i])
            if k=='Kerb return':low[i],high[i]=-.86,min(.32,high[i])
    # Use the observed change relative to the fully sampled baseline.
    # The centred difference cancels fixed lens scatter and minor loss
    # in the lower-sample light-group measurement.
    table=np.einsum('ijk,k->ijk',L,old)
    def evaluate(q):
        P=np.exp2(transform@q)
        v,g=transfer(np.einsum('ijk,jk->ij',table,P)+dark)
        J=np.einsum('nci,nik->nck',g,np.einsum('nci,cij->ncj',table,
                    P[:,:,None]*transform,optimize=True),optimize=True)*math.log(2.)
        lum=v@LUMA
        deriv=np.einsum('nki,k->ni',J,LUMA)
        scores=[]
        D=[]
        for t in slices.values():
            z=lum[t]
            centre=(LEVELS*len(z)).astype(int)
            radius=max(1,int(len(z)*.016))
            ends=centre+radius
            starts=centre-radius
            order=np.argpartition(z,np.r_[starts,ends])
            local=np.array([order[i:j] for i,j in zip(starts,ends)])
            l=z[local].mean(axis=1)
            dl=deriv[t][local].mean(axis=1)
            c=v[t].mean(axis=0)
            dc=J[t].mean(axis=0)
            scores.append(np.r_[l,c,c[0]-c[1],c[2]-c[1]])
            D.append(np.vstack((dl,dc,dc[0]-dc[1],dc[2]-dc[1])))
        return np.array(scores),np.array(D)
    origin=np.zeros(count)
    centre,slope=evaluate(origin)
    threshold,_=response_guard(initial-truth,slope)
    reg=np.full(count,damping)
    reg[n:]*=1.63
    wg=dict(rim=.63,tyre=.70,spine=1.11,sidepod=1.54,nose=.91,wing=.72,
            sky=.24,road=.23,edge=.34,chin=.33,lip=.43,sill=.31,fin=.38,centre=.85,rear=.95)
    if panels:
        wg.update(noseTip=.89*emphasis,shoulder=.81*emphasis,endplate=.63*emphasis,
                  flank=1.02,cover=.83,finPlate=.63)
    weight=np.outer([wg[k] for k in masks],[.55,.87,.91,.70,.72,.86,.92,.8,1.03])
    cache=[None,None]
    def objective(q):
        if cache[0] is None or not np.array_equal(cache[0],q):
            a,j=evaluate(q)
            difference=a-centre+initial-truth
            errors=np.r_[(difference*weight).ravel(),reg*q]
            jacobian=np.vstack(((weight[:,:,None]*j).reshape(-1,count),np.diag(reg)))
            if guard:
                current,d=response_guard(difference,j)
                rising=current>threshold
                factors=guard*np.array([1.,.74,.43,.35])
                errors=np.r_[errors,np.maximum(current-threshold,0.)*factors]
                jacobian=np.vstack((jacobian,d*(rising*factors)[:,None]))
            cache[:]=[q.copy(),(errors,jacobian)]
        return cache[1]
    result=least_squares(lambda q:objective(q)[0],origin,jac=lambda q:objective(q)[1],
            bounds=(low,high),loss='soft_l1',f_scale=10.5,max_nfev=40,ftol=.0001,xtol=.0003)
    change=evaluate(result.x)[0]-centre
    comparison={}
    if panels:
        # Preserve old powers for absent emitters (Williams has no kerb lamp).
        gains=dict(zip(order,daylight['power'],strict=True))
        gains.update(zip(names,(prior*np.exp2(result.x)).round(5).tolist(),strict=True))
        tints=daylight['tint']
        difference=initial-truth
        comparison=dict(before=quality(difference[-len(panels):]),
                        predicted=quality((difference+change)[-len(panels):]),
                        mesh=digest(mesh),emphasis=emphasis)
    else:
        gains=dict(zip(names,np.exp2(result.x[:n]).round(5).tolist()))
        tints={}
        for j,(family,keys) in enumerate(FAMILIES.items()):
            key=next(k for k in keys if k in names)
            tints[family]=np.exp2(transform[:,names.index(key),n:]@result.x[n:]).round(5).tolist()
    return dict(code=code,fixtureAdjustments=gains,tints=tints,lights=meta['samples'],**comparison,
                regions=masks,prior=score(initial-truth),estimate=score(initial+change-truth),
                reference=sha,model=meta['model'],source=digest(src),regularisation=damping,guard=guard)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('light_groups',type=Path)
    cli.add_argument('baseline',type=Path)
    cli.add_argument('code')
    cli.add_argument('--photos',nargs=2,type=Path,required=True)
    cli.add_argument('--damping',type=float,default=3.75)
    cli.add_argument('--mesh',type=Path,help='Measure installed surfaces and refit powers at fixed lamp colours')
    cli.add_argument('--emphasis',type=float,default=1.,help='Relative nose and outer fence weight')
    cli.add_argument('--guard',type=float,default=0.,
                     help='Penalise regressions on the whole photograph when fitting panel highlights')
    cli.add_argument('--out',type=Path,required=True)
    cfg=cli.parse_args()
    r=fit(cfg.code,cfg.light_groups,cfg.baseline,cfg.photos,cfg.damping,cfg.mesh,cfg.emphasis,cfg.guard)
    for key in ('prior','estimate','fixtureAdjustments','tints'):print(key,r[key])
    cfg.out.write_text(json.dumps(r,indent=2,allow_nan=False)+'\n',encoding='utf8')
