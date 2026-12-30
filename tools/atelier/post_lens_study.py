"""Measured lower leading edges of the Mercedes and Aston Martin Halo posts."""
from dataclasses import replace
import numpy as np


# Leading XY pole offsets only, model mm. Preserve heel, insert, section
# widths and rear points. Blend from windward pole 12 to inboard pole 4.
# Height and X move together so the section stays planar. Moving X alone
# produced an extra inflection at the base on the AMR26.
_DELTAS = {
    "mercedes": ((-.9, -2.), (-2.5, -.1), (4., 2.9)),
    "aston_martin": ((1.3, 1.96), (-3.4, -2.71), (3.1, 2.42)),
}
_BASE = {
    "mercedes": ((-912.777, 670.354), (-846.195, 725.053), (-798.400, 762.182)),
    "aston_martin": ((-995.485, 681.479), (-940.577, 752.205), (-883.600, 800.428)),
}


def apply(car, parts):
    """Return a shallow list copy. Replace only the changed post and its net."""
    result = list(parts)
    if car.id not in _DELTAS:
        return result
    i, = (i for i, part in enumerate(result) if part.name == "Halo post")
    post = result[i]
    old = post.data[0]
    if old.shape != (14, 16, 3):
        raise ValueError("Expected fitted Track post")
    shift = np.asarray(_DELTAS[car.id])
    original = np.asarray(_BASE[car.id])
    leading = old[2:5, 12, :2]
    if np.max(abs(leading - original - shift)) < .002:
        return result
    if np.max(abs(leading - original)) >= .002:
        raise ValueError("Expected the installed lower blade, not an earlier post")
    new = old.copy()
    for irow, delta in enumerate(shift, start=2):
        x = old[irow, :, 0]
        weight = (x[4] - x) / (x[4] - x[12])
        new[irow, :, :2] += weight[:, None] * delta
    result[i] = replace(post, data=(new, *post.data[1:]))
    return result
