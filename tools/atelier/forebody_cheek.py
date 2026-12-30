"""Constructor-specific continuation of the Halo's mounting saddle.

The upper, lower, inner and outer guide curves were sketched on the side
surveys at the fitted hoop datum. A curve approaching the mounting shoe
is not constrained to have the section of the safety tube itself. The AMR
carbon shoulder already occupies this space.
"""
from dataclasses import replace
from pathlib import Path
import json
import numpy as np
from geometry import Piece,section

SHELL='Cockpit shoulder rail'
NAME='Halo sill fairing'
GUIDE=Path(__file__).with_suffix('.json')
ROWS=json.loads(GUIDE.read_bytes())


def shoulder(item):
    """MCL40 removable shoulder lid. Depression confined to the top.
    Isolation below 595 mm and behind row 7 keeps the existing sidepod,
    monocoque, cooling mouth, tank joint and rear taper on their datums.
    """
    pts,axial,circ=item.data
    assert item.name==SHELL and not item.lining and not item.seams
    assert pts.shape==(17,24,3)
    assert np.allclose(pts[:9,0,0],(-302,-284,-255,-137,-28,103,214,321,415))
    rows=pts.copy()
    for i,delta in enumerate((0,4,11,31,25,20,19,5)):
        y=pts[i,:,1]
        t=np.clip((y-595.)/(y.max()-595.),0.,1.)
        # Cubic easing gives a continuous crown and does not crease the
        # near-vertical wall below the shoulder.
        rows[i,:,1]-=delta*t*t*(3.-2.*t)
    # The back wall is also the headrest template. It must not follow
    # this exterior adjustment. Feather one pole at the split and keep
    # all inboard stations exactly on their original mould.
    # This is a periodic section. The outer rolled edge crosses 23 -> 0.
    # Keep its top and bottom tangent moving together. The low face of
    # the sill stays on datum, as do all ten inner headrest poles.
    rows[:,9:20]=pts[:,9:20]
    rows[:8,8]=.77*rows[:8,8]+.23*pts[:8,8]
    assert np.array_equal(rows[8:],pts[8:]) and np.array_equal(rows[:,9:20],pts[:,9:20])
    assert np.all(np.diff(rows[:8,[19,20,21,22,23,0,1,2,3,4,5],1],axis=1)>0.)
    return replace(item,data=(rows,axial,circ))


def saddle(code,side,rows=None):
    path=rows if rows is not None else ROWS[code]
    assert side in (-1,1)
    exponent={'FW48':.386,'VCARB-03':.446,'A526':.482,
              'VF-26':.603,'R26':.592,'MCL40':.614}.get(code,.55)
    frames=[]
    for x,bottom,top,inside,outside in path:
        assert inside<outside and bottom<top
        v=section(x,bottom,top,(outside-inside)*.5,side*(inside+outside)*.5,
                  power=exponent,n=20)
        frames.append(v)
    net=np.array(frames)
    assert np.all(np.diff(net[:,0,0])>0)
    return Piece(NAME,6,11,'skin',(net,5,2))
