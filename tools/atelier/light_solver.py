"""Estimate whole-fixture power corrections using measured EXR light groups.

Optional calibration, run in CPython with scipy, Pillow and OpenEXR >= 3.3.
Observations are regional luminance percentiles. No photograph, residual,
screen-space mask or reference sample is written into a surface. Optimisation
produces only one number per physical light group. Judge the result with a
new independent exposure and photometry.py, not the training residual.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import math
import numpy as np
import OpenEXR
from scipy.ndimage import gaussian_filter
from scipy.optimize import least_squares
from PIL import Image

from photometry import RECTS,readings

ASSETS=Path(__file__).resolve().parents[2]/'Paddock/Resources'
RGB=np.array([.2126,.7152,.0722],dtype='f')
# Extra samples provide a weak constraint on sources outside the large
# material patches. They never enter the standard photometric report.
EXTRAS={
    'front':{
        'wing centre':[(518,563,692,605)],
        'undertray':[(463,620,732,656)],
        'tyre flank':[(208,315,271,493),(934,325,982,494)],
        'turning vane':[(48,436,184,579),(1016,436,1152,579)],
        'inner edge':[(258,398,333,509),(886,398,958,509)],
        'mirror':[(298,214,377,241),(825,214,910,243)],
        'halo arch':[(483,148,710,222)],
        'warning':[(516,14,684,93)],
        'cockpit lip':[(517,246,682,270)]
    },
    'cockpit':{
        'finish':[(356,548,632,617)],
        'rollover':[(488,293,591,418)],
        'black cutback':[(706,466,859,534)],
        'lower deck':[(839,608,956,692)],
        'upper deck':[(769,62,932,105)],
        'stitch':[(85,291,137,431)],
        'cockpit sill':[(194,235,410,276)],
        'shoulder':[(815,212,975,290)]
    }
}


def response(folder,key,source):
    meta=json.loads((folder/(key+'.json')).read_text(encoding='utf8'))
    names=list(meta['groups'])
    ids=[meta['groups'][n]['id'] for n in names]
    areas=RECTS[key]|EXTRAS[key]
    reference=readings(source,areas)
    bands=[]
    w,h=meta['width'],meta['height']
    for name,boxes in areas.items():
        blocks=[]
        for box in boxes:
            x,y,u,v=np.rint(np.array(box)*[w/1200,h/750,w/1200,h/750]).astype(int)
            blocks.append((slice(y,v),slice(x,u)))
        bands.append(blocks)
    def band(x):
        return [np.concatenate([x[r].ravel() for r in blocks]) for blocks in bands]
    filename=folder/(key+'.exr')
    with OpenEXR.File(str(filename)) as exr:
        frames={name:value for i in range(len(exr.parts)) for name,value in exr.channels(i).items()}
        def level(k):
            img=frames[next(n for n in frames if n.endswith('.'+k) or n==k)].pixels
            assert img.shape[:2]==(h,w)
            # Mild, optical-scale low-pass to avoid driving one lamp from
            # a few rare Monte Carlo caustics. Final images are unaltered.
            return gaussian_filter(np.maximum(img[:,:,:3]@RGB,0.),w/1240.)*2.**meta['ev']
        total=level('Combined')
        base=total.copy()
        values=[]
        for id in ids:
            v=level('Combined_'+id)
            base-=v
            values.append(band(v))
        values.append(band(np.maximum(base,0.)))
    stats=[]
    matrices=[]
    start=0
    for zone,arr in zip(areas,zip(*values)):
        x=np.column_stack(arr)
        if len(x)>4201:x=x[::math.ceil(len(x)/4201)]
        matrices.append(x)
        stats.append((zone,slice(start,start+len(x)),np.asarray(reference[zone]['levels'])))
        start+=len(x)
    table=np.vstack(matrices)
    return meta,names,table,stats


def calibrate(folder,key,source,reg):
    meta,names,x,zones=response(folder,key,source)
    grid=np.fromfile(ASSETS/'Atelier.look','u1').reshape(32,32,32,4)
    j=np.arange(32)
    grey=grid[j,j,j,:3]@RGB
    # Luma proxy to the measured AgX response, followed by fresh Cycles
    # verification. Bright coloured pigments are deliberately not fitted.
    lower=np.full(len(names),-1.84)
    upper=np.full(len(names),1.31)
    penalty=np.ones(len(names))*reg
    for i,k in enumerate(names):
        if k in ('Haze backlight','Red warning light','Warning light spill'):
            lower[i],upper[i]=-.31,.31
            penalty[i]*=1.72
        if k in ('Floor ribbon','Spine ribbon','Harness reveal','Wing wire','Tyre card'):
            lower[i],upper[i]=-3.44,2.1
            penalty[i]*=.72
    targets=np.array([.1,.5,.9,.98])
    def intensity(b):
        e=np.r_[np.exp2(b),1.]
        raw=x@e
        return np.interp(np.log2(1+256.*raw)*31./14.,j,grey)
    # Central finite-differences of truncated order statistics by region
    # are stable even when two bright strips exchange rank.
    weight=np.array([.72,1.15,.94,.69])
    def estimate(b):
        y=intensity(b)
        results=[]
        for name,sl,truth in zones:
            v=y[sl]
            m=len(v)
            r=(targets*m).astype(int)
            d=max(1,int(m*.009))
            edges=np.unique(np.clip(np.r_[r-d,r+d],0,m-1))
            a=np.partition(v,edges)
            predicted=np.array([a[max(0,i-d):i+d].mean() for i in r])
            results.append(predicted)
        return np.stack(results)
    goal=np.vstack([t for _,_,t in zones])
    scale=np.array([1. if n in RECTS[key] else .407 for n,_,_ in zones])[:,None]
    def error(b):
        return np.r_[((estimate(b)-goal)*weight*scale).ravel(),b*penalty]
    def jac(b):
        step=.073
        return np.column_stack([(error(b+d)-error(b-d))/(2*step) for d in np.eye(len(b))*step])
    start=np.zeros(len(names))
    solution=least_squares(error,start,jac=jac,loss='soft_l1',f_scale=11.,
                           bounds=(lower,upper),max_nfev=49,ftol=1.e-5,xtol=1.e-5)
    before,after=estimate(start),estimate(solution.x)
    changes=dict(zip(names,np.exp2(solution.x).round(4).tolist()))
    def summary(a):
        return round(float(np.abs(a-goal)[:len(RECTS[key])].mean()),4)
    print(key,'training proxy',summary(before),summary(after),flush=True)
    for name,prior,fit,ref in zip((n for n,_,_ in zones),before,after,goal):
        fmt=lambda a:' '.join(str(round(x)) for x in a)
        print(name,fmt(prior),'->',fmt(fit),'vs',fmt(ref))
    print(changes,flush=True)
    return dict(photo=sha256(source.read_bytes()).hexdigest(),model=meta['model'],
                groups=meta['groups'],resolution=[meta['width'],meta['height']],
                aim='Regional luminance proxy only. Final exposure measured separately.',
                regularisation=reg,ratios=changes,initial=summary(before),predicted=summary(after))


if __name__=='__main__':
    cli=ArgumentParser()
    cli.add_argument('folder',type=Path)
    cli.add_argument('front',type=Path)
    cli.add_argument('cockpit',type=Path)
    cli.add_argument('--strength',type=float,default=3.24)
    cli.add_argument('--view',nargs='+',choices=('front','cockpit'),default=['front','cockpit'])
    cli.add_argument('--out',type=Path)
    args=cli.parse_args()
    doc={k:calibrate(args.folder,k,getattr(args,k),args.strength) for k in args.view}
    if args.out:args.out.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf8',newline='\n')
