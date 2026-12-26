"""Lower returns, aft lands and outboard signals on the circuit rear wing.

Only the endplate's last chord, its three captive screws and its signal
move. Preserve the lateral fold, active foil seats and original leading
edge. The first seven entries are the coordinates of cubic control rings,
not surface samples. X points rearward and Y is height in millimetres.
"""
import numpy as np

from track_setup import PROFILES
from track_aperture import rear_height

# Controls at the foot, two fillet rows, the blend into the wider
# section (414, 468, 585, 686), and the straight lamp land.
AFT = {
    'mercedes':     (2304,2330,2339,2355,2380,2429,2460,2467),
    'ferrari':      (2340,2357,2366,2380,2407,2449,2469,2476),
    'mclaren':      (2373,2396,2401,2406,2419,2456,2481,2490),
    'redbull':      (2324,2345,2355,2366,2385,2425,2456,2478),
    'aston_martin': (2209,2221,2233,2263,2329,2409,2441,2449),
    'alpine':       (2344,2368,2376,2385,2414,2456,2476,2481),
    'williams':     (2248,2265,2272,2284,2303,2352,2406,2441),
    'rb':           (2342,2368,2375,2398,2429,2465,2489,2491),
    'haas':         (2313,2325,2335,2354,2374,2403,2444,2468),
    'audi':         (2298,2324,2330,2338,2361,2404,2442,2458),
    'cadillac':     (2308,2322,2338,2379,2398,2425,2462,2481),
}
RETURN = {
    'mercedes':(25.,13.5), 'ferrari':(18.,10.), 'redbull':(15.,8.75),
    'mclaren':(14.,0.), 'aston_martin':(15.,0.), 'alpine':(27.,32.5),
    'williams':(12.,3.), 'rb':(21.,3.), 'haas':(14.,0.),
    'audi':(13.,0.), 'cadillac':(21.,8.),
}
WALL = 'Rear endplate'
PINS = 'Endplate fastener'
SEAT = 'Rear lamp bezel'
SIGNAL = 'Rear endplate LED'
EXPECTED = {WALL: 2, PINS: 6, SEAT: 2, SIGNAL: 2}


def form(pieces, car):
    profile = PROFILES[car.id]
    *foot, land = AFT[car.id]
    delta = land - profile.wing[1]
    radius, drop = RETURN[car.id]
    top = rear_height(profile)
    base = min(777., max(742., top-max(161., drop+145.)))
    seen = dict.fromkeys(EXPECTED, 0)
    for p in pieces:
        if p.group != 2 or p.name not in EXPECTED:
            continue
        seen[p.name] += 1
        if p.name == PINS:
            a, b, r, r2, n = p.data
            offset = [delta, -drop*(1. if a[1]>top-40. else .45 if a[1]>top-88. else 0.), 0.]
            p.data = (a+offset, b+offset, r, r2, n)
            continue
        src, steps, around = p.data
        poles = src.copy()
        if p.name == WALL:
            # The lamp land stays straight below a team-specific top return.
            ends = foot+[land-.45, land, land, land-.085*radius, land-.36*radius, land-radius]
            for ring, x in zip(poles, ends, strict=True):
                lo = ring[:,0].min()
                ring[:,0] = lo+(ring[:,0]-lo)*(x-lo)/(ring[:,0].max()-lo)
            if drop:
                # Keep the cap coplanar for an exact, closed STEP shell.
                run = (poles[:,:,0] - poles[:,:,0].min(1)[:,None]) / np.ptp(poles[:,:,0],axis=1)[:,None]
                span = np.clip((poles[:,:,1]-top+108.)/108., 0., 1.)
                poles[:,:,1] -= drop*span*run
        else:
            poles[:,:,0] += delta
            poles[:,:,1] += base-(top-155.)
        p.data = (poles, steps, around)
    if seen != EXPECTED:
        raise ValueError((car.code, seen))
