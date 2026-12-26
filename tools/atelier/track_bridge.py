"""Local nose-to-wing fairings, constrained by two independent camera poses.

All dimensions are in millimetres. The enclosed mounting faces are inferred.
The lower return, cross-section and attachment point stay coupled in the
source surface, so the CAD, Cycles and compact models use the same junction.
"""

from typing import NamedTuple
import numpy as np


class Junction(NamedTuple):
    floor: tuple    # lower return at 0, 5, 31, 92, 184 and 385 mm
    cheek: tuple    # half-width addition at 0, 5, 31, 100 mm
    shift: float    # tip adjustment in X, blended away before the bulkhead
    flare: float    # relative thickness at the middle of the shank
    turn: float     # postpone inboard turn until the top of the shank
    sweep: float    # additional longitudinal bow
    lift: float     # recess the collar into the body


JOINTS = {
    'rb': Junction((23.5, 32.5, 43, 36, 18, 0), (11, 7, 4, 1),
                   6.5, 0.93, 3.85, 8, 2.5),
    'williams': Junction((10, 14, 14, 8, 5, 0), (-3, -1, 0, 1),
                         -0.9, 0.82, 2.1, 0.8, 1.6),
    'haas': Junction((8, 1, -12, -20, -9, 0), (1, 5, 5, 0.5),
                     -3, 1.16, 5, 8, 8),
    'audi': Junction((4.2, 3, -5, -8, -4, 0), (0, 0, 1.5, 1.5),
                     -2.4, 0.44, 4.2, 3, 11),
    'cadillac': Junction((12, 7, 10, 13, 7, 0), (-1, 2, 3, 0.5),
                         3.1, 1.09, 2.7, 2, 5),
    'alpine': Junction((0, 1, 2, 12, 7, 0), (-2, 3, 2.5, 1),
                       -2.5, 0.91, 1.45, 2, 4),
    'ferrari': Junction((6, 12, 14, 9, 4, 0), (0, 2, 2, 1),
                        0.65, 1.97, 4.2, 6, 20),
    'redbull': Junction((0, -1, -5, -11, -6, 0), (0, 0.5, 1, 0.5),
                        2.2, 1.02, 2.9, 2, 1),
}


def return_surface(car, body):
    joint = JOINTS.get(car.id)
    if joint is None:
        return body

    # The input is the fresh control net of this car. Use the distance
    # before moving each section. Protect the upstream camera seat.
    start = float(body[0, 0, 0])
    for ring in body:
        x, y, z = ring.T
        length = float(x[0] - start)
        if length >= 385.:
            break

        dy = np.interp(length, (0., 5., 31., 92., 184., 385.), joint.floor)
        dw = np.interp(length, (0., 5., 31., 100., 335.), (*joint.cheek, 0.))
        height = (y - y.min()) / np.ptp(y)
        half = np.max(np.abs(z))
        lateral = np.abs(z) / half
        z *= 1. + dw * (1. - .55 * height**2) / half

        fade = np.clip((length - 40.) / 250., 0., 1.)
        dx = joint.shift * (1. - fade**2 * (3. - 2. * fade))
        # On a closed tip, roll into a near-tangent cap. On an open tip,
        # leave room for the throat and fillet of the pressure aperture.
        if car.id not in ('rb', 'audi'):
            dx -= np.interp(length, (0., 5., 26.), (0., 3.65, 0.))
        x += dx
        lip = np.interp(length, (0., 5., 31.), (12., 4., 0.)) if car.id == 'rb' else 0.
        y += lip * height + dy * (1. - height)**1.37 * (1. - .19 * lateral**3)
    return body
