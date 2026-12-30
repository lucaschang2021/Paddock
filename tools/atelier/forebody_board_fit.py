"""Issue and verify the small floor-board tool sets, in full vehicle coordinates."""
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path

import numpy as np
from forebody_wall_fit import setup, inputs, digest, read
from forebody_board import (raw_tools, clearance, source, certified_minimum,
                            ENDS, LIMITS, select, PLANE)
from forebody_front_package import fingerprint

KIT = dict(study='Floor board fit', modules={0: 'Floor boards', 1: 'Board returns', 2: 'Rebated stays'})
REFERENCE = 'FIA 2026 C, i21, Appendix C2, section 7, p.208'


def tools(car, base):
    from forebody_wake import revised
    parts = revised(car, base)
    return parts, raw_tools(car, parts)


def solid(cut):
    """Closed periodic transverse section with the original planar caps."""
    from step import (skin_surface, planar, BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing,
                      TopAbs_SHELL, shapes, BRep_Tool, BRepBuilderAPI_MakeSolid,
                      BRepLib, check)
    panel = cut.final
    surface = skin_surface(panel.c, 0., custom_knots=panel.t)
    join = BRepBuilderAPI_Sewing(1.e-5)
    join.Add(BRepBuilderAPI_MakeFace(surface, 1.e-7).Face())
    for t in surface.Bounds()[2:]:
        join.Add(planar(surface.VIso(t)))
    join.Perform()
    shell, = shapes(join.SewedShape(), TopAbs_SHELL)
    assert BRep_Tool.IsClosed_s(shell)
    from OCP.TopoDS import TopoDS
    body = BRepBuilderAPI_MakeSolid(TopoDS.Shell(shell)).Solid()
    assert BRepLib.OrientClosedSolid_s(body)
    assert check(body) > 100.
    return body


def read_bull(root):
    from forebody_rear_package import reimport
    from forebody_wake_cut import data, GROUPS, CAR
    prior = data(root)
    return reimport(root/prior['file'], CAR, prior['items'], **GROUPS)


def machine(parts, blanks):
    from forebody_wake_cut import LOCAL, fitting, trim, studs, build, shank
    # Only the aft support needs a new rebate. Preserve unaltered screw
    # axes, sleeves and the two original forward webs as independent solids.
    for i, sign in zip(LOCAL, (1., -1.), strict=True):
        tools = []
        for j, x, y, d, start, face in studs(i):
            bore, spot, *_ = fitting(x, y, sign, d, start, face)
            tools.extend((bore, spot))
        f = 464 if sign > 0 else 509
        upper = blanks[i]
        fixed = [build(parts[k], 0.) for k in (426, f, i-1)]
        fixed.extend([blanks[i-2], upper])
        web = build(shank(parts[i+5], sign, 5), 0.)
        blanks[i+5] = trim(trim(web, fixed), tools[-2:])
        blanks[i] = trim(upper, tools)


def parked(root, parts, installed):
    from forebody_wake_cut import LOCAL, build, inspect
    work = read_bull(root)
    fixed = {j: build(parts[j], 0.) for j in (426, 464, 509)}
    for i in LOCAL:
        assert i+5 in installed and i in installed and i-2 in installed
        work[i], work[i+5] = installed[i], installed[i+5]
        fixed[i-2] = installed[i-2]
        fixed[i-1] = build(parts[i-1], 0.)
    return inspect(work, fixed)


def parent(root, code):
    names = [code+'.step']
    if code == 'RB22':
        names += ['RB22-Wake.step', 'Checks/RB22-Wake.json']
    return {k:digest(root/k) for k in names}


def authors():
    return {k:digest(Path(__file__).with_name(k)) for k in
            ('track_boards.py', 'forebody_lower.py', 'forebody_board.py',
             'forebody_wake.py', 'forebody_wake_cut.py', 'forebody_board_fit.py')}


def check_one(body):
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    from forebody_rear_package import volume
    si = BOPAlgo_CheckerSI()
    si.AddArgument(body)
    si.SetLevelOfCheck(5)
    si.SetRunParallel(False)
    si.SetNonDestructive(True)
    si.Perform()
    assert not si.HasErrors() and si.DS().Interferences().Extent() == 0
    return volume(body)


def measure(car, parts, jobs):
    code = car.code.replace(' ', '-')
    results = {}
    for i, rank, side in select(code, parts, True):
        a = source(parts[i])
        b = jobs[i].final if i in jobs else a
        q = certified_minimum(car.front, b, 3)
        assert q.min() > .21, (code, i, q)
        # A dense measurement for describing the original visible error,
        # separate from the Bernstein hull bound used to accept a part.
        from dataclasses import replace
        from geometry import sample
        net = parts[i].data[0]
        old = sample(replace(parts[i], data=(net, 120, 12)))[0].reshape(-1, 3)
        before = clearance(car.front, old).min(0)
        assert (before.min() < -.01) == (i in jobs), (code, i, before)
        note = dict(rank=rank, sign=side, changed=i in jobs, peak=np.minimum(before, 0.).round(6).tolist(),
                    lowerBounds=q.round(6).tolist(), original=fingerprint(net), net=fingerprint(b.c),
                    knots=fingerprint(b.t))
        if i in jobs:
            obj = jobs[i]
            check = obj.map(old)
            shift = check-old
            assert not np.any(shift[:, 1]) and clearance(car.front, check).min() > .20
            note.update(axial=float(abs(shift[:, 0]).max()), lateral=float(abs(shift[:, 2]).max()),
                        derivative=float(obj.jacobian.min()), ends=obj.ends)
        results[str(i)] = note
    assert len(results) % 2 == 0
    return results


def probe(car, base, revised):
    from forebody_checks import static_pairs
    ids = [i for i, (old, new) in enumerate(zip(base, revised, strict=True)) if old is not new]
    if not ids:
        return dict(contacts=[], candidates=0)
    old, _ = static_pairs(car, base, ids)
    new, count = static_pairs(car, revised, ids)
    if old != new:
        raise ValueError((car.code, 'board neighbour change', sorted(new-old), sorted(old-new)))
    return dict(contacts=sorted(new), candidates=count)


def qualify(folder, code, output):
    from forebody_board_live import mapped
    from forebody_rear_package import export, reimport
    from forebody_checks import number
    car, _, base, _ = inputs(folder, code)
    parts, jobs = tools(car, base)
    proof = measure(car, parts, jobs)
    meta = dict(code=code, authors=authors(), origin=parent(folder, code), envelope=REFERENCE,
                order=LIMITS, datum=PLANE, controls=proof, file=None, items=[])
    if not jobs:
        assert code == 'W17'
        return json.loads(json.dumps(meta, default=number, allow_nan=False))
    solids = {i:solid(tool) for i, tool in jobs.items()}
    if code == 'RB22':
        machine(parts, solids)
    else:
        requested = parts.copy()
        for i, tool in jobs.items():
            requested[i] = mapped(parts[i], tool)
        meta['static'] = probe(car, parts, requested)
    kit = options(code)
    modes = {}
    for i in solids:
        k = 2 if i not in jobs else int(parts[i].name == 'Wake return')
        modes[i] = (k, ('Vane', 'Leading return', 'Aft stay')[k])
    packet = dict(work=solids, parts=parts, modes=modes, original=len(base))
    items = export(output, car, packet, **kit)
    restored = reimport(output, car, items, **kit)
    for row in items:
        i = row['local']
        mass = check_one(restored[i])
        assert row['replace'] and abs(mass-row['volume']) < max(.002, row['volume']*.000002)
        row.update(baseline=fingerprint(parts[i].data[0]),
                   net=proof[str(i)]['net'] if i in jobs else seat_digest(i, parts, jobs))
    for i, a in enumerate(items[:len(items)//2]):
        b = items[i+len(items)//2]
        assert a['part'] == b['part'] and abs(a['volume']/b['volume']-1.) < .00001
    if code == 'RB22':
        meta['seats'] = parked(folder, parts, restored)
    meta.update(file=code+'-Board.step', sha256=digest(output), items=items)
    return json.loads(json.dumps(meta, default=number, allow_nan=False))


def options(code):
    kit = dict(KIT)
    use = {0}
    if code in ('SF-26', 'MCL40'):
        use.add(1)
    if code == 'RB22':
        use.add(2)
    kit['modules'] = {i: t for i, t in KIT['modules'].items() if i in use}
    return kit


def seat_digest(i, parts, jobs):
    assert i in (561, 572)
    return sha256((fingerprint(parts[i].data[0])+fingerprint(jobs[i-7].final.c)
                   +fingerprint(jobs[i-5].final.c)).encode()).hexdigest()


def verify(folder, data):
    code = data['code']
    assert data['authors'] == authors() and data['origin'] == parent(folder, code)
    changed = {int(i) for i, row in data['controls'].items() if row['changed']}
    assert all(min(row['lowerBounds']) > .2 for row in data['controls'].values())
    assert len(changed) == len(ENDS[code])*2
    if code == 'W17':
        assert not data['items'] and not data['file']
        return
    assert data['file'] == code+'-Board.step' and data['sha256'] == digest(folder/data['file'])
    if code == 'RB22':
        changed.update([561,572])
        assert data['seats']['maxOverlap'] < .001
    assert changed == {item['local'] for item in data['items']}


def run(root, work, code, trial):
    dest = root/(code+'-Board.step')
    receipt = root/'Checks'/(code+'-Board.json')
    output = work.parent/'shared'/'exchange'/'Board.pending.step'
    mark = receipt.with_suffix('.pending')
    assert all(not p.is_symlink() and p.resolve() == p for p in (dest, receipt, mark, output))
    assert not mark.exists() and not output.exists()
    if receipt.is_file():
        verify(root, read(receipt))
        print('Current', code, flush=True)
        return
    assert not dest.exists()
    try:
        if ENDS[code]:
            with output.open('xb'):
                pass
        data = qualify(root, code, output)
        print(code, len(data['items']), 'components', len(data['controls']), 'envelopes',
              min(min(v['lowerBounds']) for v in data['controls'].values()), 'mm', flush=True)
        if trial:
            return
        with mark.open('x', encoding='utf8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1, allow_nan=False)
        assert read(mark) == data
        if data['items']:
            assert not dest.exists()
            output.rename(dest)
        try:
            verify(root, data)
            assert not receipt.exists()
            mark.rename(receipt)
        except BaseException:
            if data['items'] and not receipt.exists() and digest(dest)==data['sha256']:
                dest.rename(output)
            raise
    finally:
        for temp in (output, mark):
            if temp.is_file() and temp.resolve() == temp and not temp.is_symlink():
                temp.unlink()


if __name__ == '__main__':
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('cars', nargs='+', choices=list(ENDS))
    parser.add_argument('--trial', action='store_true')
    opts = parser.parse_args()
    root, work = opts.root.resolve(), opts.work.resolve()
    assert root.name == 'Forebody' and work.name == 'latest' and __debug__
    setup(root)
    for code in (opts.cars or ENDS):
        run(root, work, code, opts.trial)
