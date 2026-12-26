"""Front access hardware in the original panel coordinate system.

Only RB22 has a positively identified exposed port in these six study
photographs. On the other five clear decks a matching finish is inferred
for the closure. No change to the tub, its bulkhead joint, or the aft stud.
"""
import math

import numpy as np

from geometry import Piece, axial, periodic, unit
from track_hardware import turned


CAPPED=frozenset(('rb','williams','cadillac','audi','ferrari'))
EXPOSED='redbull'
STATION=194.25                   # millimetres aft of the RB22 nose tip
LATERAL=-15.                      # two photographs show it offset from the logo
LID=(143.,283.,54.,10.)          # fore, aft, half breadth, corner radius


def _deck(body,positions):
    """Interpolate the local crown above (x,z) in native millimetres.

    The leading loft has planar transverse sections and monotonically
    increasing x. Limit evaluation to the moving patch surrounding the
    service lid. The transverse derivative gives the exact crown tangent
    before the final interpolation.
    """
    poles=body.data[0]
    longitudinal,dx=axial(len(poles),48)
    circumferential,dq=periodic(poles.shape[1],10)
    x=longitudinal@poles[:,0,0]
    if np.ptp(poles[:8,:,0],axis=1).max()>.00001:
        raise ValueError('Access lid needs a new section chart')
    take=(x>=min(positions[:,0])-25.)&(x<=max(positions[:,0])+25.)
    x=x[take]
    if len(x)<2 or not np.all(np.diff(x)>0.):
        raise ValueError('Access lid outside the nose chart')
    rows=poles.reshape(len(poles),-1)
    def net(values):
        return (values[take]@rows).reshape(len(x),poles.shape[1],3)
    patch=net(longitudinal)
    points=circumferential@patch
    normals=unit(np.cross(dq@patch,circumferential@net(dx)))
    if normals[0,points.shape[1]//4,1]<0.:normals=-normals
    top=slice(points.shape[1]//2,0,-1)
    def read(x0,z0):
        i=int(np.searchsorted(x,x0))-1
        if i<0 or i+1>=len(x):raise ValueError('Fore station not on nose')
        t=(x0-x[i])/(x[i+1]-x[i])
        line=(1.-t)*points[i,top]+t*points[i+1,top]
        n=(1.-t)*normals[i,top]+t*normals[i+1,top]
        zs=line[:,2]
        if not zs[0]<z0<zs[-1]:raise ValueError('Lid wraps over shoulder')
        return [x0,np.interp(z0,zs,line[:,1]),z0],unit(np.array([
            np.interp(z0,zs,col) for col in n.T]))
    coords,out=zip(*(read(x0,z0) for x0,z0 in positions))
    return np.array(coords),np.array(out)


def _seal(a,shell,start):
    """Continuous rolled seal. Keep the perimeter off the sponsor ink."""
    x0,x1,b,r=LID
    # Each straight has intermediate stations so it follows the compound
    # crown. A periodic tensor surface leaves no cap or join at the corners.
    corners=[(x1-r,b-r),(x0+r,b-r),(x0+r,-b+r),(x1-r,-b+r)]
    plan=[]
    for i,corner in enumerate(corners):
        t=(i+np.linspace(0.,1.,6))*math.pi/2.
        pts=np.array(corner)+r*np.column_stack((np.cos(t),np.sin(t)))
        plan.extend(pts)
        nxt=np.asarray(corners[(i+1)%4])+r*np.array([math.cos(t[-1]),math.sin(t[-1])])
        plan.extend(np.linspace(pts[-1],nxt,10)[1:-1])
    centre,up=_deck(shell,np.array(plan)+[start,0.])
    tangent=unit(np.roll(centre,-1,axis=0)-np.roll(centre,1,axis=0))
    cross=unit(np.cross(tangent,up))
    # Interpolate control points through the actual measured perimeter.
    n=len(centre)
    weights,_=periodic(n,1)
    radial=np.arange(10)[None,:,None]*math.tau/10.
    loft=(centre[:,None]+up[:,None]*(.96*np.cos(radial)-.46)+
          cross[:,None]*(.47*np.sin(radial)))
    net=np.linalg.solve(weights,loft.reshape(n,-1)).reshape(n,-1,3)
    a.pieces.append(Piece('Nose access lid seal',a.group,0,'periodic',(net,3,1)))


def fitting(a,car,shell,start,seat,out,*,prior_nose=False,prior_root=False):
    """Build the first adjuster below its own cover or in an open cup."""
    if car.id==EXPOSED:
        # Register the exposed fastener to both of the photographed ovals
        # again, as a pair, after the steeper return on the RB22.
        x,z=STATION,LATERAL
        if not (prior_root or prior_nose):
            x-=1.
            z-=2.
        heads,normals=_deck(shell,np.array([[start+x,z]]))
        p,n=heads[0],normals[0]
        # A countersunk face slips inside the titanium land. Both halves
        # are closed, including the lower seating faces inside the mould.
        turned(a,'Flush adjuster bezel',6,p,n,[
            (-2.4,7.94),(-.41,8.66),(.74,8.68),(1.21,8.34),
            (1.46,7.71),(1.35,7.02),(.91,6.53),(.42,6.31),(.26,6.1)],24)
        # Retain the visible crown. On the new shoulder the shallow
        # back of the cup can lose its seat after rounding to 1/8 mm.
        seat_depth=.48 if prior_nose else (.84 if prior_root else 1.14)
        turned(a,'Flush adjuster socket',8,p,n,[
            (-seat_depth,6.08),(.71,6.13),(.89,5.81),(.62,5.26),(.51,4.82)],16)
        _seal(a,shell,start)
        return
    if car.id not in CAPPED:raise ValueError(car.id)
    # Covered stations retain the previous fastener centre. The fine
    # perimeter land remains exposed. Material 1 continues the same
    # livery projection over the top of the shell-coloured cover.
    turned(a,'Flush adjuster bezel',6,seat,out,[
        (-2.67,7.44),(-.53,8.04),(.21,8.06),(.56,7.87),
        (.64,7.33),(.47,6.91),(.23,6.72)],20)
    # Only extend the underside of the cup. Keep the cap, paint, centre
    # and bezel stationary on both the double mesh and packed grid.
    seat_depth=.46 if prior_root or prior_nose else .90
    turned(a,'Flush adjuster socket',1,seat,out,[
        (-seat_depth,6.74),(.43,6.76),(.74,6.56),(.86,5.95),(.89,5.32)],20)
