"""Rigid two-link rear wing actuator and its seats, in source millimetres.

The Bahrain profile and front three-quarter views constrain the type and
rake of the control arm. Pin diameters, internal joints and the stroke
in the display rig are inferred. No hydraulic pressure or telemetry data.
"""
from dataclasses import dataclass
import math
import numpy as np

from geometry import Piece, basis, unit
from track_hardware import turned


# Toe setback on the flap, knee setback relative to shoe, knee lift,
# arch rise, twin rib half-depth, cheek spacing and material. One drive.
BACK={
    'mercedes':    (23.,21., -9., 3.,3.06,5.31,0),
    'ferrari':     (25.,26.,-21., 9.,4.52,5.65,0),
    'mclaren':     (23.,38.,-18.,18.,6.17,6.14,0),
    'redbull':     (20.,22., -8., 4.,3.95,5.48,7),
    'aston_martin':(28.,12.,-24., 4.,4.65,5.41,6),
    'alpine':      (20.,14.,-32., 5.,4.95,6.53,0),
    'williams':    (24.,33.,-19., 7.,3.89,5.91,7),
    'rb':          (25.,11.,-42.,32.,6.15,5.73,0),
    'haas':        (22.,31.,-27.,10.,4.56,5.18,6),
    'audi':        (26.,22.,-14., 5.,4.11,5.36,0),
    'cadillac':    (23.,23.,-23., 6.,4.67,5.33,0),
}


@dataclass(frozen=True)
class Joint:
    root: tuple
    knee: tuple
    toe: tuple
    centre: tuple

    def solve(self,radians):
        """Rotate the moving pair, preserving the exact two rod lengths."""
        r,k,t,h=[np.array(p) for p in (self.root,self.knee,self.toe,self.centre)]
        u,v=np.linalg.norm(k-r),np.linalg.norm(t-k)
        c,s=math.cos(radians),math.sin(radians)
        end=h+np.array([[c,-s],[s,c]])@(t-h)
        d=np.linalg.norm(end-r)
        if not abs(u-v)<d<u+v:raise ValueError('Rear linkage over centre')
        tangent=(end-r)/d
        normal=np.array([-tangent[1],tangent[0]])
        along=(u*u-v*v+d*d)/(2*d)
        mid=r+tangent*along+normal*math.sqrt(u*u-along**2)
        return r,mid,end

    def angles(self,theta):
        a,b,c=self.solve(theta)
        def change(u,v):
            return math.atan2(u[0]*v[1]-u[1]*v[0],u@v)
        return change(np.subtract(self.knee,self.root),b-a),change(np.subtract(self.knee,self.toe),b-c)


def joint(team,top,t,first,last,hinge):
    start,end,rise,depth,rounding=t.hood
    dx,reach,lift,*_=BACK[team]
    x=first.at(0.)[:,0].max()-dx
    y=first.point(x,0.)+11.95
    root=(end-14.,top+rise-.475*depth)
    cut=last.at(hinge)
    u=cut[:,0].min()+.36*np.ptp(cut[:,0])
    v=.5*(last.point(u,hinge)+last.point(u,hinge,False))
    return Joint(root,(x-reach,root[1]+lift),(x,y),(u,v))


def sleeve(a,name,mat,centre,axis,r0,r1,half,n=14):
    """A tube with an actual through bore and rolled edges."""
    u,v=basis(unit(np.array(axis,float)))
    phi=np.arange(n)[:,None]*(math.tau/n)
    ring=(np.cos(phi)*u+np.sin(phi)*v)/(2./3.+math.cos(math.tau/n)/3.)
    roll=min(half*.23,(r1-r0)*.29,.51)
    sections=((-half+roll,r1),(half-roll,r1),(half,r1-roll*.22),
              (half,r0+roll),(half-roll,r0),(-half+roll,r0),
              (-half,r0+roll),(-half,r1-roll*.22))
    rows=[np.array(centre)+s*unit(np.array(axis,float))+r*ring for s,r in sections]
    a.pieces.append(Piece(name,a.group,mat,'periodic',(np.array(rows),2,1)))


def transverse(a,name,mid,length,radius):
    x,y=mid
    a.rod(name+' spindle',7,(x,y,-length),(x,y,length),radius,n=14)
    for s in (-1.,1.):
        outer=np.array([x,y,s*length])
        turned(a,name+' keeper',6,outer,(0.,0.,s),
            [(-.9,radius*.92),(-.64,radius*1.28),(-.44,radius*1.39),
             (.31,radius*1.36),(.66,radius*1.19),(.75,radius*.75),
             (.57,radius*.52),(.23,radius*.51)],12,1)
        a.rod(name+' drive',8,outer+np.array([0.,0.,s*.14]),
              outer+np.array([0.,0.,s*.48]),radius*.46,n=6)


def drive(a,team,mech,first):
    """Upper twin ribs, hollow elbow and fitted two-ended pushrod."""
    r,k,c=[np.array(p) for p in (mech.root,mech.knee,mech.toe)]
    _,_,_,rise,gauge,z,material=BACK[team]
    width=1.43 if team in ('mercedes','aston_martin') else 1.69
    transverse(a,'Control bridge',r,17.84,4.42)
    transverse(a,'Rocker knee',k,z+width+.58,3.32)
    transverse(a,'Flap clevis',c,z+width+.59,3.74)
    for s in (-1.,1.):
        # Keep the arms outboard of the link. The upper arch of the
        # VCARB and bow of the McLaren clear their respective fairings.
        rows=[]
        for t in (0.,.04,.105,.26,.49,.69,.84,.922,.968,1.):
            v=r*(1.-t)+t*k
            arch=4.*t*(1.-t)
            rr=rise*arch
            if team=='rb':rr+=9.8*arch*(t-.22)
            if team=='alpine':rr-=13.2*arch*(.81-t)
            y=v[1]+rr
            h=gauge*(1.-.21*arch)+2.13*(abs(t-.5)*2.)**7
            rows.append((v[0],y-h,y+h,width*(1.+.21*(2.*t-1.)**6),s*z))
        a.loft('Rocker arm',material,rows,.52,12,steps=3,around=1)
        sleeve(a,'Rocker bushing',6,(*k,s*z),(0.,0.,1.),3.28,5.75,width+.17)
        # Both feet straddle a central eye. The base follows flap rake.
        x,y=c
        h=first.point(x,s*z)
        a.loft('Flap actuator shoe',0,[
            (h-4.,x-12.3,x+10.9,2.69,s*z),
            (h+.92,x-12.1,x+10.4,2.57,s*z),
            (h+3.5,x-9.9,x+8.7,2.05,s*z),
            (y-2.,x-6.7,x+6.9,1.70,s*z),
            (y+3.,x-6.25,x+6.27,1.68,s*z),
            (y+5.64,x-2.24,x+2.24,1.4,s*z)],.59,14,axis=1,steps=3,around=1)
        sleeve(a,'Flap shoe race',7,(x,y,s*z),(0.,0.,1.),3.69,5.71,1.85)
    chord=np.r_[k-c,0.]
    d=np.linalg.norm(chord)
    axis=chord/d
    top=np.r_[k,0.]
    toe=np.r_[c,0.]
    for pt,rr in ((top,3.28),(toe,3.7)):
        sleeve(a,'Flap rod eye',6,pt,(0.,0.,1.),rr,6.31,2.91)
    a.rod('Flap linkage',7,toe+axis*5.,top-axis*5.,2.79,2.65,n=12)
    for base,u in ((toe,axis),(top,-axis)):
        turned(a,'Flap rod ferrule',6,base,u,[(4.5,3.35),(6.,4.31),(8.8,4.02),
            (10.1,3.93),(11.4,3.26),(13.4,3.09),(14.1,2.78)],12)
    # Locknut and a visible witness groove at the threaded end.
    a.rod('Flap turnbuckle',6,toe+axis*14.3,toe+axis*19.9,4.37,n=6)
    sleeve(a,'Flap lock collar',0,toe+axis*21.6,axis,2.68,3.59,.95,12)


def hinge(a,centre,z,s):
    x,y=centre
    sleeve(a,'Flap journal seal',0,(x,y,z*s),(0.,0.,1.),5.04,7.64,.68)
    turned(a,'Wing pivot recess',7,np.array([x,y,575.3*s]),(0.,0.,s),
        [(-1.2,6.83),(-.7,8.05),(.15,8.15),(.86,7.38),(1.,5.4),
         (.5,4.92),(.16,4.15)],16)
    a.rod('Wing pivot key',8,(x,y,s*575.24),(x,y,s*576.06),3.85,n=6)
