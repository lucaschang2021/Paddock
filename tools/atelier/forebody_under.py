"""Small dark housing under the centre of the Halo, dimensions in mm.

Use the released splice as a datum instead of extending the shroud or
modifying the load-bearing shape. The photo reveals a tapered bottom
and a short raked face, not its internal construction or equipment.
"""
from dataclasses import replace
import numpy as np
from geometry import Piece,sample
from forebody_brow import POST,BOW

NAME='Halo underside housing'

# Bottom aft corner, forward reach, rise per mm towards the front,
# slope of rear face, half width, fitting allowance. Origin at the beam.
SADDLE={
    'W17':     (-44.2,-66.1,25.,.255,.27,14.7,.75),
    'SF-26':   (-15.4,-71.1,46.,.190,.34,14.5,.74),
    'MCL40':   ( 13.5,-63.85,57.,.051,.18,14.9,.92),
    'RB22':    ( -5.2,-67.1,35.,.255,.35,15.1,.75),
    'AMR26':   (  2.6,-68.56,67.,.100,.32,14.6,1.43),
    'A526':    ( 10.1,-69.63,44.,.251,.23,14.8,.91),
    'FW48':    ( -2.2,-64.9,56.,.169,.30,14.9,1.2),
    'VCARB-03':(  -.3,-65.9,57.,.068,.26,14.7,.72),
    'VF-26':   (   .5,-68.7,50.,.31,.28,14.8,1.36),
    'R26':     ( 11.1,-69.22,67.,.145,.20,15.,1.12),
    'MAC-26':  (-21.5,-71.1,32.,.267,.31,14.6,.71),
}


def make(code,beam,post):
    assert beam.name==BOW and post.name==POST
    frame=beam.data[0]
    origin=frame[len(frame)//2].mean(0)
    # Evaluate the inner return in the centre plane.
    v=post.data[0]
    path=sample(replace(post,data=(v,32,1)))[0][:,4,:2]-origin[:2]
    path=path[:np.argmax(path[:,0])+1]
    x,y,reach,rise,rake,width,gap=SADDLE[code]
    # Keep the slightly convex floor of the longer covers clear of
    # the post at their forward end.
    taper={'FW48':1.0,'AMR26':2.,'VCARB-03':4.82,'MCL40':3.82,'RB22':.93,'R26':1.45}.get(code,0.)
    poles=[]
    for t,roll in ((reach,.72),(reach-.68,0.),(reach-2.6,0.),
                   (reach*.54,0.),(3.8,0.),(.91,0.),(0.,1.21)):
        at=x-t
        floor=y+rise*t+4.*taper*(t/reach)*(1.-t/reach)
        roof=np.interp(at,path[:,0],path[:,1])-gap
        for _ in range(7):
            rear=at+rake*(roof-floor)
            roof=np.interp(rear,path[:,0],path[:,1])-gap
        assert roof-floor>1.9 and rear<path[-1,0]+.01,(code,roof-floor,at,rear)
        a=floor+roll
        b=roof-roll
        w=width*(1.-.12*(t/reach)**2)-roll
        r=min(.45*(b-a),2.95)
        z=min(r,2.15)
        loop=[((a+b)*.5,w),(b-r,w),(b,w),(b,w-z),(b,0.),
              (b,-w+z),(b,-w),(b-r,-w),((a+b)*.5,-w),
              (a+r,-w),(a,-w),(a,-w+z),(a,0.),(a,w-z),(a,w),(a+r,w)]
        if not roll:
            lift=min(1.67,(b-a)*.18)*(.55+.7*t/reach)
            loop=[(h+lift*(abs(q)/w)**4*max(0.,(2*h-a-b)/(b-a)),q)for h,q in loop]
        poles.append([(at+rake*(h-floor),h,lateral)for h,lateral in loop])
    net=np.array(poles)+origin
    assert np.allclose(net[:,(8-np.arange(16))%16],net*[1.,1.,-1.],atol=1.e-7)
    return Piece(NAME,6,0,'skin',(net,3 if code=='W17' else 2,1))
