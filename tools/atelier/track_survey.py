"""Supplementary high-angle photographic registration. Millimetres and pixels.

The wheel envelopes are frozen before fitting any of the coachwork. Null
landmarks indicate obscured contours. Distances between conditions reflect
the lens approximation, suspension load and the race-specific specification.
"""
from pathlib import Path
import json
import math
import numpy as np
from oblique import calibration_axles,extents
from track_projection import lens,project


def fit(c,record):
    from scipy.optimize import least_squares
    axles=calibration_axles(c)
    visible=np.array(record['tyres'],float)
    prior=np.array(record['seed'],float)
    mask=np.isfinite(visible)
    centre,scale=(0.,400.,0.),prior[4]
    assert mask.sum()>=8 and visible.shape==(4,4)
    def residual(theta):
        limits=extents(theta,axles)
        return np.r_[(limits-visible)[mask],.48*(theta[:3]-prior[:3]),
                     4.*math.log(theta[3]/prior[3]),3.*math.log(theta[4]/scale)]
    lower=prior[:3]-[23.,23.,28.]
    upper=prior[:3]+[23.,23.,28.]
    sol=least_squares(residual,prior,loss='soft_l1',f_scale=2.6,
        bounds=(np.r_[lower,4.,.02,-500.,-500.],np.r_[upper,300.,1.,1400.,900.]))
    pred=extents(sol.x,axles)
    return [round(float(t),9) for t in sol.x],float(np.mean(abs((pred-visible)[mask]))),pred
