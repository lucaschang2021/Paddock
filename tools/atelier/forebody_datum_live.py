"""Re-machine the exposed A526 post and camera after registration.

Other constructors do not enter this path. Keep the existing local indices,
rear sockets, service kits and protected stock, including the cockpit rim.
"""
from dataclasses import replace
import numpy as np

from forebody_datum import CODE, SEAT, fitted
from forebody_brow import apply_to
from forebody_fairing import rolled
from forebody_live_mesh import beam, wrap, CLEARANCE
from forebody_live_seats import Bench, PLAN

# margin and simplification tolerance, native millimetres
CUT = {9: (.165, .088), 18: (.205, .127), 25: (.213, .274),
       35: (.118, .242)}


def blanks(stock, finished):
    items = finished.copy()
    for i in (*SEAT, 9):
        assert items[i].kind == 'installed' and items[i].name == stock[i].name
        items[i] = stock[i]
    items = apply_to(CODE, items)
    items[25] = rolled(CODE, items[18], items[25])
    # Under has already selected its visible, non-collinear closure poles.
    assert items[-1].packed_fan and len(items) == 1148
    return fitted(CODE, items)


def setup(parts):
    layout = parts.copy()
    layout[17] = beam(CODE, parts, *CLEARANCE[CODE])
    # Increase *input* sampling around the radiused flanks before
    # cutting the thin vane. The final size still fits the phone budget.
    for i in (35, 36):
        net, axial, around = parts[i].data
        assert (axial, around) == (3, 1)
        layout[i] = replace(parts[i], data=(net, axial, 2))
    return layout, Bench(layout, {17: parts[17]})


def update(stock, finished):
    raw = blanks(stock, finished)
    layout, bench = setup(raw)
    result = layout.copy()
    for i, (margin, tol) in CUT.items():
        mesh = bench.machine(i, PLAN[CODE][i][0], margin, tol)
        result[i] = wrap(raw[i], mesh)
    # Mill the two handed copies with one toolpath. Independent
    # decimation introduces asymmetric breaks at the tips. Verify both
    # full pole arrays before reflecting the normals and winding.
    a, b = [raw[i].data[0] for i in (35, 36)]
    mirror = np.array([1., 1., -1.])
    assert raw[35].material == raw[36].material and raw[35].group == raw[36].group
    assert min(np.max(abs(np.roll(b[:, ::-1], k, axis=1)-a*mirror))
               for k in range(a.shape[1])) < 1.e-5
    vertices, faces = result[35].data
    v = vertices.copy()
    v[:, (2, 5)] *= -1.
    result[36] = wrap(raw[36], (v, faces[:, [0, 2, 1]].copy()))
    # These outer saddles are a subtractive fit to the new rail.
    # Cut against the unmachined cockpit walls. Keep the two original
    # moulds and change their hidden pockets only.
    from forebody_heel_live import saddle, body, inflate, packed_part, part_mesh
    for i, index, sign, pad, gap, tol in ((1143, 102, -1, .264, .237, .105),
                                         (1144, 210,  1, .238, .211, .105)):
        assert stock[index].name == 'Cockpit shoulder rail'
        mould = saddle(CODE, sign)
        assert result[i].name == mould.name
        shell = body(part_mesh(mould))-body(inflate(part_mesh(stock[index]), pad))
        finished = shell-body(bench.blank(17, gap))
        main, *chips = sorted(finished.decompose(), key=lambda q: -q.volume())
        assert sum(abs(t.volume()) for t in chips) < 25.
        result[i] = packed_part(mould, main, tol, 36.)
    return result
