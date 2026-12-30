"""Lower front Halo blade, fitted to the current survival cell. Model mm, Y up.

The lower closure is planar and under the deck. The W17 also carries a
lower central arch, with refitted crown vanes and its original aft mounts.
"""
import numpy as np

from geometry import sample, section
from track_setup import PROFILES


# X offsets from the individual cockpit datum. Four windward and three
# driver-side control positions, not measured dimensions. The leading edge
# was read at 3, 5, 7, 11, 14, 16, 20 and 22 pixels above the foot in the
# 1200 px Bahrain side plates. Mirrors hide parts of the inner edge.
CONTROL={
    'mercedes':    (-7.3, -1.2, 66.0, 125.8, 184.4, 181.2, 198.0),
    'ferrari':     ( 5.2, 14.5, 85.8, 134.6, 152.8, 149.3, 170.6),
    'mclaren':     (-7.6,  1.2, 77.9, 126.7, 155.1, 151.7, 157.4),
    'redbull':     (-14.1,-5.9, 59.7, 115.8, 167.7, 164.0, 185.3),
    'aston_martin':(-12.9,-9.2, 47.0, 105.5, 144.1, 138.6, 157.1),
    'alpine':      (-5.3,  8.8, 84.3, 130.0, 150.9, 146.4, 187.6),
    'williams':    (-7.3,  1.1, 68.2, 114.2, 158.7, 155.8, 152.7),
    'rb':          (-9.6, -4.8, 72.7, 134.6, 165.1, 161.0, 150.6),
    'haas':        ( 0.5, 12.6, 75.2, 117.2, 136.4, 131.1, 171.0),
    'audi':        (-7.8,  0.6, 84.6, 127.5, 165.0, 155.0, 151.0),
    'cadillac':    (-2.1,  7.2, 83.6, 140.0, 205.1, 203.0, 192.0),
}


def refine(c, parts):
    """Refit the assembled Halo post in place before wheel installation."""
    shell = next(p for p in parts if p.name == 'Survival cell and nose')
    post = next(p for p in parts if p.name == 'Halo post')
    net, steps, around = post.data
    if net.shape != (14, 16, 3):
        raise ValueError('Expected the dressed Track Halo post')
    profile = PROFILES[c.id]
    foot = profile.cockpit[0]
    base = profile.nose[-1]
    from forebody_correction import contour
    shoe, shoulder, knee, bend, heel, inside, throat = contour(c, CONTROL[c.id])
    body = sample(shell)[0]
    top = body[:, body.shape[1]//4]
    # Some nose profiles turn back at the duct. Only use the rising-X row.
    top = top[np.argmin(top[:, 0]):]

    # The instrument binnacle starts at X=-769. Keep the shoulder clear
    # while returning the hidden end of the blade below the tub.
    tail = min(heel, -794. - foot)
    front, rear = np.interp(foot + np.array([shoe, tail]), top[:, 0], top[:, 1])
    seat = min(rear, base + 30.)
    back = min(heel, tail + max(0., (seat-620.)*.67))
    rise = front - base
    trim = np.clip(rise, -10., 24.)

    # A short near-upright land and a wider, flatter shoulder ease into
    # the existing inclined blade. Each section is a tilted plane so the
    # end caps remain compatible with CAD and display meshes.
    # Rows: front x/y, rear x/y, half width and section exponent.
    rows = (
        (shoe+.57*trim, front-3., back, seat-7., 21., .515),
        (shoulder+.95*trim, base+22.+.74*rise, inside,
         max(base+12.+.4*rise, seat+10.), 14.8, .54),
        (knee+.19*trim, net[3,12,1]+.13*rise, throat,
         max(net[3,4,1]+.12*rise, seat+23.), 11.15, .59),
        (bend, net[4,12,1], net[4,4,0]-foot, net[4,4,1], net[4,0,2], .62),
    )
    fitted = net.copy()
    # The planar cap is ear-clipped on X/Z. Holding both coordinates
    # bit-for-bit avoids a different diagonal at a symmetric pair of ears.
    edge = net[0,:,0]
    floor = min(front, base)-44.
    rear_floor = min(seat, np.interp(edge.max(), top[:,0], top[:,1]))-44.
    span = (edge-edge.min()) / np.ptp(edge)
    fitted[0,:,1] = floor + span*(rear_floor-floor)
    for i, (x0, y0, x1, y1, width, power) in enumerate(rows, 1):
        ring = section(0., 0., 1., width, power=power, n=16)
        t = ring[:, 1].copy()
        ring[:, 0] = foot + x0 + (x1-x0)*t
        ring[:, 1] = y0 + (y1-y0)*t
        fitted[i] = ring
    post.data = fitted, steps, around
    recess(c, parts, top, post)
    from forebody_correction import calibrated,fit_w17
    if calibrated():fit_w17(c, parts)


# Profile-photo estimates for the centre instrument set into the blade shoe.
# Lead before the blade, start height, half span, crown of the buried fillet.
LAND={
    'mercedes':     (9.5,7.1,35.,12.8),
    'ferrari':      (7.5,7.7,32.,13.6),
    'mclaren':      (8.4,7.9,29.,14.5),
    'redbull':      (9.7,8.2,31.,15.4),
    'aston_martin': (8.3,7.6,37.,13.1),
    'alpine':       (8.7,7.3,36.,12.7),
    'williams':     (9.2,7.8,34.,13.7),
    'rb':           (8.7,7.6,32.,14.2),
    'haas':         (9.1,7.2,30.,12.1),
    'audi':         (8.9,7.1,33.,13.6),
    'cadillac':     (9.1,7.6,36.,14.2),
}


def recess(c,parts,top,post):
    """Fair the camera plinth into the leading leg, not the former datum.

    The lens was formerly 51-69 mm ahead of the leg. In the side view
    this produced a distinct second peak, especially on a raised deck.
    Locate the reveal from the *sampled* leading edge and keep a lens
    above the deck, a planar return, and a buried joint to the blade.
    """
    def crown(x):
        return np.interp(x,top[:,0],top[:,1])
    grid=sample(post)[0]
    edge=grid[np.arange(len(grid)),np.argmin(grid[:,:,0],axis=1)]
    lift=edge[:,1]-crown(edge[:,0])
    run=next(i for i,h in enumerate(lift) if h>35.)
    assert np.all(np.diff(lift[:run+1])>0.)
    advance,sill,w,h=LAND[c.id]
    at=np.interp(5.,lift[:run+1],edge[:run+1,0])-advance
    # A small leading roll, an asymmetric saddle and a long rear feather.
    rows=((0.,sill,.69),(1.8,sill+1.,.75),(6.,sill+1.7,.84),
          (13.,h-.7,.92),(24.,h,1.),(44.,h*.85,.97),
          (76.,5.7,.71),(113.,1.2,.44))
    shoe=next(p for p in parts if p.name=='Nose camera')
    window=next(p for p in parts if p.name=='Camera window')
    shoe.data=(np.array([section(at+dx,crown(at+dx)-9.5,
                            crown(at+dx)+height,k*w,power=.58,n=16)
                         for dx,height,k in rows]),*shoe.data[1:])
    centre=crown(at)+.5*sill
    window.data=(np.array([section(at+dx,centre-r,centre+r,w*k,power=.54,n=16)
                     for dx,r,k in ((-2.2,2.37,.46),(-1.8,2.8,.505),(-.8,3.0,.52),
                                    (.85,3.04,.522),(2.5,3.04,.52))]),*window.data[1:])
