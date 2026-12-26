"""Recessed Track radiator openings. Millimetres, Y up, -X forwards.

The registered photographs constrain each lip, not the hidden heat exchanger.
Side-cheek widths, core depth and the part behind the suspension are estimates.
The last eight control rings of the entry turn from a planar core to the same
24-pole perimeter as the station list provided by the parent sidepod.
"""
import numpy as np

from bodywork import fastening
from geometry import sample


# Lateral bounds, upper and lower Y, then upper and lower X. Triples
# describe the inner, centre and outer stations of each edge. An extended
# lower shelf on the Aston and the swept fascia on the Haas are intentional.
MOUTHS = {
    'mercedes':     ((243,650),(595,596,589),(511,523,521),(-570,-581,-560),(-604,-626,-572)),
    'ferrari':      ((234,618),(614,616,610),(390,413,518),(-666,-645,-544),(-518,-527,-501)),
    'mclaren':      ((245,631),(649,650,627),(470,523,557),(-669,-598,-486),(-605,-512,-477)),
    'redbull':      ((244,545),(600,598,590),(454,507,532),(-674,-653,-516),(-453,-481,-451)),
    'aston_martin': ((269,526),(656,654,652),(565,578,612),(-539,-535,-555),(-648,-693,-670)),
    'alpine':       ((238,504),(607,615,609),(417,438,504),(-742,-766,-690),(-623,-635,-610)),
    'williams':     ((226,553),(598,610,618),(460,469,501),(-704,-684,-640),(-529,-539,-528)),
    'rb':           ((243,649),(617,619,598),(541,555,528),(-742,-670,-477),(-605,-613,-488)),
    'haas':         ((267,599),(634,633,629),(490,502,534),(-769,-665,-552),(-715,-660,-533)),
    'audi':         ((239,357),(589,598,598),(340,347,359),(-639,-643,-661),(-645,-674,-703)),
    'cadillac':     ((233,521),(573,586,597),(505,524,537),(-713,-666,-622),(-632,-663,-597)),
}

# Outer shoulder rounding above and below the return, inboard rounding,
# transverse rake, depth of the core relative to the car datum, core fall.
DETAILS = {
    'mercedes':     (.094,.149,.073,  1,191,38),
    'ferrari':      (.094,.175,.108, 12,185,46),
    'mclaren':      (.180,.168,.085, -3,173,47),
    'redbull':      (.095,.161,.119,  4,169,31),
    'aston_martin': (.135,.190,.068,  8,178,91),
    'alpine':       (.174,.212,.096, -4,205,43),
    'williams':     (.081,.180,.067, 13,182,36),
    'rb':           (.107,.133,.064, -4,196,40),
    'haas':         (.091,.119,.084,  4,173,42),
    'audi':         (.201,.194,.132, 53,168,18),
    'cadillac':     (.188,.167,.087,  1,190,42),
}


def _rail(u,heights):
    a,b,c = heights
    return a+(c-a)*u+4.*(b-(a+c)*.5)*u*(1.-u)


def _entry(car,s,first):
    inner,outer = MOUTHS[car.id][0]
    roof,floor,high,low = MOUTHS[car.id][1:]
    up,dn,r,tilt,depth,fall = DETAILS[car.id]
    # Clocking matches the shoulder supplied by track_sections. The
    # samples around the end turn keep a distinct upper and lower nose.
    uv = np.array([
        (1.,.54),(1.,.82),(1.-.23*up,.99),(1.-up,1.),
        (.75,1.),(.628,1.),(.50,1.),(.37,1.),
        (.23,1.),(r,1.),(.18*r,.997),(0.,.849),
        (0.,.51),(0.,.17),(.18*r,.005),(r,0.),
        (.219,0.),(.36,0.),(.50,0.),(.628,0.),
        (.755,0.),(1.-dn,0.),(1.-.24*dn,.018),(1.,.225)])
    u,v = uv.T
    bottom = _rail(u,floor)
    y = bottom+(_rail(u,roof)-bottom)*v
    x = _rail(u,low)+(_rail(u,high)-_rail(u,low))*v*v*(3.-2.*v)
    z = inner+(outer-inner)*u+(v-.5)*tilt
    if car.id=='redbull':
        # A wider, swept upper return covers the narrow lower shelf.
        z += 54.*u*v
    if car.id=='audi':
        # The red sill returns into the tub. A stronger rake outboard
        # narrows the leg at its foot, visible from the Bahrain bridge.
        z -= (v-.5)*32.*(1.-u)
    edge = np.column_stack((x,y,s*z))
    def offset(dx,dy,dz):
        return np.column_stack((x+dx,y+dy*(2*v-1.),s*(z+dz*(2*u-1.))))
    # A constant-X first ring closes the exchanger bed. The lip is a
    # complete rolled surface with an inset liner and a short return.
    core = edge.copy()
    core[:,0] = car.inlet[0]+depth
    core[:,1] = y.mean()+(y-y.mean())*.69-fall
    core[:,2] = s*(z.mean()+(z-z.mean())*.74+3.7*(2.*u-1.)*(1.-(2.*v-1.)**2))
    base = offset(37.,-2.5,-3.4)
    throat = .57*base+.43*core
    rows = [core,throat,base,offset(4.,0.,0.),offset(-3.,3.6,4.1),
            offset(-2.,8.4,9.2)]
    roll = offset(12.,13.,16.)
    # The outer cheek on the AMR and Alpine is substantial. It should not
    # be part of the clear opening, even at a grazing angle.
    roll[:,2] += s*max(0.,car.inlet[2]-outer-16.)*.27*u**3
    if car.id=='redbull':
        # Long outboard corner above the short, set-back lower lip.
        shoulder = u**3*v**2
        roll[:,2] += s*38.*shoulder
        roll[:,0] += 32.*shoulder
    if car.id=='aston_martin':
        shoulder = u**3*v**2
        roll[:,2] += s*39.*shoulder
        roll[:,0] -= 29.*shoulder
    brow = roll.copy()
    brow[:,0] = np.maximum(x+30.,np.minimum(first[:,0]-25.,.34*x+.66*car.inlet[0]+71.))
    brow[:,1] = roll[:,1]+(first[:,1]-roll[:,1])*.32
    brow[:,2] = roll[:,2]+(first[:,2]-roll[:,2])*(.53+.29*u)
    if car.id=='aston_martin':
        # The roof has to bridge the fall into the shoulder behind the
        # mirror. Keep clearance over the liner as the duct bends down.
        brow[:,1] += v**2*np.maximum(0.,roll[:,1]-brow[:,1]-1.5)
        brow[:,1] += (1.-v)**3*15.
    rows.extend((roll,brow))
    return rows


def _leaves(a,c,s,surface):
    # Real oblique louvers in the shadow of the lip. Use the end ring
    # of the analytic surface to seat each end into the surrounding wall.
    end = surface[0]
    x = end[0,0]
    height = np.ptp(end[:,1])
    edge = np.roll(end,1,axis=0)
    y0,y1 = edge[:,1],end[:,1]
    count = min(15,max(7,int(height/9.)))
    for f in np.linspace(.09,.91,count):
        y = y0.min()+f*height
        use = (y1>y)!=(y0>y)
        z = edge[use,2]+(end[use,2]-edge[use,2])*(y-y0[use])/(y1[use]-y0[use])
        # The VCARB lower edge divides this row into two short spans.
        # Each blade returns into the exchanger bed along its rear edge.
        blade = [(x-13.,y+.8),(x-12.,y+1.6),(x-2.,y-.74),(x+1.8,y-1.32),
                 (x+1.8,y-2.17),(x-3.,y-1.88),(x-12.,y+.32),(x-13.,y+.48)]
        for lo,hi in np.sort(z).reshape(-1,2):
            if hi-lo<15.:
                continue
            rows = [[(px,py,t) for px,py in blade] for t in (lo-5.,hi+5.)]
            a.skin('Radiator lamella',8,rows,steps=1,around=1)


def pod(a,c,s,stations):
    """One Track shell and its recessed hardware. Leave the mirror to bodywork."""
    a.group = 3 if s<0 else 4
    rows = _entry(c,s,np.asarray(stations[0],float))
    rows.extend(stations)
    lining = ((1,8),(3,4)) if c.id=='audi' else ((2,8),(4,0))
    a.skin('Sidepod and radiator throat',2,rows,5,3,lining=lining)
    shell = a.pieces[-1]
    p,n,_ = sample(shell)
    for i,j in ((31,10),(31,14),(31,18),(31,22),(31,26),(36,9),(40,9),(44,10),(48,11)):
        normal = n[i,j]*np.sign(n[i,j,1])
        fastening(a,p[i,j],normal)
    _leaves(a,c,s,p)
    return shell
