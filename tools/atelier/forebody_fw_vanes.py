"""Paired FW48 vanes. All stations in chassis millimetres, +Y up.

The forward, higher foil has a slightly longer exposed span. The second
element sits aft and lower, with its own recessed seating surface. Keep
the original livery, section counts, cap topology and assembly indices.
"""
from dataclasses import replace
import numpy as np
from geometry import Assembly,section
from track_rollover import turning_foil

CODE='FW48'
LIP=182
TABS=(241,242,243,244)
IDS=(LIP,*TABS)
UPPER=(
    (55.,965.5,5.2,68.,8.,133.,3.8),
    (90.,973.4,4.7,65.,14.,144.,3.6),
    (120.,984.2,4.2,60.,21.,164.,3.3),
    (143.,994.1,3.7,54.,24.,181.,2.8),
    (160.,1002.,3.2,46.,24.,194.,2.3),
    (169.,1006.1,2.65,39.,23.,201.,1.8),
    (171.5,1007.4,2.2,34.,23.,203.,1.5),
)
LOWER=(
    (75.,951.8,5.0,67.,9.,165.,3.4),
    (103.,958.2,4.7,64.,16.,182.,3.4),
    (125.,967.8,4.1,60.,24.,197.,3.1),
    (146.,979.4,3.7,54.,29.,214.,2.7),
    (165.,990.6,2.8,43.,30.,226.,2.1),
    (169.,992.9,2.3,35.,30.,229.,1.6),
)


def secondary(side):
    rows=[]
    for z,h,t,chord,cant,x,angle in LOWER:
        theta=np.radians(cant)
        v=section(0.,-t,t,chord*.5,0.,power=.77,n=16)
        u=v[:,2]/chord
        q=v[:,1]*(1.-.53*u)+angle*u+.22*t*(1.-4.*u*u)
        rows.append(np.stack((x+v[:,2],h+q*np.cos(theta),side*(z-q*np.sin(theta))),axis=1))
    return np.array(rows)


def apply(car,parts):
    assert car.code==CODE
    out=parts.copy()
    for i,side in ((241,-1.),(243,1.)):
        high,low=parts[i:i+2]
        assert high.name=='Intake upper flick' and low.name=='Airbox horn'
        assert low.group==high.group==5 and low.material==high.material==0
        assert high.packed_fan and low.packed_fan and low.data[0][:,:,1].max()<940
        a=Assembly()
        a.group=5
        turning_foil(a,high.name,side,0.,0.,UPPER)
        vane,=a.pieces
        for j,points in ((i,vane.data[0]),(i+1,secondary(side))):
            p=parts[j]
            assert points.shape==p.data[0].shape
            out[j]=replace(p,data=(points,*p.data[1:]))
    return out
