"""SF-26 induction arch in the original roll-hoop frame (mm).

The circular shoulder seen at both tests turns into a nearly straight
lower side. Change half breadth only. No shift of the mouth, saddle,
camera axis or rear attachment. The unmachined pattern is also the
animated presentation surface.
"""
from dataclasses import replace
import numpy as np

CODE = 'SF-26'
LIP = 194
SEATS = (193,243,244,195,250,252,251,253)
# Lateral offsets from keel to crown on one side. See the two fixed
# wheel poses and the alternating test rows in forebody_sf_survey.py.
WIDTH = (0., -9.62, -16.89, -22.24, -25.74, -23.55, -14.19, .22, 9.05, 11.62, 10.30, 6.79, 0.)
BLEND = (0., .43, .85, 1., 1., 1., .97, .67, .17, 0., 0., 0.)


def arch(part, widths=WIDTH):
    assert part.kind=='skin' and part.group==5 and part.name=='Roll hoop intake'
    poles, axial, around=part.data
    assert poles.shape==(12,24,3) and part.lining==((2,8),(3,4))
    assert abs(poles[4,0,2]-67.)<.11 and abs(poles[4,6,0]-114.)<.01
    turns=np.arange(24)
    index=np.minimum((turns+6)%24,(18-turns)%24)
    out=poles.copy()
    out[:,:,2]+=np.sign(poles[:,:,2])*np.asarray(widths)[index]*np.asarray(BLEND)[:,None]
    assert np.array_equal(out[:,:,:2],poles[:,:,:2])
    assert np.array_equal(out[[0,9,10,11]],poles[[0,9,10,11]])
    assert np.array_equal(out[:,6::12],poles[:,6::12])
    assert np.allclose(out[:,:,2],-out[:,(12-turns)%24,2],atol=.0001)
    return replace(part,data=(out,axial,around))


def apply(car,parts):
    assert car.code==CODE
    now=parts.copy()
    now[LIP]=arch(parts[LIP])
    return now
