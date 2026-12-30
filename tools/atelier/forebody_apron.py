"""Optional aft roll on an outboard footplate, in millimetres.

The boundary arc is coaxial with the front wheel. Only the lower carbon
tunnel and shoe may move. Keep the wall with its lettering, diveplane,
inboard tabs, control-point counts and forward station fixed.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import os,numpy as np

PARTS=('Outboard tunnel','Endplate shoe')
# Bounds from the signed Bahrain rows; each setting must preserve the
# open intervals and the original 25-stop moving-wing contact graph.
REACH={'MCL40':112,'AMR26':32,'A526':48,'VF-26':32,'R26':96}
_override=ContextVar('apron',default=None)

@contextmanager
def setting(enabled):
    token=_override.set(bool(enabled))
    try:yield
    finally:_override.reset(token)

def enabled(c):
    from forebody_correction import calibrated
    if not calibrated() or c.code.replace(' ','-')not in REACH:return False
    value=_override.get()
    return value if value is not None else os.environ.get('ATELIER_RETURN','fitted')=='fitted'

def form(c,parts):
    if not enabled(c):return
    count=0
    for p in parts:
        if p.name in PARTS and p.group==1:
            trial(c,p,REACH[c.code.replace(' ','-')])
            count+=1
    assert count==4,c.code


def trial(c,p,amount):
    if p.name not in PARTS or p.group!=1 or amount<=0:return
    assert p.kind=='skin'and p.material==0
    poles,steps,around=p.data
    v=poles.copy()
    # A folded return. At the inner edge the laminate still follows
    # the mainplane. The outboard lip opens into a longer tapered finger.
    def smooth(u):
        f=np.clip(u,0.,1.)
        return f*f*(3.-2.*f)
    x=v[:,:,0]-c.front
    z=v[:,:,1]
    span=abs(v[:,:,2])
    xf=float(x.max())
    if p.name=='Endplate shoe':
        # Keep the end section planar, including the cap. Spread a little
        # of the displacement over its penultimate B-spline section.
        weights=np.array([.0,.0,.0,.035,.73,1.])[:,None]
        requested=amount*.82*weights
        room=(-np.sqrt(467.**2-(z-360.)**2)-x).min(axis=1,keepdims=True)
        delta=np.minimum(requested,np.maximum(0.,room))
    else:
        u=np.clip((x-xf+284.)/284.,.0,1.)
        requested=amount*(u**1.83)*(.63+.37*smooth((span-609.)/109.))
        # One amount per cross-section. Do not change section thickness
        # by clipping the top and underside to a common wheel cylinder.
        room=(-np.sqrt(468.**2-(z-360.)**2)-x).min(axis=1,keepdims=True)
        peak=np.maximum(1.e-7,requested.max(axis=1,keepdims=True))
        delta=requested*np.clip(room/peak,.0,1.)
    v[:,:,0]+=delta
    assert np.isfinite(v).all()
    p.data=(v,steps,around)
