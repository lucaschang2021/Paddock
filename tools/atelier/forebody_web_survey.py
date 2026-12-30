"""Measure the leading wall and the sightline behind the A526 mount.

Wheel cameras are reused without aligning the support. A ray can strike
the remote half of the wing and still look like empty space in a glossy
render. Report the actual first hit and the photo values, separately.
"""
from pathlib import Path
import numpy as np
from PIL import Image
from forebody_bridge_sight import orthographic,oblique,rays,trace
from forebody_wall_fit import read,digest
from forebody_web import CODE

HERE=Path(__file__).resolve().parent
# Survey in the unscaled image. For the montage use its local row index.
SITES=(
    ('test-2.jpg', (1080,174,80,50,8), (1094,198,1124,214)),
    ('gp-alpine-7.webp', (2830,1435,300,200,2), (2940,1500,3010,1572)),
    ('bahrain-17-alpine.webp', (2120,208,215,163,3), (2216,310,2258,331)),
)


def geometry(parts):
    from sculpt import part_mesh
    xyz,ids,tags=[],[],[]
    start=0
    for i,m in enumerate(parts):
        if i and m.group!=1:
            continue
        v,f=part_mesh(m)
        v=v[:,:3]
        if v[:,0].min()>-2200:
            continue
        f=f.reshape(-1,3)
        tag={0:1,978:2,992:3,964:4,1020:6,1033:7}.get(i,8)
        mark=np.full(len(f),tag,'u1')
        if i==964:
            mark[v[f][:,:,2].mean(1)>0]=5
        xyz.append(v)
        ids.append(f+start)
        tags.append(mark)
        start+=len(v)
    return rays(np.concatenate(xyz),np.concatenate(ids),np.concatenate(tags))


def edge(image,views,window):
    # The first and last rows touch the overhanging nose and shoe. Sample
    # the nine intervening rows, with a fresh background level for each.
    x0,y0,_,_,res=window
    rows=[]
    for y in range(203,212):
        line=image[y,1131:1144].astype(float)
        threshold=.5*(np.median(line[:4])+np.median(line[8:]))
        ix=int(np.flatnonzero(line>=threshold)[0])
        assert 3<=ix<=6 and line[ix]-line[ix-1]>12
        at=1131.+ix-.5+(threshold-line[ix-1])/(line[ix]-line[ix-1])
        hits=[]
        for m in views:
            section=m[(y-y0)*res+res//2]
            j=np.flatnonzero(np.isin(section,(2,3)))
            assert len(j)
            hits.append(x0+(int(j[-1])+1)/res)
        rows.append([y,float(at),*hits])
    a=np.asarray(rows)
    errors=np.abs(a[:,2:]-a[:,1:2])
    mean=errors.mean(0)
    check=errors[1::2].mean(0)
    assert mean[1]<.65*mean[0] and check[1]<.70*check[0],(mean,check)
    return dict(rows=rows,mean=mean.tolist(),alternating=check.tolist())


def assess(car,before,after,work):
    study=work/'checks'
    ref=work.parent/'shared/reference'
    wheel=read(study/'WheelTrace.json')['cars'][CODE]
    profile=read(study/'WheelCamera.json')['cars'][CODE]
    fixed=read(study/'DatumSurvey.json')['oblique']
    alt=next(r for r in read(HERE/'support_views.json') if r['id']==car.id)
    names=[wheel['file'],fixed['file'],alt['file']]
    assert names==[p[0] for p in SITES]
    assert fixed['size']==[3200,1800] and alt['frame']==[830,553]
    lenses=(orthographic(car,wheel,profile),
            oblique(dict(lens=fixed['views'][0]['pose'],size=fixed['size'],width=512)),
            oblique(dict(lens=alt['lens'],size=[2700,1800],width=830)))
    scenes=geometry(before),geometry(after)
    report=[]
    for j,((name,box,interior),optics) in enumerate(zip(SITES,lenses,strict=True)):
        u,v,_,_,scale=box
        x,y,X,Y=interior
        frames=trace(scenes,optics,*box)
        cuts=[m[(y-v)*scale:(Y-v)*scale,(x-u)*scale:(X-u)*scale] for m in frames]
        src=ref/name
        with Image.open(src) as picture:
            grey=np.asarray(picture.convert('L'))[wheel['offset'] if j==0 else 0:]
        old,new=cuts
        # Count transitions on a fixed grid. Keep the native raster area,
        # the number of camera samples, and the brightness in the photo.
        used=(old==5)&np.isin(new,(2,3))
        yy,xx=np.nonzero(used)
        levels=grey[yy//scale+y,xx//scale+x]
        counts=[int(np.count_nonzero(m==5)) for m in cuts]
        assert counts[0]>60 and counts[1]<.55*counts[0] and len(xx)>60,counts
        assert np.percentile(levels,95)<50
        row=dict(file=name,sha256=digest(src),window=box,region=interior,
                 samples=old.size,farWing=counts,projectedArea=[q/scale**2 for q in counts],
                 covered=len(xx),grey=np.percentile(levels,[5,50,95]).tolist())
        if j==0:
            row['front']=edge(grey,frames,box)
        elif j==1:
            assert row['sha256']==fixed['sha256']
        print('Sightline',name,counts,row['grey'],row.get('front',{}).get('mean'),flush=True)
        report.append(row)
    return report
