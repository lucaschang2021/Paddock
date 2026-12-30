"""Reversible aft pushrod fit for image-supported assemblies.

The photo constrains the visible transverse elevation, not the obscured
longitudinal pickup. Rear coordinates in millimetres, increasing X aft.
"""
from geometry import Assembly,sample,unit
from track_links import _blade
import numpy as np

# Inboard X, height, outboard X, height. Marks are registered to the RIS.
SEATS={
    'W17':(1395.,497.,1634.,367.),
    'A526':(1415.,502.,1631.,384.),
    'MCL40':(1420.,464.,1633.,363.),
    'RB22':(1390.,520.,1634.,370.),
    'VCARB-03':(1425.,527.,1633.,367.),
    'SF-26':(1376.,516.,1631.,349.),
    'FW48':(1410.,512.,1630.,350.),
    'MAC-26':(1365.,544.,1630.,345.),
    'R26':(1378.,534.,1631.,355.),
    'AMR26':(1363.,523.,1632.,347.),
    'VF-26':(1413.,504.,1636.,356.)}
OLD=('Rocker mounting lug','Push rod','Damper link ferrule','Rod end locknut','Rod end boot','Rod end spindle')

def axis(car,sign,seat=None):
    a,b,c,d=seat or SEATS[car.code.replace(' ','-')]
    d+=(b-d)*16./351.
    return np.array([a,b,sign*94]),np.array([c-12.,d,sign*429.])

def candidate(car,sign,seat=None):
    p,q=axis(car,sign,seat)
    a=Assembly()
    a.rod('Rocker mounting lug',0,(1491.,417.,sign*78.),p,21,16,12,.76)
    u=unit(q-p)
    _blade(a,'Push rod',p,q-u*60.,35.,16.,1.4,taper=.56)
    a.rod('Damper link ferrule',6,q-u*60.,q-u*44.,11.1,9.8,24)
    a.rod('Rod end locknut',7,q-u*44.,q-u*37.,13.,n=12)
    a.rod('Rod end boot',8,q-u*37.,q-u*24.,10.7,8.9,24)
    a.rod('Rod end spindle',6,q-u*24.,q-u*7.,6.2,n=16)
    assert tuple(i.name for i in a.pieces)==OLD
    x,y,z=q
    # A dogleg routes the clevis down the inboard side of the duct,
    # beneath the toe link and then into the front face of the upright.
    a.loft('Forward pushrod fork',6,[
        (sign*411.,y-10.,y+10.,13.5,x),
        (sign*418.,y-26.,y+14.,16.,x),
        (sign*431.,y-48.,y+14.,16.,x),
        (sign*442.,304.,y+11.,14.,x-1.),
        (sign*446.,297.,326.,13.,x),
        (sign*463.,294.,317.,16.,x+6.),
        (sign*494.,290.,316.,20.,x+32.),
        (sign*512.,284.,317.,23.,x+49.),
        (sign*530.,282.,315.,23.,1681.)],.72,16,axis=2,steps=3)
    n=unit(np.array([abs(u[2]),0.,-sign*u[0]]))
    a.rod('Pushrod fork pin',7,q-n*24.,q+n*24.,5.8,n=20)
    a.rod('Pushrod pin cap',6,q+n*24.,q+n*27.,8.4,7.9,n=20)
    a.rod('Pushrod eye',6,q-n*7.,q+n*7.,12.5,n=24)
    a.rod('Pushrod bearing',7,q-n*7.2,q+n*7.2,8.1,n=24)
    a.rod('Pushrod fastener',7,q-n*28.,q-n*24.,8.6,n=12)
    return a.pieces

def keep(parts):
    old={}
    for i,p in enumerate(parts):
        if p.name!='Rocker mounting lug':continue
        v=sample(p)[0].reshape(-1,3).mean(0)
        if v[0]<850.:continue
        assert tuple(q.name for q in parts[i:i+len(OLD)])==OLD
        old[1 if v[2]>0 else -1]=list(range(i,i+len(OLD)))
    assert len(old)==2
    return old

def fit(car,parts,seat=None):
    old=keep(parts)
    result=list(parts)
    indices={}
    for sign in (-1,1):
        kit=candidate(car,sign,seat)
        for i,p in zip(old[sign],kit):result[i]=p
        ext=kit[len(OLD):]
        indices[sign]=old[sign]+list(range(len(result),len(result)+len(ext)))
        result.extend(ext)
    return result,indices

def test(car,parts,seat=None):
    from forebody_checks import static_pairs
    result,indices=fit(car,parts,seat)
    hits=sorted(static_pairs(car,result,indices[1])[0])
    return hits

if __name__=='__main__':
    import sys
    from grid import GRID
    from forebody_mould import use
    from assembly import specific
    cars={c.code.replace(' ','-'):c for c in GRID}
    with use('equipped'):
        for key in sys.argv[1:]or SEATS:
            c=cars[key]
            for hit in test(c,specific(c)):print(key,hit,flush=True)
