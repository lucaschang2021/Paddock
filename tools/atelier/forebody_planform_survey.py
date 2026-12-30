"""Measure the three new nose references, in original image pixels.

Regress the camera against the tyres, Halo, roll-hoop camera and wing,
never against the width of the nose. Display-car bodywork can differ from
the event-specific installed positions. Report both raw and aligned widths.
"""
import math
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares

# Centreline is interpolated between the bridge and the terminal.
# Inputs are native pixels after turning the second phone image upright.
# (frame, tyre crown Y, projected axle-line span outside and inside,
# rear crown Y, rear outer width, T camera height, Halo height,
# wing lower edge, left/right wingtip distance, T width, principal points)
STUDIES={
    1:('R26',572,624,329,460,313,410,471,948,726,53,[(402,378),(715,376),(915,374)]),
    2:('MAC-26',227,931,506,None,None,152,190,631,1110,73,[(150,626),(420,625),(574,623)]),
    5:('A526',775,472,274,669,336,615,690,1002,486,53,[(615,527),(830,524),(964,521)]),
    6:('A526',592,934,535,None,None,464,526,944,976,89,[(464,526),(698,526),(860,525)]),
}
# Trace the outside envelope, not the ink or the leg/wing highlights.
# Each trace records row, left edge, right edge, uncertainty on HALF width.
TRACES={
    1:[(618,324,428,3),(652,322,431,2),(690,322,430,2),
       (730,322,429,2),(766,323,428,2),(805,323,426,2),
       (833,324,425,2),(856,326,423,2),(875,330,418,2),
       (889,336,412,2.5),(902,343,405,2.5),(912,352,396,3),(918,363,385,4)],
    2:[(303,553,697,4),(332,549,701,3),(357,547,704,3),
       (384,546,705,3),(407,546,704,3),(435,546,704,3),
       (461,547,703,3),(484,548,702,3),(504,551,699,3),
       (519,556,694,4),(533,562,688,5),(547,570,680,6),(562,582,666,8)],
    5:[(796,480,568,2.5),(816,483,563,2.5),(837,485,560,2),
       (857,486,559,2),(874,487,557,2),(896,488,556,2),
       (917,489,553,2),(935,490,552,2),(947,491,551,2),
       (955,493,549,2),(961,499,543,2.5),(965,508,534,3)],
    6:[(650,446,605,3),(670,450,601,3),(686,451,600,3),
       (708,453,598,3),(733,454,596,3),(756,455,595,3),
       (779,457,593,3),(799,459,591,3),(820,462,589,3),
       (835,465,585,2.5),(844,473,578,3),(849,484,569,3),(852,503,551,4)],
}
def project(q,p):
    m,depth,angle,y0=q
    a=np.deg2rad(angle)
    u,v=p[...,0]+1645.,p[...,1]-350.
    k=m/(1.+(u*np.cos(a)-v*np.sin(a))/depth)
    return np.stack((k*p[...,2],y0-k*(u*np.sin(a)+v*np.cos(a))),-1)

def rig(i):
    from geometry import sample
    from assembly import shared
    c,top,out,inner,far,span,tc,halo,front,wing,tspan,_=STUDIES[i]
    obj=shared()
    tyres=[sample(obj[j])[0][::3,::3,:].reshape(-1,3)for j in (188,468)]
    h={'R26':[-670,877,0.],'MAC-26':[-550,880,0.],'A526':[-613,825,0.]}[c]
    t={'R26':[204,1083,129.],'MAC-26':[283,1084,132.],'A526':[250,1044,135.]}[c]
    tip=[-2893.,{'R26':104.,'A526':80.,'MAC-26':89.}[c],0.]
    def residual(q, details=False):
        l,r=(project(q,p) for p in tyres)
        g,cam,f,w=project(q,np.array([h,t,tip,[-2800.,133.,895.]]))
        d=[(l[:,1].min(),top,6.),(2*l[:,0].max(),out,19.),
           (cam[1],tc,13.),(cam[0]*2,tspan,12.),(g[1],halo,10.),
           (2*np.min(l[:,0]),inner,30.),
           (w[0]*2,wing,32.),(f[1],front,14.)]
        if far is not None:d.extend([(np.min(r[:,1]),far,8.),(2*r[:,0].max(),span,18.)])
        if details:return np.round(np.array(d)[:,0]-np.array(d)[:,1],1)
        return [(a-b)/s for a,b,s in d]
    q=least_squares(residual,[out/1960.,7000.,12.,top+out*.185],
                    bounds=([.13,2650.,-4.,top+50.],[.68,64000.,36.,top+320.]),
                    loss='soft_l1',x_scale='jac').x
    return q,residual(q,True)

from functools import lru_cache
@lru_cache(None)
def basis3(n,steps=36,rings=6):
    from geometry import axial,periodic
    t=axial(n,steps)[0];u=periodic(32,rings)[0]
    return t,u

def shell(net,steps=36,rings=6):
    t,u=basis3(len(net),steps,rings)
    # Cut ahead of the separate monocoque seal. Knots here have identical spacing.
    a=t[(t@net[:,0,0])<-1560.]
    return u@(a@net.reshape(len(net),-1)).reshape(len(a),32,3)

def outline(net,q,steps=36,rings=6):
    pts=shell(net,steps,rings);p=project(q,pts)
    sel=p[...,0]>=0.
    y=p[sel,1];x=p[sel,0];lo=math.floor(y.min());hi=math.ceil(y.max())
    r=np.zeros(hi-lo+1)
    np.maximum.at(r,(y-lo).round().astype(int),x)
    z=np.arange(lo,hi+1)
    return z[r>0],r[r>0],y.max()

BASE={1:920.,2:574.,5:966.,6:853.}
SIDE=[(90,812),(100,805),(115,794),(130,786),(145,779),(160,772),
      (180,764),(200,757),(220,751),(235,747),(250,743),(270,738)]
def stats(a):
    return dict(n=len(a),mean=float(abs(a).mean()),maximum=float(abs(a).max()),
                bias=float(a.mean()),alternate=float(abs(a[1::2]).mean()))
def silhouette(net,q,i):
    y,width,tip=outline(net,q,80,14)
    marks=np.asarray(TRACES[i])
    Y=marks[:,0]
    observed=np.diff(marks[:,1:3],axis=1)[:,0]*.5
    shift=BASE[i]-float(tip)
    # At the terminal the true width goes to zero. Never extrapolate the
    # last covered scanline across the space beneath the shell.
    a=np.interp(Y,y,width,left=np.nan,right=np.nan)
    b=np.interp(Y,y+shift,width,left=np.nan,right=np.nan)
    return dict(tip=float(tip),vertical=shift,
                line=np.stack([y,width],axis=1).round(3).tolist(),
                raw=a,local=b,observed=observed)
def compare(first,last,i):
    q,e=rig(i)
    a,b=(silhouette(n,q,i)for n in (first,last))
    valid={}
    for key in ('raw','local'):
        valid[key]=np.isfinite(a[key])&np.isfinite(b[key])
        assert sum(valid[key])>=8
        for t in [a,b]:
            use=valid[key]
            delta=(t[key]-t['observed'])[use]
            t[key+'Error']=stats(delta)
            t[key]=[float(v)if np.isfinite(v)else None for v in t[key]]
            if key=='local':t['tipError']=stats(delta[-7:])
    for t in [a,b]:t.pop('observed')
    return dict(camera=q.tolist(),landmarkResidual=e.tolist(),before=a,after=b,points=TRACES[i])
def side(nets):
    # Only the ridge above the endplate is visible. Use the front axle
    # at x=412 and the first visible leading corner x=85 as longitudinal
    # references. Measure apparent bend after registration at the last
    # three marks. Never infer the keel from the endplate.
    marks=np.array(SIDE)
    lo=85.;axle=412.;centre=793.
    result={}
    for code,net in zip(('before','after'),nets,strict=True):
        p=shell(net,85,12)
        x=p[:,0,0];y=p[:,:,1].max(axis=1)
        first=x.argmin()
        pixels=lo+(x-x.min())*(axle-lo)/(-1645.-x.min())
        curve=centre+(352.5-y)*(285./705.)
        projected=np.interp(marks[:,0],pixels[first:],curve[first:])
        diff=projected-marks[:,1]
        if code=='before':bias=float(diff[-3:].mean())
        result[code]=dict(raw=stats(diff),local=stats(diff[:-3]-bias),
                          line=np.column_stack((pixels[first:],curve[first:])).round(3).tolist())
    result.update(bias=bias,trace=SIDE)
    return result

def alpine_historical(c,pair):
    """Require the photographed edge and BOTH fitted edges to clear the pylon.

    The reference windows are in pixels relative to the visible tip. A
    changed leg or lower return can hide a sample that passed on the race car.
    Retain the exclusion count and never fit the occluder as the nose floor.
    """
    import alpine_probe as a
    from forebody_photograph import cap
    from forebody_checks import part_mesh
    import json
    case=json.loads((a.SRC/'alternate_views.json').read_bytes())['A526']
    race=next(r for r in json.loads((a.SRC/'support_views.json').read_bytes())if r['id']==c.id)
    low,high=a.profiles()
    sensors=[('gp-alpine-7.webp',a.solve(c,case)[0],3200/512,low),
             ('bahrain-17-alpine.webp',race['lens'],2700/830,high)]
    result=[{},{}]
    for label,lens,scale,(delta,reference,_) in sensors:
        data=[]
        for parts in pair:
            nose=cap(parts[0])
            pylons=np.vstack([part_mesh(p)[0][:,:3]for p in parts if p.name=='Nose pylon'])
            xy=a.project(lens,nose.reshape(-1,3)).reshape(*nose.shape[:2],2)*scale
            xs=xy[:,:,0].max()-delta
            margin=xs-a.project(lens,pylons)[:,0].max()*scale
            data.append((xy,xs,margin))
        visible=(data[0][2]>0.)&(data[1][2]>0.)
        assert visible.sum()>=3,(label,visible)
        for row,(xy,xs,margin) in zip(result,data,strict=True):
            assert np.all(margin[visible]>0.)
            u=np.ptp(a.bounds([xy],xs[visible]),axis=0)-reference[visible]
            assert np.isfinite(u).all()
            row[label]=dict(chord=stats(u),skipped=np.flatnonzero(~visible).tolist(),
                            clearPx=float(margin[visible].min()))
        print('Visible',label,int(visible.sum()),'of',len(visible),flush=True)
    for row,parts in zip(result,pair,strict=True):
        err=np.asarray(a.lip(c,a.SIDE,parts[0].data[0])['outlinePx'])-a.EDGE[c.id]
        row['profile']=dict(chord=stats(err[1,:3]-err[0,:3]),crest=stats(err[0]))
    return result


def compare_existing(c,stock,new):
    from forebody_cap_trials import cameras
    from forebody_rear_package import CARS
    if c=='A526':return alpine_historical(CARS[c],(stock,new))
    scan=cameras(CARS[c],c)
    results=[]
    for part in (stock[0],new[0]):
        records={}
        for label,(u,v)in scan(part).items():
            row={}
            if len(u):row['chord']=stats(np.array(u))
            if len(v):row['crest']=stats(np.array(v))
            records[label]=row
        results.append(records)
    return results

def references(root):
    # User photos are inputs, local only, and never placed in app assets.
    from PIL import Image
    from forebody_wall_fit import digest
    contents={}
    for i in range(1,8):
        file,=root.glob(str(i)+'-*.jpg')
        with Image.open(file)as p:
            size=list(p.size)
            assert p.getexif().get(274,1)==1
            if i==2:size=size[::-1]
            assert tuple(size)==[
                          (794,1280),(1280,779),(1042,1280),(1027,1280),
                          (1038,1280),(1037,1280),(1020,1280)][i-1]
        contents[i]=dict(name=file.name,size=size,sha256=digest(file))
    return contents

def photo(inputs,folder,key):
    from PIL import Image
    from forebody_wall_fit import digest
    ref=inputs[str(key)]
    p=folder/ref['name']
    assert p.parent==folder and digest(p)==ref['sha256']
    a=Image.open(p).convert('RGB')
    return a.transpose(Image.Transpose.ROTATE_90)if key==2 else a
