"""Measure the visible slot on either side of the VCARB nose bridge.

Use the two frozen camera registrations. Measure widths on native rows
below the oval port, so the wheel solution's lateral offset cancels.
The darker far edge can include other wing hardware. No depth is inferred.
"""
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter1d

from forebody_wall_fit import read,digest
from forebody_vcarb_arch import CODE,LEGS

HERE=Path(__file__).resolve().parent
FRONT='gp-rb-9.webp'
ANGLE='gp-rb-6.webp'
# Port centre, vertical sampling interval, windows containing the two
# inner light-to-dark transitions. Never selected from a model silhouette.
BANDS={
    FRONT:((947,1452),(1511,1520),((857,873),(1039,1057))),
    ANGLE:((2356,1466),(1519,1534),((2252,2264),(2374,2396)))
}
HASH={FRONT:'1c961d10bea3415a0ea11dae398240f9bcb4b5054a5693ce487ad07f52485c0c',
      ANGLE:'44bcd3c45f05877043e7d2a5541c3e2eb8209d27ed5b86384f828f6d7215804c'}


def views(car):
    from alternate_views import INDEX,solve
    main=next(r for r in read(HERE/'oblique.json') if r['id']=='rb')
    front=np.array(main['lens'],float)
    front[4:]*=3200./768.
    yield FRONT,front
    rows=read(INDEX)
    case=next(k for k in (rows.values() if isinstance(rows,dict) else rows) if k['file']==ANGLE)
    t,tyre,hub=solve(car,case)
    assert case['size']==[3200,1800] and tyre<3. and hub<.25
    t[4:]*=3200./case['width']
    yield ANGLE,t


def edges(directory,name,blur):
    path=directory/name
    assert digest(path)==HASH[name]
    _,(y0,y1),pairs=BANDS[name]
    with Image.open(path) as photo:
        assert photo.size==(3200,1800)
        result=[]
        for sign,(a,b) in zip((1,-1),pairs,strict=True):
            pixels=np.asarray(photo.crop((a,y0,b,y1)).convert('RGB'),float)[:,:,2]
            slope=sign*np.diff(gaussian_filter1d(pixels,blur,axis=1),axis=1)
            edge=slope.argmax(axis=1)
            assert np.all((edge>0)&(edge<slope.shape[1]-1))
            result.append((a+1+edge,slope.max(axis=1)))
    return np.column_stack([p[0] for p in result]),np.minimum(*[p[1] for p in result])


def section(parts,pose,probe):
    from track_projection import project
    from forebody_mounted_outline import contour
    from sculpt import part_mesh
    curves=[]
    for i in LEGS:
        v,f=part_mesh(parts[i])
        pts=project(pose,v[:,:3])
        _,row=contour(pts[:,::-1][f],int(pts[:,1].min())-1,int(pts[:,1].max())+1,probe)
        curves.append(np.asarray([row[y] for y in probe]))
    out=np.column_stack((curves[0][:,1],curves[1][:,0]))
    assert (out[:,0]<out[:,1]).all()
    return out


def survey(old,new,car,directory):
    from track_projection import project
    p=old[0].data[0]
    port=p[3].mean(0)
    port[0]=p[7,0,0]
    assert old[0] is new[0]
    result={}
    for name,pose in views(car):
        origin,(a,b),_=BANDS[name]
        xy=project(pose,port[None,:])[0]
        observed,gradient=edges(directory,name,1.)
        ys=np.arange(a,b)+.5
        delta=xy-origin
        row=dict(image=HASH[name],pose=pose.tolist(),port=xy.tolist(),drift=delta.tolist(),
                 rows=ys.tolist(),edges=observed.tolist(),contrast=gradient.tolist())
        def measure(parts,offset,marks):
            projected=section(parts,pose,ys+offset)
            d=np.diff(projected-marks,axis=1).ravel()
            return dict(edges=projected.tolist(),mae=float(np.mean(abs(d))),bias=float(np.mean(d)))
        for key,parts in [('before',old),('after',new)]:
            row[key]=measure(parts,delta[1],observed)
            row[key]['absoluteRows']=measure(parts,0.,observed)['mae']
            row[key]['blur']=[measure(parts,delta[1],edges(directory,name,s)[0])['mae'] for s in (.75,1.25)]
        print(name,'MAE',row['before']['mae'],row['after']['mae'],
              'fixed rows',row['before']['absoluteRows'],row['after']['absoluteRows'],flush=True)
        for field in ('mae','absoluteRows','blur'):
            assert np.all(np.asarray(row['after'][field])<row['before'][field]),(name,field)
        result[name]=row
    return result
