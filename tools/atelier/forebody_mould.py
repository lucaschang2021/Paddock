"""Full forebody update. All lengths in model mm, height is the middle coordinate."""
import os
from contextlib import contextmanager
from contextvars import ContextVar
import numpy as np
from track_nose_volume import halfplanes
from track_root import _spline_lift

def cubic_station(q):
    return (np.roll(q,1,axis=0)+4*q+np.roll(q,-1,axis=0))/6.


def die(p):
    """Blend toward the support function of a relieved oval, holding upper/lower heights."""
    sample=cubic_station(p)
    lo,hi=sample[:,1].min(),sample[:,1].max()
    depth=hi-lo
    half=sample[:,2].max()
    mid=lo+.4*depth
    ns,inverse=halfplanes(len(p))
    y=np.where(ns[:,1]>0.,hi-mid,mid-lo)
    r=min(.4*depth*.83,26.)
    h=r+np.linalg.norm(ns*(np.column_stack([np.full(len(p),half),y])-r),ord=2.5,axis=1)
    z,u=np.einsum('kij,kj->ki',inverse,np.column_stack((np.roll(h,1),h))).T
    m=(len(p)//2-np.arange(len(p)))%len(p)
    z=(z-z[m])*.5
    u=(u+u[m])*.5
    z*=half/cubic_station(z).max()
    u=lo+(u-cubic_station(u).min())*depth/np.ptp(cubic_station(u))
    return np.column_stack((u,z))


def alpine_tip(stock):
    """Roll off the front 10 mm; fill out the load-bearing section behind it."""
    assert stock.shape[1:]==(32,3) and abs(stock[0,0,0]+2920.5)<1.e-3
    q=stock.copy()
    _spline_lift(q,[0.,-9.,3.6,.25])
    _spline_lift(q,[0.,4.,.3],lower=True)
    for j,(amount,shoulder) in enumerate(zip((.68*.70,.98,.58,.24),(-6.,.6,.5,0.)),1):
        p=q[j]
        p[:,1:]+=.48*amount*(die(p)-p[:,1:])
        p[:,2]*=1.+shoulder/p[:,2].max()
    _spline_lift(q,[0.,1.02,4.44,3.65,-4.55])
    _spline_lift(q,[0.,-3.8,1.205,1.16,-4.753],lower=True)
    # Normalise by the symmetric periodic cubic, not the control polygon.
    a=np.arange(32)*np.pi/16
    scale=3./(2.+np.cos(np.pi/16))
    q[0,:,1]=171.+4.5*scale*np.sin(a)
    q[0,:,2]=18.*scale*np.cos(a)
    q[:4,:,0]+=np.array([10.,10.,7.8,1.9])[:,None]
    assert np.array_equal(q[5:],stock[5:])
    return q

# Stations for the keel, deck, and section half breadth. The foremost
# three rows run XF-818/-547/-292. XF is not common to all cars.
# An A526 starts with the signed-off shorter cap and its original seat offset.
# The forward stations are free heights; the shoulder behind the axle
# interpolates between the rising crash box and the cockpit forward face.
MOULDS={
'mercedes':(
    (190,220,233,273,252,248,244,242,239,243),
    (390,460,523.7,606.8,626,643,648,651,659,680),
    (115,125,147,170,201,220,236,248,258,268), 62,61),
'ferrari':(
    (197,230,241,270,272,257,247,245,242,244),
    (395,476,550,598,641,662,667,667,669,679),
    (116,123,140,167,202,220,237,247,257,266), 68,60),
'mclaren':(
    (225,256,252,275,260,256,252,247,243,242),
    (448,503,573,625,645,661,667,667,669,678),
    (116,125,147,178,202,222,239,249,260,270), 72,67),
'redbull':(
    (195,228,241,273,256,251,247,243,240,244),
    (418,482,555,602,632,655,659,659,664,679),
    (115,123,138,158,195,219,236,246,256,266), 60,59),
'aston_martin':(
    (217,240,247,277,264,258,251,247,243,243),
    (433,512,561,618,647,657,661,662,666,679),
    (119,124,137,162,190,217,234,246,257,267), 69,62),
'alpine':(
    (191,225,234,273,250,246,242,240,238,244),
    (345,433,501.7,628.6,637,641,640,649,659,681),
    (114,125,147,169,198,219,236,247,258,267), 61,59),
'williams':(
    (193,223,240,273,253,250,245,242,240,243),
    (389,472,549,602,633,652,657,658,663,680),
    (116,124,142,168,205,225,242,250,259,268), 63,60),
'rb':(
    (199,233,241,273,258,254,248,246,241,243),
    (400,488,565,609,643,673,677,676,674,679),
    (114,124,137,164,200,224,241,251,259,268), 60,57),
'haas':(
    (193,225,240,273,255,250,246,243,240,243),
    (401,479,553,598,634,660,665,665,666,679),
    (115,125,138,164,202,223,237,248,258,267), 66,62),
'audi':(
    (196,234,242,273,253,248,245,243,241,243),
    (416,504,572,611,641,666,671,670,670,679),
    (115,125,139,163,195,217,235,247,258,268), 60,57),
'cadillac':(
    (192,230,238,273,254,251,247,245,242,244),
    (412,500,560,607,638,665,669,668,670,679),
    (116,125,139,168,205,225,240,251,260,268), 62,59),
}


# Fine return of the cap (bottom and top displacement in mm), then
# shoulder roundness. Keep the undercut separate from the upper radius.
RETURN={
    'mercedes':       (-5.,6.,0.86),
    'ferrari':        (0.,3.,0.73),
    'mclaren':        (0.,5.,0.78),
    'redbull':        (-1.,6.,0.62),
    'aston_martin':   (-5.,0.,0.88),
    'alpine':         (0.,-4.,1),
    'williams':       (0.,4.,0.76),
    'rb':             (-18.,3.,0.76),
    'haas':           (0.,3.,0.65),
    'audi':           (0.,4.,0.8),
    'cadillac':       (-1.,6.,0.74),
}


def arc(s,z,a,b,r,d,front):
    """32-pole periodic section. The extra poles beside each long
    span keep a minimum bend through both upper shoulder and keel."""
    mid=(a+b)*.5
    limit=(b-a)*.5
    out=s.copy()
    theta=np.deg2rad(np.linspace(-1.,91.,5))
    bulge,span,wall,edge=(.983,.50,.23,.26) if front else (.972,.62,.32,.48)
    corner=1.-bulge*np.stack((np.sin(theta),np.cos(theta)),axis=1)
    for sign,R in [(1,r),(-1,d)]:
        pts=np.zeros((9,2))
        pts[0]=0.,z+.16
        pts[1]=span*(limit-R),z-wall
        pts[2:7]=[limit,z]-R*corner
        pts[7]=limit-edge,span*(z-R)
        pts[8]=limit+.24,0.
        for j in range(9):
            i=(j*sign)%32
            out[i,1:]=mid+sign*pts[j,0],pts[j,1]
            out[(16-i)%32,1:]=out[i,1],-pts[j,1]
    return out


def blend_ring(car,s,a,b,w,ru,rd,n):
    relief=RETURN[car.id][2]
    old=cubic_station(s)
    scaled=s.copy()
    scaled[:,1]=a+(s[:,1]-old[:,1].min())*((b-a)/np.ptp(old[:,1]))
    scaled[:,2]*=w/old[:,2].max()
    # More radius below the shoulder on the way to the smaller leading section.
    extra=relief*(1.,1.,.22,0.)[n] if n<4 else 0.
    r=min(ru+27*extra,.4*(b-a),.80*w)
    d=min(rd+57*extra,.40*(b-a),.81*w)
    fan=arc(s,w,a,b,r,d,n<3)
    transition=(.28,.64,.94,1.)[n] if n<4 else 1.
    return scaled+(fan-scaled)*transition


def sculpt(car,original):
    rows=original.copy()
    keel,top,width,ru,rd=MOULDS[car.id]
    axle=np.argmin(abs(rows[:,0,0]-car.front))
    assert rows[axle,0,0]==car.front
    lead=rows[axle-4]
    a,b=RETURN[car.id][:2]
    low,high=np.min(cubic_station(lead)[:,1]),np.max(cubic_station(lead)[:,1])
    lead[:,1]+=a+(lead[:,1]-low)*((b-a)/(high-low))
    for n,(bottom,crown,w) in enumerate(zip(keel,top,width,strict=True)):
        k=axle-3+n
        rows[k]=blend_ring(car,rows[k],bottom,crown,w,ru,rd,n)
    assert np.array_equal(rows[:,:,0],original[:,:,0])
    from forebody_correction import crown
    return crown(car,rows)

# Archive remains callable for the previous measurements and linked scenes.
_override=ContextVar('forebody_edition',default=None)

def selected():
    from edition import TRACK
    default='equipped' if TRACK else 'archive'
    flag=_override.get() or os.environ.get('ATELIER_FOREBODY',default)
    if flag not in ('archive','detail','volume','equipped'):
        raise ValueError('Unknown forebody edition '+repr(flag))
    return flag

def edition():
    mode=selected()
    return 'volume' if mode=='equipped' else mode

def inspection_edition():
    return 'equipped' if selected()=='equipped' else 'volume'

@contextmanager
def use(flag):
    token=_override.set(flag)
    try:
        yield
    finally:
        _override.reset(token)

def skin(car,net):
    variant=edition()
    if variant=='archive':return net
    if car.id=='alpine':net=alpine_tip(net)
    return sculpt(car,net) if variant=='volume' else net

def pylon(car,values):
    if car.id!='alpine' or edition()=='archive':return values
    if len(values)==7:return (values[0]+10.15,*values[1:])
    assert len(values)==9
    return tuple(np.array(values)+(0.,0.,0.,0.,.8,-.75,.8,.2,0.))

def install(car,parts):
    if edition()!='volume':return
    from forebody_lower import fit
    from forebody_halo import refine
    fit(car,parts)
    refine(car,parts)
    from forebody_apron import form as lower_return
    lower_return(car,parts)
