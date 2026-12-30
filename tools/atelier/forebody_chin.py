"""A526 terminal profile in chassis millimetres. Preserve the wing hard points.

This is the final incremental pass on the Datum shell. The X coordinates
of all 20 rings stay fixed. Every ring stays planar and mirror symmetric.
The tail of the adjustment vanishes before the latch and pressure rake.
Local calibration for the display model only, not an FIA production drawing.
"""
import numpy as np

from forebody_datum import CODE, NOSE, ADJUST, placements, seat, shift, skin

IDS = (0, *ADJUST)
LAND = .70  # stand-off along the adjuster axis
GUIDES = (975, 978, 992)
CUTS = {13: (0, 14), 975: (0, 976), 978: (0, 964), 992: (0, 964)}
# Axial shift, change in half breadth, keel rise, extra vertical depth.
CONTROLS = (
    (0., .78, 6.10, 0.),
    (0., .78, 6.13, 0.),
    (0., -1.85, 1.72, 0.),
    (0., 0., 1.42, 2.54),
    (0., 0., -3.48, .02),
)


def profile(part, controls=CONTROLS):
    assert part.name == NOSE and part.kind == 'skin'
    original = part.data[0]
    assert original.shape == (20, 32, 3)
    assert np.allclose(original[:5, 0, 0], [-2910.5, -2909.59, -2879.158, -2836.179, -2464.961],
                       atol=.002, rtol=0.)
    mesh = original.copy()
    for ring, (dx, widen, dy, depth) in zip(mesh[:5], controls, strict=True):
        y = ring[:, 1]
        knot = (np.roll(y, -1)+4.*y+np.roll(y, 1))/6.
        y += dy+depth*(y-knot.min())/np.ptp(knot)
        ring[:, 0] += dx
        ring[:, 2] *= 1.+widen/np.max(np.abs(ring[:, 2]))
    assert np.array_equal(mesh[5:], original[5:])
    assert np.max(np.ptp(mesh[:, :, 0], axis=1)) < 1.e-7
    return skin(part, mesh)


def apply(car, parts, *, pose=None):
    assert car.code == CODE
    result = parts.copy()
    result[0] = profile(parts[0])
    if pose is None:
        pose = placements(parts[0], result[0])
    assert abs(pose['mast']) < 1.e-9
    for key in ('left','right'):
        a, b, rotation = pose[key]
        assert np.allclose(a, b, atol=1.e-8) and np.allclose(rotation, np.eye(3), atol=1.e-7)
    for i in ADJUST:
        assert parts[i].name.startswith('Flush adjuster')
        result[i] = seat(parts[i], pose['cap'])
    base, head = result[13].data[:2]
    axis = (head-base)/np.linalg.norm(head-base)
    assert axis[1] > .90
    for i in ADJUST:
        result[i] = shift(result[i], axis*LAND)
    assert tuple(i for i, p in enumerate(parts) if result[i] is not p) == IDS
    return result
