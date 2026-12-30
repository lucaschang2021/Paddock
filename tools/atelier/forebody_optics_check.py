"""Measure both position-2 modules in the same coordinate system as the car.

The optical axis and the front, inboard and top limits use estimates of
the FIA reference planes. This compares visible exterior geometry only.
The original photos and poses are read only. Model units are millimetres.
"""
import os
os.environ.setdefault('ATELIER_SERIES','track')
import json
from argparse import ArgumentParser
from pathlib import Path
from dataclasses import asdict
import numpy as np
from forebody_checks import (GRID,placed,common,mesh_verify,number,ray_hits,
                             points,static_pairs,validate_solid,NOSE)
from forebody_optics import RECORDS, form, CAMERA_NAMES
from forebody_sight import measure
from track_projection import project
from sculpt import part_mesh
from track_nose_volume import GROUND

# End-wall centres, native survey registration scaled to 768 x 432.
# MCL40 opposite face hidden by nose. Do not fit to a synthetic observation.
MARKS={
 "W17": [
  [
   342,
   164
  ],
  [
   474,
   142
  ]
 ],
 "SF-26": [
  [
   298,
   256
  ],
  [
   389,
   259
  ]
 ],
 "MCL40": [
  [
   347,
   250
  ],
  None
 ],
 "RB22": [
  [
   254,
   243
  ],
  [
   401,
   240
  ]
 ],
 "AMR26": [
  [
   292,
   264
  ],
  [
   444,
   257
  ]
 ],
 "A526": [
  [
   295,
   198
  ],
  [
   470,
   230
  ]
 ],
 "FW48": [
  [
   327,
   267
  ],
  [
   460,
   286
  ]
 ],
 "VCARB-03": [
  [
   184,
   300
  ],
  [
   307,
   303
  ]
 ],
 "VF-26": [
  [
   378,
   281
  ],
  [
   503,
   287
  ]
 ],
 "R26": [
  [
   420,
   194
  ],
  [
   545,
   181
  ]
 ],
 "MAC-26": [
  [
   379,
   264
  ],
  [
   517,
   270
  ]
 ]
}

def limits(c,points):
    x,y,z=points.T
    x=x-c.front
    h=y-GROUND
    a=np.abs(z)
    t=(x+1250.)/1105.
    values={
        'forward':x+450.,'rear':-150.-x,
        'low':h-325.,'high':550.-h,
        'outboard':330.-a,'inboard':a-(85.+50.*t),
        'roof':220.+330.*t-h,
    }
    return {k:round(float(v.min()),4)for k,v in values.items()}


def match(c,lens):
    code=c.code.replace(' ','-')
    s=RECORDS[c.id]
    xyz=np.array([[c.front+s.xf,s.level,j*s.span] for j in (-1.,1.)])
    xy=project(lens,xyz)
    xy=xy[np.argsort(xy[:,0])]
    pairs=[]
    for a in MARKS[code]:
        if not a:continue
        j=int(np.argmin(np.linalg.norm(xy-a,axis=1)))
        pairs.append(dict(photo=a,centre=xy[j].round(3),errorPx=round(float(np.linalg.norm(xy[j]-a)),3)))
    assert len(pairs)==1 or not np.array_equal(pairs[0]['centre'],pairs[1]['centre'])
    return pairs


def passages(c,parts,s):
    # First return on forward rays, across a disk just ahead of the lens.
    # Continue to the last point of the front wing and beyond.
    xyz,tri,_=points(c,parts+common())
    phi=np.linspace(0.,2.*np.pi,24,endpoint=False)
    ring=np.r_[0.,np.repeat([2.9,5.65],len(phi))]
    theta=np.r_[0.,np.tile(phi,2)]
    v=np.array([ring*0+c.front+s.xf-.5*s.chord-1.811,
                s.level+ring*np.sin(theta),s.span-s.optical+ring*np.cos(theta)]).T
    d,hits=ray_hits(xyz[:,:3],tri,v,np.broadcast_to([-1.,0.,0.],v.shape))
    assert np.all(hits==-1),(c.code,d.min())
    # Both mounting shoes must engage the actual skin. Measure the buried
    # depth on the socket centre line, without sampling the collar itself.
    skin=next(p for p in parts if p.name==NOSE)
    xyz,tri=part_mesh(skin)
    ray=np.array([[0.,0.,1.],[0.,0.,-1.]])
    base=np.broadcast_to([c.front+s.xf,s.level,0.],ray.shape)
    d,hits=ray_hits(xyz[:,:3],tri,base,ray)
    assert np.all(hits>=0) and np.all(d>s.seat) and np.all(d<s.inboard),(c.code,d)
    return dict(rays=len(v),occlusions=0,engagement=(d-s.seat).round(3),
                exposedNeck=(s.inboard-d).round(3))


def joints(c,parts,kit):
    # Positions are stable within a kit, even when the host part count varies.
    pairs,n=static_pairs(c,parts+kit,range(len(parts),len(parts)+len(kit)))
    shell=next(j for j,p in enumerate(parts)if p.name==NOSE)
    k=len(parts)
    want={(shell,k),(shell,k+3),(k,k+1),(k+1,k+2),(k+3,k+4),(k+4,k+5),(k+5,k+6)}
    got={tuple(int(z.split(' ',1)[0]) for z in u.split(' / '))for u in pairs}
    assert got==want,(c.code,got-want,want-got,sorted(pairs))
    return dict(candidates=n,joints=sorted(pairs),unexpected=0)


def clearance(c,parts,kit):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from step import build
    rods=[p for p in parts if p.name=='Track rod' and
          part_mesh(p)[0][:,0].mean()<c.front+10.]
    assert len(rods)==2
    def side(p):
        return part_mesh(p)[0][:,2].mean()>0
    result=[]
    for p in rods:
        u=build(p,0)
        for q in kit:
            if q.name not in CAMERA_NAMES[:2] or side(p)!=side(q):continue
            solver=BRepExtrema_DistShapeShape(u,build(q,0))
            assert solver.IsDone()
            result.append(round(float(solver.Value()),4))
    assert len(result)==4 and min(result)>.75,(c.code,result)
    return result


def run(c,root,dry):
    code=c.code.replace(' ','-')
    s=RECORDS[c.id]
    host=placed(c,'volume')
    kit=form(c)
    result=dict(spec=asdict(s),parts=[mesh_verify(p,True)for p in kit])
    for row,p in zip(result['parts'],kit):
        if not dry:row['mm3']=validate_solid(c,p)
    assert len(kit)==7 and all(p.group==0 for p in kit)
    fine=form(c,fine=True)
    for p in fine:
        v,f=part_mesh(p)
        assert np.isfinite(v).all()
        x=v[f,:3]
        dots=(np.cross(x[:,1]-x[:,0],x[:,2]-x[:,0])*v[f,3:6].mean(axis=1)).sum(axis=1)
        assert np.min(dots)>0.,(c.code,p.name,np.min(dots))
    result['envelopeMin']=limits(c,np.concatenate([part_mesh(p)[0][:,:3]for p in kit+fine]))
    assert min(result['envelopeMin'].values())>0. and s.inboard-s.seat<=25.,(code,result['envelopeMin'])
    result['photo']=match(c,json.loads((root/'Oblique.json').read_bytes())['rows'][code]['lens'])
    result['optics']=passages(c,host+kit,s)
    result['mobile']=joints(c,host,kit)
    if not dry:
        result['studio']=joints(c,host,fine)
        result['rodClearance']=clearance(c,host,kit)
        sight=measure(c,host+kit)
        prior=json.loads((root/'Inspection.json').read_bytes())[code]['sight']
        for k in ('misses','blocked','intrusionPx','newLeaksPx','newBlocksPx'):
            assert sight[k]==prior[k],(c.code,k,sight[k],prior[k])
        result['side']={k:sight[k]for k in ('missPx','blockedPx','intrusionPx')}
    print(code,'min limits',min(result['envelopeMin'].values()),'gap',min(result.get('rodClearance',[0])),
          'seat',result['optics']['engagement'].tolist(),'px',[u['errorPx']for u in result['photo']],flush=True)
    return result


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('--only',nargs='+')
    p.add_argument('--dry',action='store_true')
    o=p.parse_args()
    report={}
    assert __debug__
    for c in GRID:
        key=c.code.replace(' ','-')
        if o.only and key not in o.only:continue
        report[key]=run(c,o.root,o.dry)
    if not o.only and not o.dry:
        assert len(report)==11
        target=o.root/'Optics.json'
        tmp=target.with_suffix('.pending')
        assert not target.is_symlink()and not tmp.is_symlink()
        tmp.write_text(json.dumps(report,indent=1,allow_nan=False,default=number),encoding='utf8')
        tmp.replace(target)
