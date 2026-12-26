"""Matched-camera regional feedback for the 11 long-lens side photographs.

The sources are user-selected local contact sheets. Read them as supplied,
without colour correction. The regions are fixed across all model revisions
and exposures. Percentiles include real paint boundaries and occlusion.
Differences are in display units and must not be interpreted as CAD error.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

import numpy as np
from PIL import Image
from grid import GRID
from track_projection import side_lens

HERE=Path(__file__).resolve().parent
STUDIES={d['id']:d for d in json.loads((HERE/'bahrain.json').read_text())['studies']}
ZONES=('rim','tyre','spine','sidepod','nose','wing','sky','road')
WEIGHTS=np.array([1,1,1,2,1,1,0,0])


def regions(car,item):
    w,h=item['frame']
    y,x=np.mgrid[:h,:w]
    uv,origin,back,k=side_lens(car,item)
    radius=k*354
    def dist(p):
        return np.hypot(x-p[0],y-p[1])/radius
    r=np.minimum(dist(item['front']),dist(item['rear']))
    def box(x0,x1,y0,y1,z):
        world=(np.stack([x,y],axis=-1)-origin-uv[:,2]*z)@np.linalg.inv(uv[:,:2]).T
        return ((world[:,:,0]>x0)&(world[:,:,0]<x1)&
                (world[:,:,1]>y0)&(world[:,:,1]<y1))
    return (
        (r>.178)&(r<.692),
        (r>.76)&(r<.931),
        box(208,1277,625,781,-100),
        box(-280,1150,280,561,-493),
        box(-1203,-779,456,529,-174),
        box(1998,2341,617,795,-521),
        (x>w*.736)&(x<w*.956)&(y>h*.12)&(y<h*.37),
        (x>w*.805)&(x<w*.929)&(y>h*.64)&(y<h*.81)&(r>1.02))


def measure(img,areas):
    a=np.asarray(img.convert('RGB')).astype(float)
    levels=a@np.array([.2126,.7152,.0722])
    return [dict(pixels=int(mask.sum()),
           percentiles=np.percentile(levels[mask],[12,50,85,96]).round(2).tolist(),
           average=a[mask].mean(axis=0).round(2).tolist()) for mask in areas]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def compare(photos,folders):
    rows=[]
    for car in GRID:
        item=STUDIES[car.id]
        areas=regions(car,item)
        name=car.code.replace(' ','-')
        w,h=item['frame']
        src=photos[item['plate']-1]
        y=(item['row']-1)*h
        with Image.open(src) as image:
            if image.size!=(1200,1500):raise ValueError(src)
            ref=measure(image.crop((0,y,w,y+h)),areas)
        trials={}
        for folder in folders:
            path=folder/(name+'.png')
            if not path.exists():continue
            with Image.open(path) as image:
                if image.width*h!=image.height*w:raise ValueError(path)
                data=measure(image.resize((w,h),Image.Resampling.LANCZOS),areas)
            diff=np.array([np.subtract(a['percentiles'],b['percentiles']) for a,b in zip(data,ref)])
            delta=abs(diff).mean(axis=1)
            trials[folder.name]=dict(sha256=digest(path),areas=data,
                 mae=delta.round(2).tolist(),body=round(float(np.average(delta,weights=WEIGHTS)),3))
        if trials:
            print(name,' '.join(k+' '+str(v['body']) for k,v in trials.items()),flush=True)
            rows.append(dict(code=name,row=item['row'],plate=item['plate'],reference=ref,renders=trials))
    totals={d.name:round(float(np.mean([r['renders'][d.name]['body'] for r in rows])),3)
            for d in folders if len(rows)==len(GRID) and all(d.name in r['renders'] for r in rows)}
    print('Mean',totals)
    return dict(zones=ZONES,weights=WEIGHTS.tolist(),luminancePercentiles=[12,50,85,96],
        units='display-referred luma on 0 to 255, uncorrected',
        references=[digest(p) for p in photos],trials=rows,means=totals)


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('folders',nargs='+',type=Path)
    cli.add_argument('--photos',nargs=2,required=True,type=Path)
    cli.add_argument('--report',required=True,type=Path)
    o=cli.parse_args()
    result=compare(o.photos,o.folders)
    o.report.parent.mkdir(exist_ok=True,parents=True)
    o.report.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
