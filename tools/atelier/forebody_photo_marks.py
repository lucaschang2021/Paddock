"""Reference-specific T-cam finishes for the two daylight exposures.

Image coordinates in the archived 1380 x 920 photo cells. Choose a patch
on the centre band or the visible end disc, independently of the projection
of the model. Do not register geometry by these hand measurements.
Last value: 0 = black, 1 = fluorescent yellow.
"""
MARKS = {
    'W17': ((590, 44, 0), (1020, 205, 1)),
    'SF-26': ((766, 245, 1), (688, 186, 1)),
    'MCL40': ((860, 260, 0), (580, 214, 0)),
    'RB22': ((748, 253, 0), (442, 204, 0)),
    'AMR26': ((727, 215, 1), (574, 178, 0)),
    'A526': ((880, 20, 0), (458, 184, 1)),
    'FW48': ((687, 255, 1), (975, 217, 0)),
    'VCARB-03': ((740, 211, 1), (610, 201, 0)),
    'VF-26': ((614, 224, 0), (495, 202, 1)),
    'R26': ((525, 208, 1), (763, 157, 0)),
    'MAC-26': ((606, 253, 0), (697, 177, 1)),
}
SWAPS = tuple(c for c, (a, b) in MARKS.items() if a[-1] != b[-1])
