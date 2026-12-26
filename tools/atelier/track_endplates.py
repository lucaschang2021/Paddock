"""Small endplate details for the stationary 2026 circuit assembly.

Call form(a, c) once after front_package() and tailplane(), before mount().
Measurements are photographic estimates, expressed in model millimetres.
The coordinate frame is X rearwards, Y upwards and Z across the car. The
outer wall, livery charts, underfloor and tyre wake board are independent.
"""
from geometry import Assembly
from track_aero import FRONT
from track_aperture import rear_height
from track_setup import PROFILES


# A single outboard fairing is visible near the aft upper edge. The long
# shelf previously extended through the sponsor panel in the side view.
# Station aft of the endplate centre, height, capsule chord, radius, rake.
_PODS={
    'mercedes':(228,325,58,11.9, 1.6),
    'ferrari': (238,333,54,10.8,-1.2),
    'rb':      (240,316,56,12.3, 0.5),
}

# One row per span station, from the supporting panel to the narrow tip.
# z, leading and trailing x (local), mean y, chord rise, half thickness.
# The active face is cambered and the radiused nose clears the tip.
_FINS={
    'mclaren':(
        (655, -4,193,302,-5,7.1), (669, -9,207,310,-6,7.5),
        (713,  7,218,311,-7,7.0), (790, 48,226,304,-8,6.7),
        (860,107,239,290,-5,6.0), (901,142,248,282,-4,5.7),
        (908,150,248,282,-3,4.8)),
    'alpine':(
        (655,-41,164,268, 4,6.4), (668,-39,168,270, 5,6.5),
        (704,-35,172,277, 4,6.1), (770,-11,173,279, 2,6.0),
        (828, 25,171,275, 1,5.7), (859, 58,164,273, 2,5.0)),
    'audi':(
        (655,-81, 78,287,16,6.0), (669,-88, 78,292,15,6.8),
        (712,-86, 74,305,14,6.4), (758,-83, 66,312,10,6.2),
        (793,-79, 59,309, 6,5.6), (824,-77, 47,300, 1,5.4),
        (855,-67, 34,300,-2,5.3), (864,-59, 25,304,-2,4.8)),
}

# Raised rear kick, following the fold at the bottom of the outer wall.
# Trailing station, deck height, lower face, corner setback, inner landing.
_HEELS={
    'haas':         (2451,404,241,31,2158),
    'cadillac':     (2449,421,247,26,2174),
    'aston_martin': (2365,455,287,17,2155),
    'williams':     (2313,451,276,28,2168),
}


def _fairing(a,s,x,values):
    dx,y,length,r,rake=values
    u=x+dx
    z=706
    a.loft('Endplate fairing stem',0,[
        (657*s,y-5.4,y+5.4,12,u-5),
        (665*s,y-4.4,y+4.4,10,u-5),
        (680*s,y-3.6,y+3.6,8,u-3),
        ((z-6)*s,y-4.0,y+4.0,10,u-2)],.61,10,axis=2,steps=4,around=1)
    sections=((-.5,.25),(-.45,.78),(-.19,1.03),(.21,1.0),(.47,.83),(.5,.62))
    a.loft('Endplate fairing',0,[
        (u+t*length,y-q*r+t*rake,y+q*r+t*rake,r*q,s*z)
        for t,q in sections],.84,10,steps=3,around=1)


def _fin(a,s,x,sections):
    # A single clockwise profile in XY is sampled on both sides. Opposite
    # winding is handled by the existing surface and solid builders.
    profile=((0,.47),(.04,.87),(.22,1.13),(.6,.98),(.96,.6),
             (1,.24),(1,-.54),(.95,-.83),(.48,-.59),(.16,-.69),
             (.035,-.82),(0,-.45))
    a.skin('Outwash vane',17,[
        [(x+lead+t*(tail-lead),y+(t-.5)*pitch+h*q,z*s)
          for t,q in profile]
        for z,lead,tail,y,pitch,h in sections],steps=3,around=1)


def _redbull(p,x):
    # No mid-height shelf is visible on either side in the Bahrain test.
    # Keep the tunnel's span, mounting edge and leading nose. The outer
    # crest falls away towards the tyre and drops locally before the exit.
    from math import exp
    poles,steps,around=p.data
    poles=poles.copy()
    for ring in poles:
        z=abs(ring[0,2])
        u=min(1.,max(0.,(z-775)/85))
        vtip=min(1.,max(0.,(z-890)/47))
        weight=u*u*(3-2*u)*(1-.67*vtip*vtip*(3-2*vtip))
        for v in ring:
            t=(v[0]-x)/257
            drop=32+27*t+16*exp(-((t-.54)/.42)**2)
            v[1]-=weight*drop
    p.data=(poles,steps,around)


# A shallow cut-in meets the carbon heel. Only the local trailing edge
# moves. Leading edge, upper wing, hardware and lateral fold stay fixed.
# The first seven control stations end at y = 686 mm.
_THROATS={
    'haas':         (2312,2321,2327,2346,2361,2381,2428),
    'cadillac':     (2300,2308,2323,2348,2362,2383,2430),
    'aston_martin': (2211,2229,2240,2257,2298,2352,2345),
    'williams':     (2186,2196,2207,2228,2254,2282,2302),
}


def _throat(p,ends):
    poles,steps,around=p.data
    poles=poles.copy()
    for ring,end in zip(poles,ends):
        lo=ring[:,0].min()
        ring[:,0]=lo+(ring[:,0]-lo)*(end-lo)/(ring[:,0].max()-lo)
    p.data=(poles,steps,around)


def _heel(a,s,values):
    end,top,low,cut,land=values
    # Fixed stem meets the diffuser. The deck rolls off at the back only.
    # The forward lip rises inside the endplate, not through the tyre.
    a.loft('Rear endplate foot',0,[
        (2114,214,253,41,s*355),
        (2127,205,low+35,44,s*355),
        (land-4,low-2,top-45,40,s*345),
        (land+18,low+13,top-4,34,s*338),
        (land+53,low+6,top+2,33,s*334),
        (end-cut-35,low-1,top,33,s*334),
        (end-cut,low-1,top,32,s*334),
        (end-6,low+3,top,31,s*334),
        (end-1,low+cut*.68,top-2,30,s*334),
        (end,low+cut*.96,top-6,27,s*334)],.29,12,steps=2,around=1)


def _signals(a,s,p):
    # Keep the original single upper signal per endplate. Use a narrow
    # rear-facing lens in place of an exposed red rod. The light
    # and its carrier sit on the trailing edge, clear of the fasteners.
    end=p.wing[1]
    top=rear_height(p)
    base=top-155
    cap=top-36
    a.loft('Rear lamp bezel',6,[
        (base-5,end-15,end+.4,6,s*558),
        (base,end-14,end+1.,7,s*559),
        (cap,end-12,end+1.,7,s*561),
        (cap+5,end-12,end+.4,6,s*561)],.33,12,axis=1,steps=4,around=1)
    a.loft('Rear endplate LED',12,[
        (base,end-.6,end+2.2,4.2,s*559),
        (base+4,end-.6,end+2.6,5.57,s*559),
        (cap-4,end-.6,end+2.6,5.57,s*561),
        (cap,end-.6,end+2.2,4.2,s*561)],.33,12,axis=1,steps=4,around=1)


def form(a,c):
    """Apply one team-specific detail and seat the two rear-facing lamps."""
    team=c.id
    fin=team in _FINS
    pod=team in _PODS
    delete={'Auxiliary lamp','Rear endplate LED'}
    if fin or pod or team=='redbull':
        delete.update(('Outwash vane','Vane return'))
    if team in _HEELS:
        delete.add('Rear light plinth')
    x=c.front-817+(FRONT[team][0]-242)*.7
    if team=='redbull':
        for p in a.pieces:
            if p.name=='Outboard tunnel':
                _redbull(p,x)
    if team in _THROATS:
        for p in a.pieces:
            if p.name=='Rear endplate':
                _throat(p,_THROATS[team])
    add=Assembly()
    for s in (-1,1):
        add.group=1
        if pod:
            _fairing(add,s,x,_PODS[team])
        if fin:
            _fin(add,s,x,_FINS[team])
        add.group=2
        if team in _HEELS:
            _heel(add,s,_HEELS[team])
        _signals(add,s,PROFILES[team])
    a.pieces[:]=[p for p in a.pieces if p.name not in delete]+add.pieces
