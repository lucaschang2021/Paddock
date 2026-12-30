"""Audi R26 camera deck. X aft, Y up, Z transverse. Millimetres.

A change to the support coordinates relocates each fastener, its drive and
its isolating seal together. Only the exposed taper above each collar changes.
The original case, glass, electronics shelf and carbon saddle are read-only.
"""
from dataclasses import replace
import numpy as np
from forebody_tcam import stamp

CODE='R26'
HOUSING=227
IDS=tuple(range(243,267))
STEMS=(246,254,262)
RIGID=tuple(i for i in IDS if i not in STEMS)
# Three stations measured in the shared chassis coordinates.
OFFSETS=((-16.,0.,-1.),(-16.,0.,1.),(-13.,0.,0.))
STRETCH=(3.0,3.0,2.75)
LAYERS=('Aerial base seal','Aerial plinth','Aerial grommet',None,
        'Plinth fastener','Plinth drive','Plinth fastener','Plinth drive')


def apply(car,parts):
    assert car.id=='audi' and parts[HOUSING].name=='Onboard camera'
    out=list(parts)
    for i in IDS:
        k,j=divmod(i-IDS[0],8)
        p=parts[i]
        name=LAYERS[j] or ('Aerial lead' if k==2 else 'Telemetry antenna')
        assert p.group==5 and p.name==name
        shift=np.array(OFFSETS[k])
        if p.kind=='rod':
            a,b,*profile=p.data
            data=(a+shift,b+shift,*profile)
        else:
            assert p.kind=='skin'
            net,*profile=p.data
            q=net+shift
            if i in STEMS:
                assert len(net)==6
                q[2:,:,1]+=STRETCH[k]*np.array([.52,1.,1.,1.])[:,None]
                assert np.all(np.diff(q[:,:,1],axis=0)>0.)
            data=(q,*profile)
        out[i]=replace(p,data=data)
        assert stamp(p)!=stamp(out[i])
    assert tuple(i for i,p in enumerate(out) if p is not parts[i])==IDS
    return out
