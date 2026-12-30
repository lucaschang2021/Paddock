"""Photo-guided return crown, independent of the registered chassis.

Interpolate the offsets of the crest along the shoe's chord. The carbon
laminate is translated along its two faces, rather than extruded or scaled.
The mainplane seat and branded upright are untouched. All units are mm.
"""
import numpy as np
from copy import copy

# From the hand-registered front return rows in forebody_rollmarks.json.
# Five Bernstein ordinates from the leading edge to the aft return.
CROWN={
    'W17': (-21.90, -24.95, -26.03, -25.06, -23.74),
    'SF-26': (23.00, 2.66, -2.77, -6.61, -15.14),
    'MCL40': (-9.38, -29.01, -32.48, -25.86, -17.14),
    'RB22': (-6.04, -10.38, 2.73, 11.95, 11.16),
    'AMR26': (-15.71, -32.71, -31.93, -23.69, -15.14),
    'A526': (-47.40, -45.04, -42.06, -37.73, -33.38),
    'FW48': (-38.00, -38.00, -38.00, -38.00, -38.00),
    'VCARB-03': (-15.24, -37.49, -38.00, -33.40, -25.67),
    'VF-26': (-36.49, -38.00, -38.00, -38.00, -38.00),
    'R26': (-3.44, -28.71, -28.58, -15.42, -3.24),
    'MAC-26': (-3.35, -2.34, 3.95, 9.00, 10.00),
}

def ease(t):
    t=np.clip(t,0.,1.)
    return t*t*(3.-2.*t)

def cubic(t):
    d=1.-t
    return np.stack((d**4,4.*d**3*t,6.*d**2*t*t,4.*d*t**3,t**4),axis=-1)

# Resolve the turn without changing the seam on the closing section.
# The two interior values are fractions of the available local drop.
SHOULDER={'mercedes':(.15,.65),'ferrari':(.08,.58),'mclaren':(.00,.08),
          'aston_martin':(.15,.65),'alpine':(.15,.65),'williams':(.15,.65),
          'rb':(.15,.65),'audi':(.15,.65)}

def recover(curve,k,a,b):
    # Chordwise-normal mean signed rise, applied equally to the two skins.
    paired=(-np.arange(15))%15
    y=curve[:,:,1]
    m=(y+y[:,paired])*.5
    crest=m[k]
    edge=m[-1]
    drop=np.maximum(crest-edge,0.)
    for row,alpha in ((-3,a),(-2,b)):
        centre=crest-alpha*drop
        dz=(centre-m[row])*ease(drop/5.)
        dz=np.clip(dz,75.1-np.minimum(y[row],y[row,paired]),169.9-np.maximum(y[row],y[row,paired]))
        y[row]+=dz
    return curve

def positions(car,part,weights):
    assert part.name=='Outboard tunnel'and part.group==1
    p,steps,around=part.data
    out=p.copy()
    x,y,z=p.transpose(2,0,1)
    # The sections are closed periodic splines. Opposed control points
    # share a translation. Keep a square trailing land at the mounting toe.
    assert p.shape[1]==15
    def average(a):
        return (a+a[:,(-np.arange(15))%15])*.5
    span=average(abs(z))
    t=average((x-x.min(1)[:,None])/np.ptp(x,axis=1)[:,None])
    t=np.clip(t,0.,1.)
    low=np.minimum(y,y[:,(-np.arange(15))%15])
    high=np.maximum(y,y[:,(-np.arange(15))%15])
    location=average(y)
    rise=ease((span-755.)/68.)
    head=np.maximum(location-80.,0.)
    # A monotone soft shoulder limits downward travel where there is
    # almost no air left between the carbon arch and its lower land.
    fitted=cubic(t)@np.asarray(weights)
    scale=head/(head+5.)
    shift=rise*scale*fitted
    shift=np.maximum(shift,-head*(.86 if car.id=='alpine' else .62))
    # At the narrow forward return a small upright is visible in the
    # photographs of these three cars. Keep both faces and the land.
    lip={'mercedes':24.,'ferrari':35.,'audi':32.}.get(car.id,0.)
    shift+=lip*(1.-ease(t/.075))*ease((span-762.)/43.)*(1.-ease((span-843.)/26.))
    if car.id=='mercedes':
        shift[-2]*=.82
    else:
        shift[-2]*=.80
    # Do not warp a closing cap. Both faces stay on its original plane.
    shift[-1]=0.
    q=np.minimum(np.maximum(75.1-low,shift),169.9-high)
    q[-1]=0.
    # Leave inboard transition to the mainplane completely fixed.
    active=ease((span-660.)/36.)
    out[:,:,1]=y+active*q
    if car.id in SHOULDER:recover(out,-4,*SHOULDER[car.id])
    assert np.isfinite(out).all()
    return out

def change(car,p,weights):
    ans=copy(p)
    ans.data=(positions(car,p,weights),*p.data[1:])
    return ans

def part_ids(pieces):
    return [i for i,p in enumerate(pieces)if p.group==1 and p.name=='Outboard tunnel']

def exchange(car,pieces,params):
    seq=list(pieces)
    ids=part_ids(pieces)
    assert len(ids)==2
    for i in ids:seq[i]=change(car,pieces[i],params)
    return seq
