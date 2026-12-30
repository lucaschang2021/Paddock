"""Alpine on-board head. Survey ordinates are in millimetres, Y up.

The first three lines of poles seat in the stock plinth. Translate the
optical package as a body and preserve its bores, ferrules and clamping
pattern. Extend only the tapered portion of each aerial above its gland.
"""
from dataclasses import replace
from hashlib import sha256
import numpy as np
from forebody_tcam_tip import HOUSING,form

CODE = 'A526'
TOWER = 268
PAIR = (293,301)
LEAD = 309
IDS = (TOWER,*range(269,276),*range(280,286),*range(290,315))
RIGID = tuple(i for i in IDS if i not in (TOWER,HOUSING,*PAIR,LEAD))
RISE = 24.
FORE = 5.
AFT = 6.


def stamp(p):
    if p.kind=='skin':
        return sha256(np.ascontiguousarray(p.data[0])).hexdigest()
    assert p.kind=='rod'
    a,b,r,s,n=p.data
    return sha256(np.asarray([*a,*b,r,s,n],dtype='<f8')).hexdigest()


def apply(c, parts):
    assert c.code==CODE and parts[TOWER-1].name=='Camera saddle'
    assert all(parts[i].name=='Telemetry antenna' for i in PAIR)
    assert parts[LEAD].name=='Aerial lead' and parts[TOWER].name=='Camera tower'
    output=list(parts)
    move=np.array([0.,RISE,0.])
    for i in IDS:
        p=parts[i]
        assert p.group==5
        if p.kind=='rod':
            a,b,*style=p.data
            data=(a+move,b+move,*style)
        else:
            assert p.kind=='skin'
            pts,*style=p.data
            q=pts+move
            if i==TOWER:
                assert len(pts)==7
                q[:3]=pts[:3]
                q[3]=pts[3]+move*.56
                assert np.all(np.diff(q[:,:,1],axis=0)>0)
            elif i==HOUSING:
                assert p.name=='Onboard camera' and p.material==29
                q=form(q)
            elif i in (*PAIR,LEAD):
                assert len(pts)==6
                # Keep the local base and the crown radii. The last
                # three sections move together to retain the round cap.
                dy=AFT if i==LEAD else FORE
                q[2:]+=np.array([.52,1.,1.,1.])[:,None,None]*np.array([3.,dy,0.])
                assert np.all(np.diff(q[:,:,1],axis=0)>0)
            data=(q,*style)
        output[i]=replace(p,data=data)
        assert stamp(p)!=stamp(output[i])
    assert len(IDS)==39 and len(RIGID)==34
    assert tuple(i for i,p in enumerate(output) if p is not parts[i])==IDS
    return output
