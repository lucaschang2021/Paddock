"""Fit the physical sources of the survey rig, without compositing plates.

Use light_basis.py --views survey with --return-study. The unknowns are
the sun, the stationary dome, the paddock fill and the finite sky returns.
One set of positive gains acts over the entire vehicle AND the asphalt.
Use an optional calibration image to anchor the low-sample response, then
measure a fresh full Cycles exposure. No per-pixel maps leave this file.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np
import OpenEXR
from PIL import Image
from scipy.ndimage import gaussian_filter
from scipy.optimize import least_squares

from grid import GRID
from profile_colour import transfer
from survey_meter import masks,LEVELS,WEIGHTS,error,LUMA,BANDS


def measure(file,w,h,sets):
    with Image.open(file)as im:
        rgb=np.asarray(im.convert('RGB').resize((w,h),Image.Resampling.LANCZOS),float).reshape(-1,3)
    lum=rgb@LUMA
    metrics=[]
    for ids in sets.values():
        colour=rgb[ids].mean(axis=0)
        metrics.append(np.r_[np.quantile(lum[ids],LEVELS),colour,
                             colour[0]-colour[1],colour[2]-colour[1]])
    return np.asarray(metrics)


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def calibration(frame,track,reference,code,anchor=None):
    path=track/f'GLB/{code}.glb'
    car=next(c for c in GRID if c.code.replace(' ','-')==code)
    key=car.id
    meta=json.loads(frame.with_suffix('.json').read_bytes())
    if (meta['view']!='survey' or meta['code']!=code or meta['model']!=digest(path)
        or meta['look']!='AgX - Medium High Contrast' or meta.get('geometry')!=key
        or len(meta['coefficients'])!=6):
        raise ValueError('Use a current survey basis for '+code)
    index=Path(__file__).resolve().parents[2]/'assets_ref/index.json'
    facts=json.loads(index.read_bytes())['teams'][key]
    item,=[a for a in facts['photographs'] if a['usage']=='support']
    photo=(reference/item['file']).resolve()
    if not photo.is_relative_to(reference.resolve()) or digest(photo)!=item['sha256']:
        raise ValueError('Unmatched camera plate')
    w,h=meta['width'],meta['height']
    surfaces=masks(car,path.read_bytes(),w,h)
    assert tuple(surfaces)==BANDS
    truth=measure(photo,w,h,surfaces)
    if anchor:
        proof=json.loads(anchor.with_suffix('.json').read_bytes())
        if (proof['png']!=digest(anchor) or proof['glb']!=meta['model'] or proof['scene']!='survey'
                or proof['illumination']!=meta['controls'] or proof.get('equipment')!=meta['equipment']):
            raise ValueError('Unmatched trial camera, trim or lights')
        observed=measure(anchor,w,h,surfaces)
    rng=np.random.default_rng(982)
    selected=[rng.choice(ix,6100,replace=False) if len(ix)>6100 else ix for ix in surfaces.values()]
    index=np.concatenate(selected)
    breaks=np.cumsum([0]+list(map(len,selected)))
    names=meta['groups']
    if not set(names) in ({'Test day','Open sky','Pit roof','Cloud gap','Pit return','High ribbon'},
                         {'Test day','Open sky','Cloud gap','Pit return','High ribbon'}):
        raise ValueError(list(names))
    with OpenEXR.File(str(frame)) as source:
        channels={n:ch for i in range(len(source.parts)) for n,ch in source.channels(i).items()}
        def stream(tag):
            key=next(k for k in channels if k==tag or k.endswith('.'+tag))
            a=channels[key].pixels[:,:,:3]
            assert a.shape==(h,w,3)
            b=gaussian_filter(np.maximum(a,0.),(.68,.68,0))
            return b.reshape(-1,3)[index].astype(float)*(2.**meta['ev'])
        def group(name):return stream('Combined_'+names[name]['id'])
        fill=group('Open sky')
        if 'Pit roof' in names:fill+=group('Pit roof')
        light=np.stack([group('Test day'),stream('Combined_World'),fill,
                      group('Cloud gap'),group('Pit return'),group('High ribbon')],axis=2)
        other=np.maximum(0.,stream('Combined')-light.sum(2))

    def evaluate(gain):
        rgb=light@gain+other
        value,grad=transfer(rgb)
        slope=np.einsum('nij,njk->nik',grad,light,optimize=True)
        lum=value@LUMA
        dl=np.einsum('nki,k->ni',slope,LUMA)
        metrics=[]
        jac=[]
        # A small interval around each rank estimates the derivative of
        # that quantile. Include channel means and colour casts explicitly.
        for a,b in zip(breaks,breaks[1:]):
            size=b-a
            cut=np.rint(LEVELS*(size-1)).astype(int)
            half=max(1,round(.013*size))
            lo=cut-half
            hi=cut+half
            order=np.argpartition(lum[a:b],np.r_[lo,hi])+a
            ix=np.array([order[p:q+1] for p,q in zip(lo,hi)])
            base=value[a:b].mean(0)
            j=slope[a:b].mean(0)
            metrics.append(np.r_[lum[ix].mean(1),base,base[0]-base[1],base[2]-base[1]])
            jac.append(np.vstack([dl[ix].mean(1),j,j[0]-j[1],j[2]-j[1]]))
        return np.array(metrics),np.array(jac)

    schedule=np.array(meta['coefficients'])
    current,_=evaluate(schedule)
    bias=(observed-current) if anchor else np.zeros_like(current)
    base=current+bias
    kg=np.array([1.38,.86,.94,.94,.86])
    weight=np.c_[WEIGHTS*[[1.16],[1.],[1.],[1.18],[1.71]],
                 np.outer(kg,[.70,.74,.71,.69,.78])]
    strength=np.array([3.2,3.5,3.4,4.3,3.9,4.1])
    cache=[None,None]
    def objective(gain):
        if cache[0] is None or not np.array_equal(cache[0],gain):
            predicted,j=evaluate(gain)
            d=predicted+bias-truth
            # Include a soft bound on painted panels. Improvements to the
            # road or exposed arms should not wash out the main livery.
            excess=np.mean(abs(d[0,:5]))-np.mean(abs(base[0,:5]-truth[0,:5]))-1.4
            penalty=8.2
            derivative=np.sign(d[0,:5])@j[0,:5]/5.
            res=np.r_[(d*weight).ravel(),(gain-schedule)*strength,penalty*max(0.,excess)]
            jac=np.vstack([(j*weight[:,:,None]).reshape(-1,6),np.diag(strength),
                           (penalty if excess>0 else 0.)*derivative])
            cache[:]=[gain.copy(),(res,jac)]
        return cache[1]
    lo=np.array([.13,.195,.061,0.,0.,0.])
    hi=np.array([3.39,4.25,2.83,2.11,2.15,1.91])
    fit=least_squares(lambda g:objective(g)[0],schedule,jac=lambda g:objective(g)[1],
                      bounds=(lo,hi),loss='soft_l1',f_scale=11.4,max_nfev=38,ftol=.00011)
    proposed=fit.x.round(5)
    after=evaluate(proposed)[0]+bias
    def read(a):
        return dict(error(a[:,:5],truth[:,:5]),
                    rgb=round(float(np.abs(a[:,5:8]-truth[:,5:8]).mean()),3),
                    cast=round(float(np.abs(a[:,8:]-truth[:,8:]).mean()),3))
    return dict(model=meta['model'],code=code,team=key,source=item['sha256'],start=schedule.tolist(),
                weights=proposed.tolist(),base=read(base),trial=read(after),counts=list(map(len,selected)),
                tone=meta['look'],calibration=digest(anchor)if anchor else None,
                reference=truth.round(2).tolist(),initial=base.round(2).tolist(),estimate=after.round(2).tolist())


if __name__=='__main__':
    cli=ArgumentParser()
    cli.add_argument('basis',type=Path)
    cli.add_argument('track',type=Path)
    cli.add_argument('reference',type=Path)
    cli.add_argument('output',type=Path)
    cli.add_argument('--anchor',type=Path)
    args=cli.parse_args()
    result=calibration(args.basis,args.track,args.reference,args.basis.stem,args.anchor)
    args.output.write_text(json.dumps(result,indent=1,allow_nan=False)+'\n',encoding='utf8')
    print(result['code'],result['weights'],result['base'],result['trial'])
