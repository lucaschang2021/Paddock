"""Small, scale-aware hardware shared by the unpainted and circuit editions.

Positive height follows the local surface normal. Turned profiles include
the shoulder return and seat. No depth bias or overlaid black lines.
"""
import math
import numpy as np

from geometry import basis, sample, unit


def turned(a,name,metal,p,out,axes,count=14,steps=2,around=1):
    n=unit(np.asarray(out,float))
    u,v=basis(n)
    q=np.arange(count)[:,None]*math.tau/count
    ring=(u*np.cos(q)+v*np.sin(q))/(2/3+math.cos(math.tau/count)/3.)
    rows=[p+h*n+r*ring for h,r in axes]
    a.skin(name,metal,rows,steps,around)


def latch(a,label,center,normal,radius=8.,phase=.25):
    """Flush quarter-turn recessed head with two radiused metal lands."""
    s=radius/8.
    n=unit(normal)
    def profile(name,material,pts):
        turned(a,label+' '+name,material,center,n,[(s*d,s*r) for d,r in pts],18)
    profile('cup',0,[(-2.1,6.9),(-.7,7.93),(.24,8.16),(.73,7.75),
                     (.95,6.81),(.96,6.24),(.84,5.77),(.14,5.44),(.08,5.12)])
    profile('retaining ring',6,[(.15,5.41),(.63,5.24),(.84,4.72),
                                (.78,4.34),(.29,4.12),(.24,4.02)])
    # Two opposing D sections give a true open screwdriver slot. Each
    # cap closes in its own plane; the slot bottom is the darker seat.
    u,v=basis(n)
    u,v=u*math.cos(phase)+v*math.sin(phase),v*math.cos(phase)-u*math.sin(phase)
    phi=np.linspace(.128,math.pi-.128,11)
    outline=np.r_[np.stack((4.*np.cos(phi),4.*np.sin(phi)),axis=-1),
                  [[-3.44,.44],[-1.6,.44],[1.6,.44],[3.44,.44]]]
    for sign in (-1,1):
        ring=sign*(outline[:,0,None]*u+outline[:,1,None]*v)
        a.skin(label+' screw land',7,[center+s*(ring*f+n*z) for f,z in
               ((.97,.12),(1.,.51),(.98,.77),(.917,.84))],steps=2,around=1)


def surface_location(piece,x,column):
    p,n,_=sample(piece)
    col=column%p.shape[1]
    axis=p[:,col,0]
    i=np.flatnonzero((axis[:-1]<=x)&(axis[1:]>x))[0]
    mix=(x-axis[i])/(axis[i+1]-axis[i])
    point=(1.-mix)*p[i,col]+mix*p[i+1,col]
    normal=unit((1.-mix)*n[i,col]+mix*n[i+1,col])
    if np.dot(normal,point-p[i].mean(axis=0))<0:normal*=-1.
    return point,normal


def saddle(a,pylon):
    # Follow the existing pylon as it flares into the wing. Copy control
    # contours (not polygons) and roll just the edge into the carbon.
    poles=pylon.data[0]
    low,high=poles[:,0,1].min(),poles[:,0,1].max()
    span=high-low
    rows=[]
    for f,dx,dz in ((.075,-.9,-.21),(.1,.87,.74),(.123,1.8,1.16),
                    (.154,1.13,1.08),(.169,.66,.79),(.18,-1.2,-.33)):
        y=low+span*f
        col=poles[:,:,1].mean(axis=1)
        j=min(len(col)-2,max(0,np.searchsorted(col,y)-1))
        q=poles[j]+(y-col[j])/max(1.e-6,col[j+1]-col[j])*(poles[j+1]-poles[j])
        q[:,1]=y
        for axis,delta in ((0,dx),(2,dz)):
            q[:,axis]+=(q[:,axis]-q[:,axis].mean())*2.*delta/np.ptp(q[:,axis])
        rows.append(q)
    a.skin('Pylon shoe return',0,rows,steps=2,around=2)


def front(a,c,body,station):
    a.group=0
    # The matched pair sits outside the small sensor pod, ahead of the
    # bulkhead. Do not mirror an arbitrary normal from the opposite side.
    for side in (-1,1):
        p,n=surface_location(body,station-24.,16-7*side)
        latch(a,'Nose quarter turn',p,n,7.6,side*.57)
    for part in list(a.pieces):
        if part.name=='Pitot aerial tip' and part.kind=='rod':
            a.group=0
            start,end=part.data[:2]
            axis=unit(start-end)
            # Counterbore at the free end of each pressure probe. The
            # recessed face is surrounded by a rolled nickel lip.
            turned(a,'Pitot bore rim',7,start,axis,
                   [(-1.45,2.56),(-.34,2.79),(.92,2.79),(1.26,2.46),
                    (1.29,1.98),(1.03,1.68),(-.23,1.67)],14)
            turned(a,'Pitot socket sleeve',6,end,axis,
                   [(-4.27,2.44),(-2.73,3.12),(-.3,3.06),(1.34,2.83)],12)
        if part.group!=1:continue
        a.group=1
        if part.name=='Nose pylon':
            saddle(a,part)
        elif part.name in ('Front wing hinge pin','Upper flap pivot') and part.kind=='rod':
            p,q=part.data[:2]
            center=(p+q)*.5
            turned(a,'Front hinge thrust washer',7,center,q-p,
                   [(-.63,3.8),(-.48,4.66),(.29,4.75),(.61,4.2)],12)
        elif part.name in ('Front flap bracket','Slot gap separator'):
            # Find the eye from the actual spline, clearing the fillet.
            q=sample(part)[0]
            center=q[round(.55*(len(q)-1))].mean(axis=0)
            z=np.array((0.,0.,1.))
            a.rod('Front separator cross pin',6,center-3.35*z,center+3.35*z,2.03,n=10)
            normal=z*np.sign(center[2])
            a.rod('Front separator head',7,center+2.46*normal,center+3.89*normal,2.6,2.,n=10)


def link_fittings(a):
    """Forks around the upright ends. Use the authored axis of each joint."""
    a.group=0
    for part in list(a.pieces):
        if part.name=='Suspension clevis':
            start,end=part.data[:2]
            x,y,z=(start+end)*.5
            s=np.sign(z)
            fore=x<0.
            # Rounded nose at the bearing, broadened root at the upright.
            # Local Z displacement points into the wheel, on both sides.
            route=np.array([(-7.,-8.5),(0.,-12.4),(9.,-8.),(10.,.5),
                (10.,8.),(12.8,16.7),(14.,23.4),(10.4,24.7),(-9.,24.7),
                (-13.,23.6),(-11.2,13.2),(-10.9,4.),(-10.2,-4.4)])
            for side in (-1,1):
                rows=[]
                for h,f in ((5.6,.89),(6.,1.),(9.15,1.),(9.8,.918)):
                    dx=route[:,0]*f
                    dz=(route[:,1]-6.)*f+6.
                    dx-=np.sign(x-(-1645 if fore else 1745))*np.maximum(0.,dz)*.14
                    rows.append(np.column_stack((x+dx,np.full(len(dx),y+side*h),z+s*dz)))
                a.skin('Upright fork cheek',6,rows,steps=2,around=1)
        elif part.name=='Rod end boot':
            start,end=part.data[:2]
            axis=unit(end-start)
            turned(a,'Rod boot retaining band',6,start+axis*5.,axis,
                   [(-2.5,10.),(-1.87,11.34),(-1.,11.55),(1.3,11.6),(2.1,11.17),(2.42,10.)],16)
