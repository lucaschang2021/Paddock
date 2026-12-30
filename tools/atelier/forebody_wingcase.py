"""FW48 removable horizontal fairing inferred from two race photographs.

This is an optional display part. Its function and internal fittings are
not evidenced. The four short vanes on the test car stay independent.
Coordinates here are millimetres with Y up and Z to the photographed side.
"""
from dataclasses import replace
import numpy as np

CODE='FW48'
ROOT=182
FOOT=1064
OUTER=FOOT+1
IDS=(FOOT,OUTER)
JOINT=166.
# Leading x, trailing x, outboard end, centre, semi-thickness,
# dihedral, section asymmetry, sweep and camber slope.
FORM=(142.32,286.75,275.,924.37,19.92,.016,-.127,.034,.91)


def station(radius,reduction=0.,form=FORM):
    a,b,_,y,h,s,k,phi,omega=form
    t=np.arange(24)*np.pi/12.
    x=np.cos(t)
    height=(h-reduction)*np.sin(t)*(1.-k*x)
    chord=(b-a)*.5
    return np.column_stack((a+chord+(chord-reduction)*x+phi*(radius-222.),
                            y+s*(radius-222.)+height+omega*x,np.full(24,radius)))


def parts(car,stock,form=FORM):
    assert car.code==CODE and stock[ROOT].name=='Roll hoop intake'
    template=stock[243]
    assert template.group==5 and template.kind=='skin' and template.material==0
    end=form[2]
    results={}
    for i,name,cuts in (
        (FOOT,'Fairing socket',((134.,-.85),(145.,-.85),(156.,-.72),
                                (JOINT-1.1,-.48),(JOINT-.28,-.25),(JOINT,.04))),
        (OUTER,'Horizontal fairing',((JOINT,.36),(JOINT+.25,.04),
                                    (JOINT+1.2,0.),(203.,0.),(244.,0.),(end-3.,0.),
                                    (end-1.55,0.),(end-.61,.19),(end-.12,.75),(end,1.56)))):
        body=np.stack([station(z,d,form)for z,d in cuts])
        results[i]=replace(template,name=name,data=(body,4,3),packed_fan=True)
    return results
