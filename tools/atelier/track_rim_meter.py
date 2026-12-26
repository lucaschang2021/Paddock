"""Measure wheel face, annulus and shoulder readings in Sakhir profiles.

Reports compare two independent wheels per vehicle at 128 azimuths per
bin. Coordinates come from the calibrated orthographic lens and CAD camber.
These are photographs in display RGB and not a radiometric measurement.
"""
from argparse import ArgumentParser
from pathlib import Path
import math
import json

import numpy as np
from PIL import Image

from grid import GRID
from track_projection import side_lens
from profile_meter import STUDIES,digest

# The outermost point on the loaded carcass varies with camber. Exclude
# the ground and outer silhouette rather than measuring the background.
BINS=[('centre',0,15),('drive',16,47),('witness',48,74),('web',75,143),
      ('annulus',144,206),('lip',207,247),('bead',248,266),
      ('transfer',267,310),('rubber',311,332)]
RADIUS=np.arange(0,333,dtype=float)
RANGES=[slice(lo,hi+1) for _,lo,hi in BINS]


def spindle(car,item,rear):
    uv,origin,_,_=side_lens(car,item)
    w,h=item['frame']
    theta=np.arange(128)*math.tau/128
    x,y,z=(1745,355,-932) if rear else (car.front,353,-930)
    a=math.radians(1.35 if rear else 2.85)
    x0,y0=uv@[x,y,z]+origin
    dx,dy=(uv[:,0,None]*np.cos(theta)+
           (uv[:,1,None]*math.cos(a)+uv[:,2,None]*math.sin(a))*np.sin(theta))
    u=x0+dx[:,None]*RADIUS
    v=y0+dy[:,None]*RADIUS
    if (u.min()<0 or u.max()>w-1 or v.min()<0 or v.max()>h-1):
        raise ValueError('Incomplete wheel crop on '+car.id)
    return u,v


def sample(rgb,uv):
    u,v=uv
    i,j=u.astype(int),v.astype(int)
    x,y=(u-i)[:,:,None],(v-j)[:,:,None]
    row0=rgb[j,i]*(1.-x)+rgb[j,i+1]*x
    row1=rgb[j+1,i]*(1.-x)+rgb[j+1,i+1]*x
    out=row0*(1.-y)+row1*y
    median=np.median(out,axis=0)
    return median


def wheels(image,lenses):
    rgb=np.asarray(image.convert('RGB'))
    return np.asarray([sample(rgb,uv) for uv in lenses])


def summary(rgb):
    return np.array([rgb[:,span,:].mean(axis=1) for span in RANGES]).transpose(1,0,2)


def contents(photos,folders,strict):
    rows=[]
    for car in GRID:
        code=car.code.replace(' ','-')
        data=STUDIES[car.id]
        lenses=[spindle(car,data,rear) for rear in (False,True)]
        w,h=data['frame']
        y=(data['row']-1)*h
        with Image.open(photos[data['plate']-1]) as im:
            if im.size!=(1200,1500):raise ValueError(im.size)
            ref=wheels(im.crop((0,y,w,y+h)),lenses)
        row=dict(code=code,source=summary(ref).round(2).tolist(),trials={})
        for d in folders:
            src=d/(code+'.png')
            if not src.is_file() and not strict:continue
            with Image.open(src) as im:
                if im.width*h!=im.height*w:raise ValueError(src)
                now=wheels(im.resize((w,h),Image.Resampling.LANCZOS),lenses)
            errors=abs(ref-now)
            delta=summary(errors).mean(axis=2)
            row['trials'][d.name]=dict(sha256=digest(src),colours=summary(now).round(2).tolist(),
                differences=delta.round(2).tolist(),rgbMAE=round(float(errors.mean()),3))
        print(code,' '.join(tag+' '+str(info['rgbMAE']) for tag,info in row['trials'].items()))
        rows.append(row)
    means={d.name:round(float(np.mean([v['trials'][d.name]['rgbMAE'] for v in rows])),3)
           for d in folders if all(d.name in v['trials'] for v in rows)}
    print('Mean',means)
    return dict(units='mean absolute difference of azimuthal median RGB on 0 to 255',
        azimuths=128,radiiMm=BINS,wheels=['front','rear'],references=[digest(p) for p in photos],
        cars=rows,means=means)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('folders',nargs='+',type=Path)
    parser.add_argument('--photos',nargs=2,type=Path,required=True)
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--strict',action='store_true')
    options=parser.parse_args()
    result=contents(options.photos,options.folders,options.strict)
    options.report.parent.mkdir(exist_ok=True,parents=True)
    options.report.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
