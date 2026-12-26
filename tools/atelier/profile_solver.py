"""Calibrate a physical light rig, one long-lens elevation at a time.

Consume a light_basis --profiles multilayer exposure and the two original
side-by-side surveys in CPython with Pillow, OpenEXR, SciPy and NumPy. No
reference pixels or spatial correction maps enter a Blender or game asset.
The only controls from this fit are scalars on actual area lights, Sun and sky.
"""
from argparse import ArgumentParser
from collections import OrderedDict
from pathlib import Path
import json
import math

import numpy as np
import OpenEXR
from PIL import Image
from scipy.ndimage import gaussian_filter
from scipy.optimize import least_squares
from profile_meter import GRID,STUDIES,ZONES,regions,digest
from track_projection import side_lens

LUMA=np.array([.2126,.7152,.0722],dtype='f')
ASSETS=Path(__file__).resolve().parents[2]/'Paddock/Resources'
LUT=np.fromfile(ASSETS/'Atelier.look','u1').reshape(32,32,32,4)[:,:,:,:3]
LEVELS=np.array([.12,.50,.85,.96])


def display(x):
    # Match the offline and Metal log shaper then trilinearly evaluate
    # luminance. Its three partial derivatives also give the Jacobian of
    # a regional observation with respect to the physical lamp settings.
    bgr=x[:,::-1]
    compressed=np.maximum(1.+256.*bgr,1.)
    pos=np.log2(compressed)*(31./14.)
    lo=np.clip(pos.astype('i'),0,30)
    a=np.clip(pos-lo,0,1)
    b=1.-a
    x,y,z=lo.T
    output=np.zeros(len(x))
    deriv=np.zeros((len(x),3))
    for i in range(8):
        u,v,w=(i>>2,(i>>1)&1,i&1)
        r,g,k=(a if u else b)[:,0],(a if v else b)[:,1],(a if w else b)[:,2]
        f=LUT[x+u,y+v,z+w]@LUMA
        output+=r*g*k*f
        deriv[:,0]+=(2*u-1)*g*k*f
        deriv[:,1]+=(2*v-1)*r*k*f
        deriv[:,2]+=(2*w-1)*r*g*f
    deriv*=(256.*31./(14.*math.log(2.)))/compressed
    deriv[(pos>=31)|(bgr<0)]=0.
    return output,deriv[:,::-1]


def areas(car,case):
    result=OrderedDict(zip(ZONES,regions(car,case)))
    w,h=case['frame']
    y,x=np.mgrid[:h,:w]
    uv,origin,_,k=side_lens(car,case)
    ring=np.zeros((h,w),bool)
    for point in (case['front'],case['rear']):
        r=np.hypot(x-point[0],y-point[1])/(354*k)
        ring|=(r>.927)&(r<.989)
    result['edge']=ring
    for name,cx,cy,cz,rx,ry in [
            ('chin',-2349,141,-709,137,54),('lip',-677,243,-730,248,73),
            ('sill',584,163,-564,524,48),('fin',637,809,-41,249,41),
            ('centre',-71,504,-543,327,47),('rear',939,475,-362,221,74)]:
        dx,dy=uv@[cx,cy,cz]+origin
        result[name]=(abs(y-dy)<ry*k)&(abs(x-dx)<rx*k)
    return result


def load_groups(folder,name,car,photos,*,panels=None):
    info=json.loads((folder/(name+'.json')).read_text(encoding='utf8'))
    case=STUDIES[car.id]
    w,h=case['frame']
    if info['width']!=w or info['height']!=h:
        raise ValueError('Expose the profiles at the original 1200 pixel survey width')
    src=photos[case['plate']-1]
    y=(case['row']-1)*h
    with Image.open(src) as im:
        source=np.asarray(im.convert('RGB').crop((0,y,w,y+h)))@LUMA
    groups=info['groups']
    keys=list(groups)+['World']
    ids=[groups[k]['id'] for k in groups]+['World']
    slices={}
    index=[]
    reference=[]
    count=0
    rng=np.random.default_rng(821)
    samples=areas(car,case)
    if panels: samples.update(panels)
    for label,mask in samples.items():
        truth=np.percentile(source[mask],100.*LEVELS)
        reference.append(truth)
        idx=np.flatnonzero(mask)
        if len(idx)>1631:idx=rng.choice(idx,1631,replace=False)
        index.append(idx)
        slices[label]=slice(count,count+len(idx))
        count+=len(idx)
    test=np.concatenate(index)
    with OpenEXR.File(str(folder/(name+'.exr'))) as exr:
        frames={n:value for i in range(len(exr.parts)) for n,value in exr.channels(i).items()}
        def pixels(key):
            v=frames[next(n for n in frames if n.endswith('.'+key) or n==key)].pixels
            data=gaussian_filter(np.maximum(0.,v[:,:,:3]),(.76,.76,0))
            return data.reshape(-1,3)[test].astype(float)*2.**info['ev']
        basis=np.stack([pixels('Combined_'+k) for k in ids],axis=2)
        residual=np.maximum(pixels('Combined')-basis.sum(axis=2),0.)
    return info,keys,basis,residual,slices,np.array(reference),digest(src)


def fit(folder,name,car,photos,regularisation):
    meta,names,linear,resid,regions,target,sha=load_groups(folder,name,car,photos)
    weights=dict(rim=1.16,tyre=1.15,spine=.97,sidepod=1.27,nose=.917,wing=.819,
                 sky=.824,road=.534,edge=.788,chin=.528,lip=.468,sill=.61,
                 fin=.649,centre=.674,rear=.539)
    stat=np.array([.649,1.101,.946,.609])
    n=len(names)
    penalty=np.full(n,regularisation)
    low,high=np.full(n,-4.4),np.full(n,2.15)
    for i,k in enumerate(names):
        if k in ('Sakhir','World'):
            low[i],high[i]=(-.644,.599) if k=='Sakhir' else (-1.29,1.42)
        if k=='Kerb return':low[i],high[i]=-3.,1.8
        if k in ('Apron return','Blue wall','Pit apron'):low[i]=-6.5
    def observe(q):
        coeff=np.exp2(q)
        values,grad=display(linear.reshape(-1,n).dot(coeff).reshape(-1,3)+resid)
        jac=np.einsum('ij,ijk->ik',grad,linear)*coeff*math.log(2.)
        predicted=[]
        j=[]
        for sel in regions.values():
            z=values[sel]
            per=(LEVELS*len(z)).astype(int)
            half=max(1,round(len(z)*.0173))
            lo=per-half
            hi=per+half
            order=np.argpartition(z,np.r_[lo,hi])
            indices=np.array([order[u:v] for u,v in zip(lo,hi)])
            predicted.append(z[indices].mean(axis=1))
            j.append(jac[sel][indices].mean(axis=1))
        return np.array(predicted),np.array(j)
    scale=stat*np.array([weights[key] for key in regions])[:,None]
    def error(x):
        guess,_=observe(x)
        return np.r_[((guess-target)*scale).ravel(),x*penalty]
    def jac(x):
        _,j=observe(x)
        return np.vstack(((j*scale[:,:,None]).reshape(-1,n),np.diag(penalty)))
    origin=np.zeros(n)
    sol=least_squares(error,origin,jac=jac,loss='soft_l1',f_scale=9.1,
                      bounds=(low,high),max_nfev=54,ftol=.00005,xtol=.0001)
    start=observe(origin)[0]
    estimate=observe(sol.x)[0]
    score=lambda img:round(float(abs(img-target)[:6].mean()),3)
    offsets=dict(zip(names,np.exp2(sol.x).round(5).tolist()))
    print(name,score(start),'to',score(estimate),flush=True)
    return dict(code=name,model=meta['model'],reference=sha,samples=meta['samples'],
                groups=meta['groups'],ev=meta['ev'],regularisation=regularisation,
                zones=list(regions),truth=target.round(2).tolist(),
                initial=start.round(2).tolist(),estimate=estimate.round(2).tolist(),
                accuracy='Training projection only. Measure a fresh exposure with profile_meter.',
                factors=offsets)


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('folder',type=Path)
    cli.add_argument('--photos',type=Path,nargs=2,required=True)
    cli.add_argument('--strength',type=float,default=3.04)
    cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args()
    data={}
    for car in GRID:
        name=car.code.replace(' ','-')
        if not (args.folder/(name+'.exr')).exists():continue
        data[name]=fit(args.folder,name,car,args.photos,args.strength)
    if not data:raise SystemExit('No light groups')
    args.out.write_text(json.dumps(data,indent=2)+'\n',encoding='utf8',newline='\n')
