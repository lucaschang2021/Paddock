"""Check model-space projections against manual measurements of the two W17 views.

All marks are in the supplied 1200 x 750 image frames. The front view uses
lateral offsets from the centre line, averaged from the two sides of the car.
The overhead view uses absolute pixel coordinates. Project the named parts
independently to allow for overlaps. The extents are estimates that constrain
a visual replica, not surveyed engineering dimensions or production tolerances.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np
from geometry import sample
from grid import GRID
from sculpt import part_mesh, shared, specific
from w17_pose import FRONT, TOP, FRONT_X, TOP_HEIGHT, head_on

# Blender studio settings before registration. Keep these fixed as a baseline.
INITIAL_FRONT=(11.12,.441,.468,2.102)
INITIAL_TOP=(.44,0.,0.,2.37)


def marks():
    if GRID[0].id!='mercedes':
        raise ValueError('Unexpected starting order')
    pieces=specific(GRID[0])+shared()
    if not any(p.name=='Halo fairing' for p in pieces):
        raise ValueError('Set ATELIER_SERIES=track to use the circuit assembly')

    def cloud(name,g=None):
        return np.vstack([part_mesh(p)[0][:,:3] for p in pieces
                          if p.name==name and (g is None or p.group==g)])

    pod=next(p for p in pieces if p.name=='Sidepod and radiator throat' and p.group==4)
    rim=sample(pod)[0][15:21].reshape(-1,3)
    nose=cloud('Survival cell and nose')
    front={
        'slick':(cloud('Slick',9),[320,213,554,608],1.4),
        'mirror':(cloud('Mirror shell',4),[222,214,311,241],1.15),
        'halo':(cloud('Halo'),[None,145,139,None],1.2),
        'column':(cloud('Onboard camera'),[None,81,51,98],1.5),
        'box':(cloud('Roll hoop intake'),[None,124,None,None],1.25),
        'rear':(cloud('Rear endplate'),[None,190,187,None],1.1),
        'inlet':(rim,[109,275,307,321],.78),
        'plate':(cloud('Front endplate'),[None,383,435,None],.7),
        'wing':(cloud('Main plane'),[None,None,None,617],1.4),
        'nose':(nose[nose[:,0]<-2800],[None,None,75,549],1.2)
    }
    top={
        'far mirror':(cloud('Mirror shell',3),[45,15,124,116],1.),
        'near mirror':(cloud('Mirror shell',4),[36,604,117,702],1.),
        'halo':(cloud('Halo'),[96,190,None,519],1.2),
        'fairing':(cloud('Halo fairing'),[19,None,None,None],1.05),
        'buckle':(cloud('Buckle'),[182,356,216,391],.65),
        'shoulders':(cloud('Sidepod and radiator throat'),[None,14,None,722],1.),
        'column':(cloud('Onboard camera'),[496,280,584,415],1.42),
        'box':(cloud('Roll hoop intake'),[455,None,None,None],1.1)
    }
    return front,top


def frontal(v,pose):
    d,height,centre,span=pose
    origin=np.array([-d,height,0.])*1000.
    ca=math.atan2(centre-height,d+FRONT_X)
    right=np.array([0.,0.,1.])
    back=np.array([-math.cos(ca),-math.sin(ca),0.])
    frame=np.stack([right,np.cross(right,back)])
    q=v-origin
    return q@frame.T*(head_on(pose)[2]*1200./span)/(-q@back)[:,None]+[0.,375.]


def plan(v,pose):
    x,z,angle,span=pose
    origin=np.array([x,TOP_HEIGHT,z])*1000.
    frame=np.array([[1.,0.,0.],[0.,-math.sin(angle),math.cos(angle)]])
    return (v-origin)@frame.T*(1.2/span)+[600.,375.]


def offsets(project,parts,pose):
    for name,(v,observed,weight) in parts.items():
        q=project(v,pose)
        bounds=np.r_[q.min(0),q.max(0)]
        for axis,p,r in zip(('left','top','right','bottom'),bounds,observed):
            if r is not None:
                yield name,axis,float(p),r,float(p-r),weight


def describe(project,parts,pose):
    values=list(offsets(project,parts,pose))
    err=np.abs([v[4] for v in values])
    return dict(pose=list(pose),count=len(values),meanPixels=round(float(err.mean()),3),
        medianPixels=round(float(np.median(err)),3),peakPixels=round(float(err.max()),3),
        measurements=[dict(part=n,edge=e,observed=r,projected=round(p,3),delta=round(d,3))
                      for n,e,p,r,d,w in values])


def estimate(project,parts,start,bounds,omit=''):
    from scipy.optimize import least_squares
    def error(pose):
        return np.array([d*w for n,_,_,_,d,w in offsets(project,parts,pose) if n!=omit])
    return least_squares(error,start,bounds=bounds,loss='soft_l1',f_scale=9.).x


def compare(refit=False):
    front,top=marks()
    result={}
    for key,project,parts,initial,chosen,bounds in (
        ('front',frontal,front,INITIAL_FRONT,FRONT,([4.,.03,.25,1.735],[23.,1.35,.65,2.56])),
        ('cockpit',plan,top,INITIAL_TOP,TOP,([.198,-.08,-.28,1.97],[.597,.09,.28,2.78]))):
        row=dict(baseline=describe(project,parts,initial),selected=describe(project,parts,chosen))
        if refit:
            solved=estimate(project,parts,chosen,bounds)
            row['fit']=describe(project,parts,solved)
            # Remove a whole component and predict its extent. This only
            # tests pose stability, because bodywork used reference views.
            left=[]
            for name in parts:
                pose=estimate(project,parts,chosen,bounds,name)
                left.extend(abs(d) for n,_,_,_,d,_ in offsets(project,parts,pose) if n==name)
            row['leaveOnePartOutPoseMeanPixels']=round(float(np.mean(left)),3)
        result[key]=row
    return result


if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--refit',action='store_true')
    parser.add_argument('--references',nargs=2,type=Path)
    args=parser.parse_args()
    data=compare(args.refit)
    for i,(view,row) in enumerate(data.items()):
        print(view,{k:q['meanPixels'] for k,q in row.items() if isinstance(q,dict)})
        if args.references:
            row['referenceSHA256']=sha256(args.references[i].read_bytes()).hexdigest()
    args.output.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
