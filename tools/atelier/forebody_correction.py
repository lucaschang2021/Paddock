"""Bounded correction to the windward and inner faces of the lower Halo,
plus local adjustments of the nose crown. Surface coordinates are in mm.
Use ATELIER_SECTION_PASS=first for the signed-off pre-calibration geometry.
The initial archive and Detail versions never enter these routines.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import os

import numpy as np

# Fit to projected post edges, with penalties on angle and curvature change.
# Seven entries per car, in the same order as forebody_halo.CONTROL.
BLADE={
    'W17':      (-7.3, -1.8, 67.2, 115.6, 184.4, 180.6, 191.3),
    'SF-26':    (6.8, 17.6, 85.3, 126.6, 152.8, 149.2, 170.4),
    'MCL40':    (-12.0, -1.7, 76.5, 119.1, 155.1, 151.6, 158.0),
    'RB22':     (-9.2, 0.6, 69.4, 114.0, 167.2, 163.4, 177.4),
    'AMR26':    (-13.9, -10.1, 45.3, 102.4, 143.7, 136.3, 148.5),
    'A526':     (-10.8, 3.5, 74.9, 125.1, 150.9, 145.5, 181.1),
    'FW48':     (-5.2, 5.7, 63.8, 111.1, 158.4, 155.1, 149.0),
    'VCARB-03': (-6.1, 1.1, 75.8, 129.8, 165.1, 161.3, 154.4),
    'VF-26':    (-2.6, 15.4, 72.7, 113.2, 136.6, 130.5, 168.6),
    'R26':      (-12.9, -3.8, 66.6, 113.2, 165.2, 154.5, 150.7),
    'MAC-26':   (3.9, 16.2, 96.9, 142.9, 205.1, 203.3, 192.5),
}

# Deltas to vertical extrema of periodic control rings. The undercut,
# attachment land and inlet are constrained separately from the crown.
CROWN={
    # Separate vertical controls for the crown and the keel, using a
    # small counterpull at the preceding ring to hold the reveal.
    'W17': {10: [-.737, 1.139], 11: [5.5, -8.5]},
    # Round off only the last few millimetres of a blunt McLaren lip.
    'MCL40': {8: [-8.0, 8.0]},
    # The initial Aston lip is too full at the very front and tucks
    # under the shell too quickly behind the pylon. Retain the flat top.
    'AMR26': {9: 8.0, 10: -7.5},
    'A526': {3: 16.0},
    'MAC-26': {3: 11.0},
}

_trial=ContextVar('section_pass',default=None)

def calibrated():
    mode=_trial.get() or os.environ.get('ATELIER_SECTION_PASS','fitted')
    if mode not in ('first','fitted'):raise ValueError('Unknown section pass: '+mode)
    return mode=='fitted'

@contextmanager
def setting(mode):
    token=_trial.set(mode)
    try:
        yield
    finally:
        _trial.reset(token)


def contour(c,control):
    if not calibrated():return control
    return BLADE[c.code.replace(' ','-')]


def crown(c,net):
    if not calibrated():return net
    offsets=CROWN.get(c.code.replace(' ','-'),{})
    if not offsets:return net
    from forebody_mould import cubic_station
    fixed=net.copy()
    from track_monocoque import TIP_PORTS
    # Stations in the survey include the recessed air inlet. tip_hardware
    # inserts its seven inner sections only after locating the wing shoes.
    offset=7 if c.id in TIP_PORTS else 0
    for station,d in offsets.items():
        i=station-offset
        assert i>0
        if c.id=='aston_martin':
            assert i in (2,3) and net.shape[1]==32 and abs(d)<=8.
            index=np.arange(32)
            j=np.where(index<16,0,np.minimum(index%16,16-index%16))
            shape={2:[0,0,0,.065,.24,.5,.72,.94,1.],
                   3:[0,0,0,0,.02,.135,.35,.61,1.]}
            net[i,:,1]+=d*np.array(shape[i])[j]
            assert np.array_equal(fixed[i,:17],net[i,:17])
            continue
        if c.id=='mclaren':
            from track_root import _spline_lift
            assert i==1 and d==[-8.,8.]
            _spline_lift(net[i:i+1],[d[0]])
            _spline_lift(net[i:i+1],[d[1]],lower=True)
            continue
        if isinstance(d,list):
            assert c.id=='mercedes' and i in (3,4)
            assert len(d)==2 and max(abs(v)for v in d)<9.
            assert net.shape[1]==32 and net[8,0,0]==c.front
            index=np.arange(32)
            j=np.minimum(index%16,16-index%16)
            # Preserve both side lands. The vertical gradients across
            # the shoulder avoid abrupt reflections at the paint edge.
            up=np.array([0,0,0,0,0,.17,.39,.62,1.])[j]
            down=np.array([0,0,0,0,0,.10,.34,.62,1.])[j]
            net[i,:,1]+=np.where(index<16,d[0]*up,d[1]*down)
            assert np.array_equal(fixed[i,j<5],net[i,j<5])
            continue
        assert 0<i<6 and abs(d)<=20.
        y=net[i,:,1]
        # Change only the upper shoulder. Hold every lower pole bitwise,
        # including the machined retaining surface above each pylon.
        w=np.maximum(0.,y-y[0])
        w/=cubic_station(w).max()
        y+=d*w
        assert np.all(y[w==0.]==fixed[i,w==0.,1])
    assert np.array_equal(fixed[:,:,[0,2]],net[:,:,[0,2]])
    return net

def fit_w17(car, parts):
    """Move the five fitted W17 skins. Keep the mounting rings and post heel."""
    if car.id != 'mercedes':
        return
    def skin(name):
        (q,) = [p.data[0] for p in parts if p.name == name]
        return q

    hoop, post, cover = map(skin, ('Halo', 'Halo post', 'Halo fairing'))
    minus, plus = sorted([p.data[0] for p in parts if p.name == 'Halo crown vane'],
                         key=lambda v: v[..., 2].mean())
    assert hoop.shape == (19,20,3) and post.shape == (14,16,3)
    assert cover.shape == (13,16,3) and plus.shape == minus.shape == (12,16,3)
    assert abs(hoop[9,:,1].mean()-843.) < 1.e-6, 'Expected original W17 crossbar'
    q0 = hoop.copy()
    # Ring translations only. Cross sections, bilateral symmetry and feet stay fixed.
    drop = np.array([18.,18.,13.,7.,3.,0.,0.,0.,0.,0.])
    hoop[:,:,1] -= drop[np.abs(np.arange(19)-9),None]
    # Blend the two faces by section height. The last row is a planar closure.
    upper = np.array([0.,9.,16.,17.,18.,18.,18.,18.,18.])
    lower = np.array([0.,5.,2.,1.,1.,3.,11.,16.,18.])
    y = post[5:,:,1]
    w = (y-y.min(1)[:,None])/np.ptp(y,axis=1)[:,None]
    y -= upper[:,None]*w + lower[:,None]*(1.-w)
    # Translate entire visor sections to keep their thickness.
    cover[:,:,1] -= np.array([0.,0.,1.,5.,11.,24.,22.,19.,18.,18.,18.,18.,18.])[:,None]

    # Transport each existing vane section to its new beam frame. The exposed
    # front moves from beam parameter 2.39 to 1.76. Keep the end and chord.
    t = np.array([0.,.022,.053,.21,.33,.44,.61,.7,.85,.965,.992,1.])
    def frame(net, start):
        s = start+(5.28-start)*t
        from track_halo import _spine
        p, up, across = _spine(net,s)
        e = np.ptp(net[9:,:,1],axis=1)*.49
        return p[:,None,:],up[:,None,:],across[:,None,:],np.interp(s,np.arange(10),e)

    p,u,v,old = frame(q0,2.39)
    q,a,b,new = frame(hoop,1.76)
    height = np.sum((plus-p)*u,axis=2)+(new-old)[:,None]
    chord = np.sum((plus-p)*v,axis=2)
    plus[:] = q+height[:,:,None]*a+chord[:,:,None]*b
    minus[:] = np.roll(plus[:,::-1]*[1.,1.,-1.],1,axis=1)
    assert np.array_equal(q0[:5],hoop[:5]) and np.array_equal(q0[-5:],hoop[-5:])
