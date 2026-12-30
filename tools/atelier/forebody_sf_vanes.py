"""SF-26 paired roll-hoop turning vanes in the car frame, millimetres.

Keep the lower pods, the cowling, the saddle and the intake surface.
The wider vertical returns have their own rolled sections. The upper
seats must be recut on a fresh copy of the approved intake surface.
"""
from dataclasses import replace

from geometry import Assembly
from track_rollover import turning_foil
from forebody_sf_arch import CODE, LIP

TABS=(250,252)
IDS=(LIP,*TABS)
# Transverse station, height, half thickness, chord, cant (degrees),
# X of the section centre, and incidence offset.
STATIONS=(
    (53.,952.,5.6,86.,-2.,282.,5.),
    (75.,951.5,5.4,88.,-1.,289.,4.8),
    (106.,951.,5.,91.,0.,307.,4.4),
    (142.,950.8,4.4,96.,1.,329.,3.7),
    (157.,951.,3.8,101.,9.,342.,3.),
    (165.,953.8,3.6,106.,37.,348.,2.),
    (169.,959.8,3.1,108.,70.,350.,.8),
    (170.,968.,2.6,109.,86.,351.,.2),
    (170.,980.,2.3,109.,89.,351.,.2),
    (170.,987.4,1.9,108.,90.,351.,.12),
    (170.,989.4,1.4,106.,90.,351.,.1),
)


def apply(car,parts):
    assert car.code==CODE
    out=parts.copy()
    for i,side in zip(TABS,(-1.,1.),strict=True):
        p=parts[i]
        assert p.name=='Intake upper flick' and p.group==5 and p.material==0
        assert p.data[0].shape==(11,20,3) and p.packed_fan
        assert side*p.data[0][-1,:,2].mean()>177.
        a=Assembly()
        a.group=p.group
        turning_foil(a,p.name,side,0.,0.,STATIONS)
        vane,=a.pieces
        assert vane.data[1:]==p.data[1:]
        out[i]=replace(p,data=vane.data)
    return out
