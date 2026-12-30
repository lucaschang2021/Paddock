"""Install an A526-only replacement for the nose, pickups and Halo.

The reversible layer sits after Wall and Fairing. It is not a new car.
Export exactly the changed parts, with the original local and global ids.
The optical pod has its own seat in the revised foot and bulkhead.
"""
import json
from pathlib import Path

import numpy as np

from step import build, check
from forebody_arch import CARS, trim, mass, fit
from forebody_brow_fit import inputs, spacing, KIT, fingerprint
from forebody_fairing_fit import digest, read, verify as check_fairing
from forebody_rear_package import export, reimport
from forebody_wall_fit import validated
from forebody_datum_survey import surfaces
import forebody_datum as dt

CODE = dt.CODE
TOOL = dict(study='A526 registration update',
            modules={0: 'Nose shell', 1: 'Pressure instruments', 2: 'Access fittings',
                     3: 'Optical pod', 4: 'Safety structure and returns', 5: 'Re-cut rear shrouds'})
SLEEVE = 1147
SADDLES = (1143, 1144)
CORE = tuple(sorted((0, 9, 10, *dt.SENSOR, *dt.ADJUST, *dt.SEAT, *dt.LATCH, SLEEVE)))
IDS = tuple(sorted(CORE+SADDLES))
NAME = CODE+'-Datum'
WRITERS = ('forebody_datum.py', 'forebody_datum_survey.py', 'forebody_datum_fit.py',
           'forebody_hardware.py', 'forebody_mount.py', 'forebody_joint_mesh.py',
           'forebody_sill_fit.py', 'forebody_liner_packet.py')


def writers():
    return {k: digest(Path(__file__).with_name(k)) for k in WRITERS}


def source(root, solids=None):
    files = inputs(root, CODE, solids)
    for stage in ('Under', 'Brow', 'Fairing', 'Wall', 'Sill', 'Sockets', 'Inlay'):
        receipt = root/'Checks'/(CODE+'-'+stage+'.json')
        row = read(receipt)
        if stage == 'Fairing':
            check_fairing(row, CODE, root)
        if stage == 'Wall':
            row = validated(root, CODE)['step']
        assert digest(root/row['file']) == row['sha256']
        files[row['file']] = row['sha256']
        files['Checks/'+receipt.name] = digest(receipt)
    return files


def signature(p):
    if p.kind == 'skin':
        return fingerprint(p.data[0])
    assert p.kind == 'rod'
    return fingerprint(np.concatenate([*p.data[:2], np.asarray(p.data[2:4])]))


def module(i):
    if i in SADDLES:
        return 5
    if not i:
        return 0
    if i in dt.SENSOR:
        return 1
    if i in dt.ADJUST+dt.LATCH:
        return 2
    return 3 if i in (9, 10) else 4


def mapping(parts):
    # Unrelated components added in the intervening layers retain their
    # assembly positions. The new housing replaces the Under item.
    assert len(parts)-1 == SLEEVE-16 and parts[-1].name == dt.COVER
    return {i: parts[i if i != SLEEVE else -1] for i in CORE}


def contact_review(c, old, new):
    from forebody_checks import travel, static_pairs, mesh_verify, gauge, validate_solid
    from track_nose_check import section_report
    from track_mould import basis, spline
    planned = [i for i, p in enumerate(new) if p is not old[i]]
    assert [*planned[:-1], SLEEVE] == list(CORE)
    a, n = static_pairs(c, old, planned)
    b, m = static_pairs(c, new, planned)
    assert a == b, (a-b, b-a)
    sweep = travel(c, new)
    assert sweep['poses'] == 25 and sweep['newContacts'] == 0
    margins, limits = gauge(c, new[0])
    assert min(margins[k] for k in ('Full', 'ground', 'roof', 'width', 'negative')) > 0., margins
    assert margins['radius'] > 45.
    sections = section_report(c, new[0])
    assert sections['radius950'] >= 20. and sections['radiusXA'] >= 45.
    assert sections['minimumCurvaturePerM'] > 0. and sections['flankAngleDeg'] < .0001
    keys = ('reach', 'clearanceFront', 'minimumCover', 'side', 'keel', 'crown')
    assert min(sections[k] for k in keys) > .25, sections
    # Evaluate the leading meridian of the front post instead of
    # controlling the tangent by the spacing of individual sample rings.
    poles = new[18].data[0]
    axis = (poles[:, 11]+4.*poles[:, 12]+poles[:, 13])/6.
    knots = spline(len(axis))
    k = np.linspace(knots[0], knots[-1], 221)
    velocity = basis(knots, k)[1]@axis
    theta = np.degrees(np.arctan2(velocity[:, 1], velocity[:, 0]))[:78]
    assert 53. < theta[0] < 65. and np.max(np.diff(theta)) < .4
    solids, display = {}, {}
    for j, p in mapping(new).items():
        solids[str(j)] = validate_solid(c, p)
        # The turned-under housing has coincident poles at its closure.
        # Its raw spline fan is not the delivered mesh. Re-tessellate the
        # sewn solid and also check the installed, packed runtime mesh.
        if j != SLEEVE:
            display[str(j)] = mesh_verify(p, True)
    return dict(broad=[n, m], contacts=sorted(b), sweep=sweep, margins=margins, limits=limits,
                shell=sections, postDegrees=theta.round(4).tolist(), rawMM3=solids, preview=display)

def sections(root, entry, body):
    """Check actual reopening rather than a tessellation of the input poles."""
    from forebody_contour import surface, points
    from forebody_step_join import FRONT
    base = validated(root, CODE)['step']
    rows = base['items']
    stock = reimport(root/base['file'], CARS[CODE], rows, study='Front details',
                     modules={e['sg']: FRONT[e['sg']] for e in rows})[0]
    assert rows[0]['net'] == entry['parent']
    before, after = [surface(s)[0] for s in (stock, body)]
    assert before.Bounds() == after.Bounds()
    u, _, v, end = after.Bounds()
    t = np.linspace(v, end, 4097)
    x = np.array([after.Value(u, float(a)).X() for a in t])
    i = x.argmin()
    assert np.diff(x[i:]).min() > 0
    cuts = []
    origin = entry['origin']
    for row in rows[0]['sections']:
        d = row['setback']
        pos = origin+d
        k = i+np.searchsorted(x[i:], pos)
        assert i < k < len(t)
        lo, hi = t[k-1:k+1]
        for _ in range(42):
            m = (lo+hi)*.5
            if after.Value(u, m).X() < pos:
                lo = m
            else:
                hi = m
        p, q = [points(s, m, 1024) for s in (before, after)]
        assert np.max(abs(q[:, 0]-pos)) < .00001 and np.max(abs((p-q)[:, :2])) < .00005
        hi = q[:, 2].max()-p[:, 2].max()
        lo = q[:, 2].min()-p[:, 2].min()
        assert abs(lo) < .0001 and hi > -.0001
        assert abs(np.ptp(p[:, 2])-row['new']) < .001
        cuts.append(dict(setback=d, old=np.ptp(p[:, 2]), new=np.ptp(q[:, 2]),
                         width=np.ptp(q[:, 1]), upper=hi, lower=lo))
    assert len(cuts) == 24
    entry['sections'] = cuts


def machining(c, parts):
    from forebody_hardware import create
    raw = {i: build(p, 0.) for i, p in mapping(parts).items()}
    hardware = {i: build(parts[i], 0.) for i in range(19, 25)}
    for r in raw.values():
        check(r)
    beam, _, info = create(c, parts, {17: raw[17], **hardware})
    assert info['station'] == 158. and info['cover'] > .1
    tools = {9: (0, 18, 10), 18: (0, 17), 25: (17, 18), 35: (17,), 36: (17,)}
    work = dict(raw)
    work[17] = beam[17]
    for i, indices in tools.items():
        work[i] = trim(raw[i], [raw[j] for j in indices])
        assert .08 < mass(work[i])/mass(raw[i]) < 1., i
    return dict(work=work, parts=mapping(parts), modes={i: (module(i), 0) for i in CORE},
                original=SLEEVE+1), info


def rear_guides(root):
    from forebody_sill_fit import guide
    parts, plan, stock = guide(root, CODE)
    assert tuple(sorted(k-683 for k in plan)) == SADDLES
    assert {x['rail'] for x in plan.values()} == {700}
    return plan, stock


def rear_cut(root, packet):
    # Lifting the hoop changes its approach to the rear shrouds even
    # though the four controls over each support are fixed. Re-use both
    # original outer moulds, re-cutting only the concealed seats.
    from forebody_sill_fit import machine
    layout, solids = rear_guides(root)
    for j, job in layout.items():
        i = j-683
        raw = job['row']
        part, offcuts = machine(build(raw, 0.), [solids[job['body']], packet['work'][17]])
        assert not offcuts
        packet['work'][i] = part
        packet['parts'][i] = raw
        packet['modes'][i] = (5, 0)


def rear_check(root, pieces):
    from forebody_sill_fit import meet, CUTS, POCKET
    from forebody_liner_packet import surface
    layout, solids = rear_guides(root)
    solids[700] = pieces[17]
    pairs = []
    triangulation = {}
    for j, job in layout.items():
        i = j-683
        for k in (job['body'], 700, *job['adjacent']):
            a, b = pieces[i], solids[k]
            pair = dict(pair=[i, k-683], forward=meet(a, b), reverse=meet(b, a), gap=spacing(a, b))
            assert max(abs(pair['forward']), abs(pair['reverse'])) < .001
            if k in (job['body'], 700):
                assert pair['gap'] < .005
            else:
                assert pair['gap'] > 1.
            pairs.append(pair)
        record, _, _ = surface(pieces[i], job['row'].name)
        assert not record['section'] and record['error'] < .0032
        triangulation[str(i)] = record
    # The cockpit returns also contact the beam. Test the actual
    # installed liners and headrest, not the hidden socket stocks.
    shell = {}
    for name, spec in (('Sockets', POCKET), ('Inlay', CUTS)):
        row = read(root/'Checks'/(CODE+'-'+name+'.json'))
        shell.update(reimport(root/row['file'], CARS[CODE], row['items'], **spec))
    assert len(shell) == 11
    for i, part in sorted(shell.items()):
        f, b = meet(part, pieces[17]), meet(pieces[17], part)
        assert max(abs(f), abs(b)) < .001, (i, f, b)
        pairs.append(dict(pair=[i, 17], forward=f, reverse=b))
    return dict(pairs=pairs, mesh=triangulation)


def closing(root, c, items, stock, pieces):
    from forebody_step_join import check_crown
    from forebody_joint_mesh import tessellate
    from forebody_fairing_fit import seats
    from forebody_brow import BOW, POST
    note = read(root/'Checks'/(CODE+'-Mount.json'))
    mount = reimport(root/note['file'], c, note['items'], **KIT)
    for i in (19, 20, 21, 22, 23, 24):
        assert i not in pieces
        pieces[i] = mount[i]
    for piece in pieces.values():
        check(piece)
    crown = check_crown({items[i].name: pieces[i] for i in (0, 9, 17, 18, 25)})
    assert max(q['gap'] for q in crown) < .005
    joint = seats(pieces[25], {BOW: pieces[17], POST: pieces[18], 'Housing': pieces[SLEEVE]})
    clear = {str(i): spacing(pieces[SLEEVE], pieces[i]) for i in (17, 18, 25)}
    assert .35 < clear['18'] < .8 and min(clear['17'], clear['25']) > .4
    sight = {str(i): spacing(pieces[10], pieces[i]) for i in (0, 18)}
    assert min(sight.values()) > .3
    cheek = [spacing(stock[j], pieces[k]) for j in (1145, 1146) for k in (0, 9, 10, 18)]
    assert min(cheek) > .04
    check_pairs = [(9, 10), (9, 0), (35, 17), (36, 17)]+[(17, i) for i in range(19, 25)]
    contacts = []
    for i, j in check_pairs:
        a, d = fit(pieces[i], pieces[j])
        b, e = fit(pieces[j], pieces[i])
        assert max(abs(a), abs(b)) < .001
        if j in (21, 24):
            assert min(d, e) > 10.
        else:
            assert max(d, e) < .005, (i, j, d, e)
        contacts.append(dict(pair=[i, j], forward=a, reverse=b, gap=d))
    mesh = {}
    for i in (9, 10, 17, 18, 25, 35, 36, SLEEVE):
        report, _ = tessellate(pieces[i], items[i].name)
        assert not report['fallbackCount'] and not report['section'] and report['error'] < .0032, i
        mesh[str(i)] = report
    return dict(crown=crown, joints=joint, clear=clear, sight=sight, cheek=cheek,
                contacts=contacts, mesh=mesh, rear=rear_check(root, pieces))


def candidate(root, staged, trial):
    print('Measure before cutting', flush=True)
    c, prior, new = surfaces(root)
    a, b = mapping(prior), mapping(new)
    stock = {}
    files = source(root, stock)
    contacts = None if trial else contact_review(c, prior, new)
    print('Machine, close and export', len(IDS), 'parts', flush=True)
    packet, info = machining(c, new)
    rear_cut(root, packet)
    entries = export(staged, c, packet, **TOOL)
    for row in entries:
        i = row['local']
        if i in SADDLES:
            row.update(parent=files[CODE+'-Sill.step'], net=signature(packet['parts'][i]))
        else:
            row.update(parent=signature(a[i]), net=signature(b[i]))
        assert row['parent'] != row['net'] and row['replace']
    entries[0]['origin'] = float(new[0].data[0][:, :, 0].min())
    print('Reimport and gauge sections', flush=True)
    actual = reimport(staged, c, entries, **TOOL)
    sections(root, entries[0], actual[0])
    print('Measure seating and tessellation', flush=True)
    assembly = closing(root, c, b, stock, actual)
    result = dict(code=CODE, file=NAME+'.step', sha256=digest(staged), authors=writers(),
                  inputs=files, items=entries, details=contacts, assembly=assembly,
                  seat=info, fit=dt.placements(prior[0], new[0]))
    return json.loads(json.dumps(result, allow_nan=False))


def verify(row, root, *, staged=None, trial=False):
    assert row['code'] == CODE and row['file'] == NAME+'.step'
    path = root/row['file'] if staged is None else staged
    assert digest(path) == row['sha256'] and row['inputs'] == source(root)
    assert row['authors'] == writers() and row['seat']['station'] == 158.
    assert [q['local'] for q in row['items']] == list(IDS)
    by_id = {}
    for q in row['items']:
        i = q['local']
        assert q['sg'] == module(i) and q['id'] == i+683 and q['replace']
        assert q['parent'] != q['net'] and q['volume'] > 0.
        assert q['reopenVolumeDelta'] < max(.002, 2.e-6*q['volume'])
        by_id[i] = q
    for i, stage in ((0, 'Wall'), (18, 'Brow'), (25, 'Fairing'), (SLEEVE, 'Under')):
        r = read(root/'Checks'/(CODE+'-'+stage+'.json'))
        parent, = [x for x in r.get('step', r)['items'] if x['local'] == i]
        assert by_id[i]['parent'] == parent['net'] and by_id[i]['title'] == parent['title']
    sections = by_id[0]['sections']
    assert len(sections) == 24 and max(abs(r['lower']) for r in sections) < .0001
    assert 45. < max(r['upper'] for r in sections) < 56.
    proof = row['assembly']
    assert len(proof['crown']) == 5 and len(proof['contacts']) == 10
    for r in proof['crown']+proof['contacts']:
        assert max(abs(r['forward']), abs(r['reverse'])) < .001
        assert r['gap'] > 10. if r['pair'][1] in (21, 24) else r['gap'] < .005
    assert min(proof['sight'].values()) > .3 and min(proof['cheek']) > .04
    assert .35 < proof['clear']['18'] < .8 and min(proof['clear'].values()) > .35
    assert len(proof['rear']['pairs']) == 21 and len(proof['rear']['mesh']) == 2
    for r in proof['rear']['pairs']:
        assert max(abs(r['forward']), abs(r['reverse'])) < .001
    original = read(root/'Checks'/(CODE+'-Sill.json'))
    for prev in original['items']:
        r = by_id[prev['local']]
        assert r['parent'] == original['sha256'] and r['title'] == prev['title']
        assert 1. < r['volume']/prev['volume'] < 1.01
    assert len(proof['mesh']) == 8
    for j, r in proof['mesh'].items():
        assert not r['fallbackCount'] and not r['section'] and r['error'] < .0032
        assert abs(r['exact']/by_id[int(j)]['volume']-1.) < .0000021
    if not trial:
        d = row['details']
        assert d['sweep']['poses'] == 25 and d['sweep']['newContacts'] == 0
        assert len(d['contacts']) > 25 and len(d['rawMM3']) == len(CORE)
        assert min(d['margins'][k] for k in ('Full', 'ground', 'roof', 'width', 'negative')) > 0.
        assert len(d['postDegrees']) == 78 and max(np.diff(d['postDegrees'])) < .401


def issue(root, exchange, *, trial=True):
    asset = root/(NAME+'.step')
    record = root/'Checks'/(NAME+'.json')
    if asset.exists() or record.exists():
        row = read(record)
        verify(row, root)
        return row
    staged = exchange/'Datum.pending.step'
    mark = record.with_suffix('.pending')
    assert __debug__ and root.name == 'Forebody' and exchange.name == 'exchange'
    assert all(p.resolve() == p and not p.exists() and not p.is_symlink()
               for p in (asset, record, staged, mark))
    with staged.open('xb'):
        pass
    try:
        row = candidate(root, staged, trial)
        verify(row, root, staged=staged, trial=trial)
        if not trial:
            with mark.open('x', encoding='utf8') as f:
                json.dump(row, f, indent=1, allow_nan=False)
            assert read(mark) == row and not asset.exists() and not record.exists()
            staged.rename(asset)
            try:
                mark.rename(record)
            finally:
                if not record.exists():
                    assert not staged.exists() and digest(asset) == row['sha256']
                    asset.rename(staged)
        return row
    finally:
        for p in (staged, mark):
            if p.is_file() and not p.is_symlink() and p == p.resolve():
                p.unlink()


def install(root, parts, files, swaps, targets, nose):
    """Install only signed changes, at the correct prior assembly stage."""
    note = root/'Checks'/(NAME+'.json')
    row = read(note)
    verify(row, root)
    assert all(files[k] == h for k, h in row['inputs'].items())
    patch = reimport(root/row['file'], CARS[CODE], row['items'], **TOOL)
    assert set(patch) == set(IDS)
    for item in row['items']:
        i, j = item['id'], item['local']
        part = parts[i]
        assert (part.name, part.group, part.material) == (item['part'], item['group'], item['material'])
        assert (i in swaps) == (j in (0, 9, *dt.SEAT, *SADDLES, SLEEVE))
        if not j:
            assert i == nose['id'] and nose['net'] == item['parent']
            nose.update(wallNet=nose['net'], net=item['net'], datum=item['title'])
        swaps[i] = patch[j]
        targets[i] = item['volume']
    files[row['file']] = row['sha256']
    files['Checks/'+note.name] = digest(note)
    return dict(ids=[r['id'] for r in row['items']], poses=row['details']['sweep']['poses'],
                version=digest(note), clearance=row['assembly']['sight'])
