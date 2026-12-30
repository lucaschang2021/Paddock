"""Measure genuine outer sections in the model reference frame.

The four tip stations are *behind the lip* of each edition. All other
stations use a single XF for the pair. Positive first coordinate on each
cross-section points to the driver's left, second coordinate is height.
"""
import os
os.environ.setdefault('ATELIER_SERIES','track')
import json
from argparse import ArgumentParser
from pathlib import Path
import numpy as np
from track_nose_check import periodic,depths,STATIONS
from forebody_checks import placed,skin,spline_at,refine,basis,GRID,number

TIP=(35,70,160,235,300)
FIXED=(-818,-547,-292,-145,0,320,550,780,865)
MARKERS=['N'+str(x) for x in TIP]+['A'+str(x) for x in FIXED]


def sections(c,part):
    net=part.data[0]
    knots,k=refine(net,part.seams)
    fine=[]
    depths(net,sections=fine)
    data=np.array(fine)[[STATIONS.index(x) for x in TIP]]
    u=periodic(32,4)[0]
    x=np.array(FIXED)+float(c.front)
    section=spline_at(knots,x,k)
    curves=np.concatenate([u@data,u@section[:,:,[2,1]]])
    ts=np.linspace(k[0],k[-1],4096)
    raw=basis(k,ts)[0]@knots[:,0,0]
    lip=raw.min()
    assert lip+TIP[-1]<min(x)
    positions=np.r_[lip+np.array(TIP),x]
    result={}
    for name,axis,line in zip(MARKERS,positions,curves,strict=True):
        width,height=np.ptp(line,axis=0)
        result[name]=dict(x=float(round(axis,3)),w=round(width,3),h=round(height,3),
            low=round(line[:,1].min(),3),high=round(line[:,1].max(),3),edge=line.round(2))
    xx=np.linspace(lip+5.,c.front+928.,320)
    # The duct bends inwards again. Invert only the exterior branch.
    idx=int(raw.argmin())
    end=int(np.searchsorted(raw[idx:],xx[-1])+idx+2)
    outer=raw[idx:end]
    assert np.all(np.diff(outer)>0.)
    t=np.interp(xx,outer,ts[idx:end])
    for _ in range(4):
        weight,der=basis(k,t)
        t-=(weight@knots[:,0,0]-xx)/(der@knots[:,0,0])
    weight=basis(k,t)[0]
    assert abs(weight@knots[:,0,0]-xx).max()<.0001
    yy=(weight@knots[:,:,1])@u.T
    return dict(sections=result,lip=round(lip,3),
                profile=np.stack([xx,yy.min(1),yy.max(1)],1).round(2))


def run(folder):
    info=json.loads((folder/'Inspection.json').read_bytes())
    rows={}
    for c in GRID:
        code=c.code.replace(' ','-')
        p=info[code]
        shapes=[]
        for edition,key in (('detail','prior'),('volume','now')):
            rec=sections(c,skin(placed(c,edition)))
            for x in FIXED:
                if x not in p['stationXF']:continue
                s=p[key]['depth'][p['stationXF'].index(x)]
                # The inspection uses the rendered tessellation. Record the
                # chord error rather than folding it into the CAD measurement.
                cut=rec['sections']['A'+str(x)]
                cut['meshH']=s
                cut['meshMinusCAD']=round(s-cut['h'],4)
                if x==-145:
                    assert abs(cut['meshMinusCAD'])<.2
                if abs(cut['meshMinusCAD'])>=.2:
                    print('Recheck chord',code,key,x,cut['meshMinusCAD'],flush=True)
            for x in TIP:
                s=p[key]['noseMM'][p[key]['stationsMM'].index(x)][0]
                assert abs(rec['sections']['N'+str(x)]['h']-s)<.02,(code,x,s)
            shapes.append(rec)
        rows[code]=dict(axle=c.front,old=shapes[0],new=shapes[1])
        print(code,round(shapes[1]['sections']['A-145']['h'],2),flush=True)
    (folder/'Sections.json').write_text(json.dumps(rows,separators=(',',':'),default=number,allow_nan=False),encoding='utf8')


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    run(p.parse_args().folder)
