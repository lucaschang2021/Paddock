"""Fixed long-lens camera model shared by the survey and Blender.

Millimetres, positive Y up, 768 × 432 reference pixels. Only the measured
points and calibrated lens enter the camera. No photographs are projected.
"""
import math
import numpy as np


def lens(theta):
    al,be,ro,d,scale,x,y=theta
    a,b,r=np.radians([al,be,ro])
    right=np.array([-np.sin(a),0,np.cos(a)])
    back=np.array([-np.cos(a)*np.cos(b),np.sin(b),-np.sin(a)*np.cos(b)])
    down=np.cross(right,back)
    centre=np.array([0.,400.,0.])
    frame=np.array([right*np.cos(r)-down*np.sin(r),right*np.sin(r)+down*np.cos(r)])
    return centre,frame,back,d*1000.,scale,np.array([x,y])


def project(theta,p):
    centre,frame,back,d,scale,c=lens(theta)
    return (p-centre)@frame.T*scale/(1-((p-centre)@back[:,None])/d)+c


# Illustration poses. Angles are estimated from the reference photographs,
# not measured telemetry. A parked car and every CAD export always use zero.
# The wide front track and short steering lever make Ackermann differences
# visible at 4K even with these modest angles. Refit after the wheel-centre
# correction. Keep straight wheels for Aston and Haas where the inferred
# direction changed or the gain was below the repeatability of the landmarks.
STEER={'ferrari':2.75,'mclaren':4.,'redbull':-2.5,'aston_martin':0.,
       'williams':5.75,'rb':-3.,'haas':0.,'audi':4.75,'cadillac':4.}


def steered(car,side,degrees=None):
    import math
    if degrees is None:degrees=STEER.get(car.id,0.)
    # The approximate kingpin passes through the upright at hub height.
    # Inboard flange at its bead-seat datum plus the upright offset.
    from running_gear import AXLES
    from track_wheels import seats
    pivot=np.array([car.front,353.,side*(AXLES[0][1]+seats(0)[0]+24.)])
    t=math.tan(math.radians(degrees))
    a=math.atan2(t,1.-t*pivot[2]/car.wheelbase)
    s,c=math.sin(a),math.cos(a)
    return pivot,np.array([[c,0,s],[0,1,0],[-s,0,c]]),a


def steering_metrics(car,case,tyres,degrees=None):
    observed=np.array(case['tyres'][:2],float)
    def errors(deg):
        edges=[]
        for side,p in zip((-1,1),tyres):
            pivot,rot,_=steered(car,side,deg)
            uv=project(case['lens'],(p-pivot)@rot.T+pivot)
            edges.append(np.r_[uv.min(axis=0),uv.max(axis=0)])
        return float(np.nanmean(abs(np.array(edges)-observed)))
    return errors(0.),errors(degrees)



def side_lens(car,item):
    rear,front=(np.array(item[k],float) for k in ('rear','front'))
    a,b=item['azimuth'],item['elevation']
    back=np.array([-math.sin(a)*math.cos(b),math.sin(b),-math.cos(a)*math.cos(b)])
    right=np.array([-math.cos(a),0.,math.sin(a)])
    frame=np.stack((right,np.cross(right,back)))
    centres=np.array([[1745.,355.,-932.],[car.front,353.,-930.]])
    delta=frame@(centres[1]-centres[0])
    target=front-rear
    rho=math.atan2(target[1],target[0])-math.atan2(delta[1],delta[0])
    roll=np.array([[math.cos(rho),-math.sin(rho)],[math.sin(rho),math.cos(rho)]])
    k=np.linalg.norm(target)/np.linalg.norm(delta)
    uv=roll@frame*k
    origin=rear-uv@centres[0]
    assert np.allclose(centres@uv.T+origin,[rear,front],atol=.001)
    return uv,origin,back,k
