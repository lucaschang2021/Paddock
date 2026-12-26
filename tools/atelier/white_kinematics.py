"""Rigid, inspectable exhibition poses for the unpainted Track assembly.

The supplied two names denote the driver's setting, not telemetry. The
sweep is intentionally modest. No hydraulic pressure, permitted control
law or factory travel angles are inferred from launch photographs.
"""
import math
import numpy as np

from track_tail import TAIL,datum,Skin,HINGE
from track_motion import joint
from geometry import unit


BLADE=('Main plane','First flap','Trim flap')
TAILPLANE=('Rear wing main plane','Lower rear flap','Active rear flap')
UPPER_ONLY=('mercedes','aston_martin')
FRONT_MOVING=('Flap actuator','Flap actuation link','Actuator collar',
              'Flap setting screw','Setup collar','Setup clevis')
PINNED=('Front flap bracket','Slot gap separator','Trim flap clevis',
        'Trim clevis pin','Front separator cross pin','Front separator head')
REAR_MOVING=('Lower rear flap','Active rear flap','Flap Gurney','Flap hinge',
             'Flap hinge pin','Flap actuator shoe','Flap shoe race','Rear separator stop',
             'Flap anchor seat','Flap pivot ring','Flap bearing land','Flap pivot socket')
ROD=('Flap rod eye','Flap linkage','Flap rod ferrule','Flap turnbuckle','Flap lock collar')


def rotation(axis,angle):
    x,y,z=axis
    w=np.array([[0.,-z,y],[z,0.,-x],[-y,x,0.]])
    return np.eye(3)+math.sin(angle)*w+(1-math.cos(angle))*w@w


def hinge_transform(point,axis,angle,travel=None):
    R=rotation(axis,angle)
    d=point-R@point
    if travel is not None:d+=travel
    return R,d


def fore(car,side):
    # A connector through the middle element intentionally leaves only
    # the upper blade free on the W17 and AMR26. The other nine models
    # move as primary pairs, with a stationary outboard shoulder.
    if car.id=='mercedes':
        from track_w17_wing import _datum,_root
        x,w,y,_,f=_datum(car,127.5)
        return 127.5,656.,np.array([x+.737*w,y+(_root(127.5)+.38)*f,0.]),np.array([0.,0.,1.])
    from track_foreplane import _dimensions,_rise,_SECTIONS
    j=2 if car.id in UPPER_ONLY else 1
    shape=_SECTIONS[car.id]
    def pin(z):
        x,w,y,h=_dimensions(car,j,z)
        return np.array([x+w*.091,y+h*_rise(j,.091),z])
    lo,hi=shape.centre,shape.outer
    outer=pin(side*hi)
    axis=unit(side*(outer-pin(side*lo))) if lo else np.array([0.,0.,1.])
    return lo,hi,outer,axis


class Rig:
    def __init__(self,car,parts,stats):
        key=datum(car)
        self.car=car
        self.forward=2.1 if car.id=='mercedes' else 3.35
        self.aft=8.
        first,last=[Skin(next(p for p in parts if p.name==name)) for name in TAILPLANE[1:]]
        self.rear=joint(car.id,key[1],TAIL[car.id],first,last,HINGE)
        self.front={s:fore(car,s) for s in (-1,1)}
        self.group=[]
        for p,st in zip(parts,stats):
            pos=(st[3]+st[4])*.5
            x,y,z=pos
            if p.group==2:
                if p.name in REAR_MOVING or p.name.startswith('Flap clevis '):code='R'
                elif p.name.startswith(('Rocker arm','Rocker knee','Rocker bushing')):code='K'
                elif p.name in ROD:code='D'
                else:code=''
            elif p.group==1:
                side=1 if z>=0 else -1
                lo,hi,org,vec=self.front[side]
                code=''
                active=lo<=abs(z)<hi
                if p.name in BLADE[1:]:
                    if active and (p.name==BLADE[2] or car.id not in UPPER_ONLY):
                        code='L' if side>0 else 'F'
                elif p.name in ('Setup collar','Setup clevis','Flap setting screw'):
                    code='L' if side>0 else 'F'
                elif active and p.name in FRONT_MOVING:code='L' if side>0 else 'F'
                elif p.name in PINNED+('Front wing hinge pin','Front hinge thrust washer'):
                    # Classify each hanging bracket against its own
                    # local chord. A swept wing is not straight at the
                    # inboard end. Secondary hinge pins travel with the
                    # pair but the primary pivot stays on the mainplane.
                    if car.id not in UPPER_ONLY:
                        from track_foreplane import _dimensions
                        centre=.5*sum(_dimensions(car,j,z)[0] for j in (1,2))
                        if lo-1.<=abs(z)<hi+1. and x>centre:
                            code='L' if side>0 else 'F'
            else:code=''
            self.group.append(code)

    def pose(self,a,b):
        poses={'':(np.eye(3),np.zeros(3))}
        for code,s in (('F',-1),('L',1)):
            _,_,o,axis=self.front[s]
            poses[code]=hinge_transform(o,axis,math.radians(-a))
        theta=math.radians(-b)
        k,d=self.rear.angles(theta)
        _,_,toe=self.rear.solve(theta)
        z=(0.,0.,1.)
        poses['R']=hinge_transform(np.r_[self.rear.centre,0.],z,theta)
        poses['K']=hinge_transform(np.r_[self.rear.root,0.],z,k)
        poses['D']=hinge_transform(np.r_[self.rear.toe,0.],z,d,np.r_[toe-self.rear.toe,0.])
        return poses

    def apply(self,vertices,faces,ids,a,b):
        poses=self.pose(a,b)
        out=vertices.copy()
        groups=np.array(self.group)[ids]
        for g,(r,t) in poses.items():
            if not g:continue
            v=np.unique(faces[groups==g])
            out[v]=out[v]@r.T+t
        return out
