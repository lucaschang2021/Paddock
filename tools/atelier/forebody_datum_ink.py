"""Transport the A526 print in material coordinates.

The upper bow, forward leg and small return have different displacement
fields. Use the same bicubic station and circumferential parameter for
both nets. A constant translation would miss both rear feet and distort
the lettering on the front leg.
"""
from dataclasses import replace
import numpy as np
from scipy.spatial import cKDTree

from geometry import sample
from track_mould import basis, spline


def coordinates(net, v, u):
    """Tensor product cubic patches, including periodic seam derivatives."""
    base = np.floor(u)
    f = (u-base)[:, None]
    a = np.hstack(((1-f)**3, 4-6*f*f+3*f**3, 1+3*f+3*f*f-3*f**3, f**3))/6.
    b = np.hstack((-(1-f)**2, 3*f*f-4*f, 1+2*f-3*f*f, f*f))/2.
    ring = (base.astype(int)[:, None]+np.arange(-1, 3)) % net.shape[1]
    t, dt = basis(spline(len(net)), v)
    first = np.minimum(v.astype(int), len(net)-4)
    ids = first[:, None]+np.arange(4)
    at = (np.arange(len(ids))[:, None], ids)
    block = net[ids[:, :, None], ring[:, None, :]]
    rows = np.einsum('ijkm,ij->ikm', block, t[at])
    return (np.einsum('ijm,ij->im', rows, a),
            np.einsum('ijkm,ij,ik->im', block, dt[at], a),
            np.einsum('ijm,ij->im', rows, b))


def pullback(original, adjusted, points):
    before, current = original.data[0], adjusted.data[0]
    delta = before-current
    assert before.shape == current.shape and not original.seams and not adjusted.seams
    assert not adjusted.section_samples and not original.section_samples
    axial, radial = 20, 8
    nu = len(current)-3
    ring = current.shape[1]
    grid = sample(replace(adjusted, data=(current, axial, radial)))[0]
    assert grid.shape == (nu*axial+1, ring*radial, 3)
    samples = grid.reshape(-1, 3)
    tree = cKDTree(samples)
    errors, offsets = [], []
    norm = lambda a, b: np.einsum('ij,ij->i', a, b)
    for start in range(0, len(points), 4096):
        p = points[start:start+4096]
        distance, near = tree.query(p)
        a, b = np.unravel_index(near, grid.shape[:2])
        v, u = a/axial, b/radial
        first = coordinates(current, v, u)[0]
        assert np.max(abs(first-samples[near])) < 1.e-7
        # The tessellator emits boundary samples on trimmed faces and a
        # small number of planar cap points. Keep the best constrained
        # foot on the source patch and leave the cap's local offset intact.
        best = np.column_stack((distance, v, u))
        for _ in range(7):
            x, dv, du = coordinates(current, v, u)
            residual = p-x
            aa, bb, ab = norm(dv, dv), norm(du, du), norm(dv, du)
            av, bu = norm(dv, residual), norm(du, residual)
            det = np.maximum(aa*bb-ab*ab, 1.e-16)
            v = np.clip(v+np.clip((bb*av-ab*bu)/det, -.23, .23), 0., nu)
            u = (u+np.clip((aa*bu-ab*av)/det, -.39, .39)) % ring
            error = np.linalg.norm(coordinates(current, v, u)[0]-p, axis=1)
            better = error < best[:, 0]
            best[better] = np.column_stack((error, v, u))[better]
        errors.extend(best[:, 0])
        offsets.append(coordinates(delta, best[:, 1], best[:, 2])[0])
    residual = np.array(errors)
    correction = np.vstack(offsets)
    lo, hi = delta.min((0, 1)), delta.max((0, 1))
    assert np.all((correction >= lo-1.e-7) & (correction <= hi+1.e-7))
    assert np.isfinite(correction).all()
    return correction, residual


def marks(i, position, old, new):
    pts = position[:, [0, 2, 1]]*[1., 1., -1.]
    if i in (17, 18):
        correction, residual = pullback(old[i], new[i], pts)
    else:
        assert i == 25
        delta = old[i].data[0]-new[i].data[0]
        assert np.max(abs(delta-delta[0, 0])) < 1.e-8
        correction = np.broadcast_to(delta[0, 0], pts.shape)
        residual = np.zeros(len(pts))
    values = correction[:, [0, 2, 1]]*[.001, -.001, .001]
    proof = dict(points=len(pts), maximum=float(residual.max()),
                 p99=float(np.percentile(residual, 99)), withinMM=int((residual < .01).sum()),
                 low=values.min(0).tolist(), high=values.max(0).tolist())
    # Newly cut sockets do not lie on the external parameter surface.
    # The rear clamping holes are fixed. The upper bed fits the raised
    # bow, and the bottom of the foot is machined to the bulkhead.
    if i == 17:
        assert np.all(pts[residual >= .01, 0] > 110.)
        print_area = pts[:, 0] < 0.
    elif i == 18:
        # Keep this window identical to the signed 62 x 52 mm heel film.
        from forebody_brow_art import POST
        _, x, h, w, height, *_ = POST['A526']
        q = pts+correction
        print_area = (abs(q[:, 0]+x) < .5*w) & (abs(q[:, 1]-h) < .5*height) & (abs(q[:, 2]) < 33.)
    else:
        print_area = np.ones(len(pts), bool)
    assert print_area.sum() > 300 and np.max(residual[print_area]) < .001
    proof.update(marked=int(print_area.sum()), printResidualMM=float(residual[print_area].max()))
    print('Paint field', i, proof, flush=True)
    return values.astype('<f', order='C'), proof
