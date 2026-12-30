"""VF-26 roll hoop inlet and paired inner airfoils, mm in the unshifted shell frame.

A straight-on rain frame and the 3/4 test photo show the same inner A,
even though the detachable exterior Sakhir tabs are absent at the race.
The short return into the duct and the depth of the blades are estimates.
"""
from dataclasses import replace
import numpy as np

from geometry import Piece, section

CODE = 'VF-26'
LIP = 210
FIRST = 1095
IDS = (LIP,FIRST,FIRST+1)
LABEL = 'Airbox splitter'
# Offsets in half breadth from bottom to top in 15 degree increments.
# Keep the x stations, leading height, rear ring and camera foot.
BREADTH = (0.,14.,18.,18.,15.,14.,17.,27.,36.,41.,40.,28.,0.)
RACE = (0.,3.,4.,5.,6.,7.,8.,9.,10.,10.,8.,5.,0.)
EASE = (0.,.47,.9,1.,1.,1.,.984,.79,.335,.085,0.,0.)


def arch(part,wide=False):
    assert part.name=='Roll hoop intake' and part.group==5 and part.kind=='skin'
    src,steps,around=part.data
    assert src.shape==(12,24,3) and part.lining==((2,8),(3,4))
    assert abs(src[4,0,2]-100.1)<.16
    turn=np.arange(24)
    frame=np.minimum((turn+6)%24,(18-turn)%24)
    control=src.copy()
    direction=np.sign(src[:,:,2])
    control[:,:,2]+=np.asarray(EASE)[:,None]*direction*np.asarray(BREADTH if wide else RACE)[frame]
    # Free the transmitter foot where the wider shoulder would otherwise
    # reach the two 6.84 mm screw heads. Keep the original leading station.
    relief=np.array([0.,0.,0.,0.,0.,.32,1.62,1.83,.79,0.,0.,0.])
    control[:,:,1]-=(1. if wide else .33)*relief[:,None]*np.maximum(np.sin(turn*np.pi/12),0.)**6
    assert np.array_equal(control[:,:,0],src[:,:,0])
    assert np.array_equal(control[[0,10,11]],src[[0,10,11]])
    assert np.array_equal(control[:,18],src[:,18])
    return replace(part,data=(control,steps,around))


def vane(sign,compact=False,wide=False):
    # Airfoil section with a bullnose and a rounded trailing edge. Only the
    # interior overlap at the roots will be trimmed by the actual inlet solid.
    assert sign in (-1,1)
    rings=[]
    for y,width,chord,offset in [(817.,7.15,23.,0.),(826.,8.2,33.,-1.6),
                                  (895.,8.1,39.,-2.4),(952.,7.35,31.,-.95),(971.,6.8,21.,0.)]:
        z=sign*((11.6+.374*(968.-y)) if wide else (9.7+.328*(968.-y)))
        x=(116.8-.019*(y-892.5) if wide else 108.2-.15*(y-892.5))+offset
        a=section(y,x,x+chord,width,z,power=.7,n=10)
        # A wider leading third reduces the sharp light break on the splitter.
        a[:,2]=z+(a[:,2]-z)*(1.-.64*((a[:,1]-x)/chord-.39))
        rings.append(a[:,[1,0,2]])
    return Piece(LABEL,5,0,'skin',(np.array(rings),1 if compact else 4,
                                  1 if compact else 4),packed_fan=True)


def fit(parts,compact=False,wide=False):
    assert len(parts)>LIP and not any(p.name==LABEL for p in parts)
    out=list(parts)
    out[LIP]=arch(parts[LIP],wide)
    out.extend(vane(side,compact,wide) for side in (-1,1))
    return out
