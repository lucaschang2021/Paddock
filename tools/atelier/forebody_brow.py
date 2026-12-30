"""Windward carbon shroud at the central junction of the Halo.

This is the external closeout only. The homologated load path is not
modelled. Retain the beam, front post profile, feet, tabs and aft seating
curve. Mill the inside of the individual skins to their mounting faces.
Distances are photographic estimates in millimetres.
"""
from dataclasses import replace
import numpy as np

BOW='Halo'
POST='Halo post'
LIP='Halo fairing'
VANE='Halo crown vane'

# Spread per side, drop at the throat, bias of the lower fillet toward
# the driver, lift (limited below the apex of the original section),
# transverse half falloff in the fillet.
FAN={
    'W17':     (14.,61.,.79,2.3,59.),
    'SF-26':   (16.,71.,.87,3.4,64.),
    'MCL40':   (12.,58.,.81,3.2,54.),
    'RB22':    (21.,85.,.94,2.5,70.),
    'AMR26':   (23.,82.,1.0,3.7,72.),
    'A526':    (20.,85.,.98,3.1,82.),
    'FW48':    (15.,64.,.80,2.8,56.),
    'VCARB-03':(16.,55.,.86,1.9,57.),
    'VF-26':   (20.,71.,.85,2.2,64.),
    'R26':     (18.,68.,.88,1.6,57.),
    'MAC-26':  (16.,73.,.86,2.6,68.),
}


def fillet(p,beam,code):
    """Ease only the driver-facing return under the horizontal beam.

    An abrupt dip at the last station left a second edge inside the
    window. Do not move the windward poles or the fixed lower socket.
    """
    v,steps,around=p.data
    assert p.name==POST and v.shape==(14,16,3) and steps==5 and around==2
    mid=beam.data[0][len(beam.data[0])//2].mean(axis=0)[1]
    w=v.copy()
    slope=FAN[code][1]/75.
    for i,height in ((7,47.),(8,39.),(9,35.),(10,32.5)):
        y=w[i,1:8,1]
        rise=v[i,4,1]-mid
        h=height*(.71+.29*slope)
        y+=(-h-rise)*np.array([.075,.326,.755,1.,.755,.326,.075])
    assert np.array_equal(w[:7],v[:7])and np.array_equal(w[11:],v[11:])
    assert np.array_equal(w[:,8:],v[:,8:])and np.array_equal(w[:,:,::2],v[:,:,::2])
    return replace(p,data=(w,steps,around))


def unfold(p,code,params=None):
    assert p.name==LIP and p.kind=='skin' and p.material==11 and p.group==6
    v,steps,around=p.data
    assert v.shape==(13,16,3) and steps==4 and around==2
    spread,drop,bias,lift,radius=FAN[code] if params is None else params
    q=v.copy()
    # The first ring sits within the front column. The last three rings
    # follow the original rail and close on the hidden milled surface.
    # The negative half meets the column at a shallow tangent. A scaled
    # oval would hang below it. Pinch the lower stations into the blade.
    a=np.minimum((np.arange(16)-12)%16,(12-np.arange(16))%16)
    lam=np.array([1.,.78,.43,.206,.056,.0,.0,.0,.0])[a]
    neck=np.array([.0,.56,.455,.21,.0,.0,.0,.0,.0])[a]
    for i,w,h,lip,limit in ((1,.006,.12,.06,.12),(2,.084,.43,.55,.42),
                            (3,.158,.67,1.,.76),(4,.265,.72,.79,.84),
                            (5,.304,.575*bias,.10,1.05),(6,.186,.481*bias,0.,1.12),
                            (7,.087,.274*bias,0.,.84),(8,.032,.104*bias,0.,.45),
                            (9,.016,.035*bias,0.,.084)):
        row=q[i]
        lateral=row[:,2]
        s=lateral/np.abs(lateral).max()
        u=row[:,1]
        t=(u.max()-u)/np.ptp(u)
        taper=limit*(1.+.003*(68.-radius))
        lateral[:]=(lateral+w*spread*s)*(1.-neck*taper)
        u+=lip*lift*(1.-t)-drop*h*lam*.926
        dx=(0.,1.,5.,16.,27.,39.,36.,21.,8.,2.)[i]
        row[:,0]-=lam*dx
    assert np.array_equal(q[10:],v[10:]) and np.array_equal(q[0],v[0])
    assert np.array_equal(v[:,1:8,0],q[:,1:8,0])
    assert np.max(abs(q-q[:,(8-np.arange(16))%16]*[1.,1.,-1.]))<1.e-5
    return replace(p,data=(q,steps,around))


def apply_to(code,parts):
    at,=[i for i,p in enumerate(parts)if p.name==LIP]
    result=parts.copy()
    result[at]=unfold(parts[at],code)
    foot,=[i for i,p in enumerate(parts)if p.name==POST]
    beam=next(p for p in parts if p.name==BOW)
    result[foot]=fillet(parts[foot],beam,code)
    return result
