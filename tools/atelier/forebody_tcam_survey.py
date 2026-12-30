"""Measure the A526 cap and aerials in the two locked wheel registrations.

Pixel coordinates are in each native photograph. Neither the cap nor the
aerials take part in solving the pose. Keep the independent horizontal
residual in the receipt even though the part change addresses elevation.
"""
from pathlib import Path
import numpy as np
from PIL import Image

from forebody_arch import read,digest
from forebody_bridge_sight import orthographic,oblique
from forebody_tcam import CODE, PAIR, LEAD
from forebody_tcam_tip import HOUSING, profile

WINDOWS={'Bahrain':(457,2,72,43),'Suzuka':(1125,598,208,140)}


def frames(car,work):
    refs=work.parent/'shared/reference'
    data=read(work/'checks/WheelTrace.json')['cars'][CODE]
    solved=read(work/'checks/WheelCamera.json')['cars'][CODE]
    gp=read(work/'pack/Secondary.json')['cars'][CODE]
    for key,src,pose in (('Bahrain',data,orthographic(car,data,solved)),
                         ('Suzuka',gp,oblique(gp))):
        x,y,w,h=WINDOWS[key]
        low=y+src.get('offset',0)
        photo=refs/src['file']
        assert digest(photo)==src['sha256']
        with Image.open(photo) as f:
            crop=f.crop((x,low,x+w,low+h)).convert('RGB')
        yield key,src['sha256'],crop,lambda p,lens=pose[0],o=(x,y):lens(p)-o


def pick(im,side):
    r,g,b=np.asarray(im,dtype='i').transpose(2,0,1)
    x=np.arange(r.shape[1])
    yellow=(g-b>53)&(r-b>37)&(g>133)
    if not side:
        yellow[77:]=False
        yellow[:,110:]=False
    iy,ix=np.where(yellow)
    assert len(iy)>110
    out={'cap':np.array([.5*(i.min()+i.max()+1) for i in (ix,iy)])}
    # The two forward caps overlap in elevation. In the reverse view
    # both are seen separately, but the rear lead is hidden by the pod.
    spans={'pair':(39,49),'lead':(22,30)} if side else {'near':(114,127),'far':(138,149)}
    for k,(a,bound) in spans.items():
        rows,cols=np.where((b<(151 if side else 126))&(x>=a)&(x<bound))
        first=rows.min()
        out[k]=np.array([cols[rows<=first+1].mean()+.5,first+.5])
    return out


def positions(parts,lens,side):
    from sculpt import part_mesh
    def cloud(i):
        return part_mesh(parts[i])[0][:,:3].astype('d')
    def peak(i):
        xy=lens(cloud(i))
        y=xy[:,1].min()
        return np.array([xy[xy[:,1]<=y+.3,0].mean(),y])
    tip=cloud(269)
    end=lens(tip[tip[:,2]<-134.96])
    out={'cap':.5*(end.min(0)+end.max(0))}
    if side:
        out.update(pair=min(map(peak,PAIR),key=lambda p:p[1]),lead=peak(LEAD))
    else:
        out.update(near=peak(PAIR[0]),far=peak(PAIR[1]))
    return out


def survey(car,old,new,work):
    result={}
    for key,sha,im,lens in frames(car,work):
        side=key=='Bahrain'
        targets=pick(im,side)
        row=dict(image=sha,window=WINDOWS[key],target={k:v.tolist() for k,v in targets.items()})
        for state,parts in [('before',old),('after',new)]:
            q=positions(parts,lens,side)
            residual=np.array([q[k]-v for k,v in targets.items()])
            row[state]=dict(points={k:v.tolist() for k,v in q.items()},
                            maeXY=np.abs(residual).mean(0).tolist(),
                            maxY=float(abs(residual[:,1]).max()))
        assert row['after']['maeXY'][1]<row['before']['maeXY'][1]*.25
        assert row['after']['maxY']<row['before']['maxY']
        print(key,'native pixel MAE (x,y)',row['before']['maeXY'],row['after']['maeXY'],flush=True)
        row['endFace']=profile(im,lens,side,old[HOUSING],new[HOUSING])
        result[key]=row
    return result
