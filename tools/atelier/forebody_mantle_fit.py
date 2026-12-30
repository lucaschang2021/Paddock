"""Re-cut three W17 shells on the driver's actual mounts, then read STEP back."""
import json
from pathlib import Path
import numpy as np

from forebody_wall_fit import setup, read, digest
from forebody_mantle import PANELS, changes
from forebody_front_package import fingerprint
from forebody_board_fit import check_one

CODE = 'W17'
KIT = dict(study='Engine cover registration', modules={0:'Side shells', 1:'Engine cover'})


def authors():
    return {f:digest(Path(__file__).with_name(f)) for f in (
        'forebody_mantle.py', 'forebody_mantle_fit.py', 'forebody_socket_fit.py',
        'forebody_board_fit.py', 'forebody_machine.py', 'forebody_rear_package.py')}


def cutters(car):
    """Original link and shaft diameters. Same datums as the main rear assembly."""
    from forebody_machine import axis, unit, tube
    for sign in (-1, 1):
        p, q = axis(car, sign)
        u = unit(q-p)
        seat = np.array([1491., 417., sign*78.])
        yield tube(seat+unit(seat-p)*15., p+unit(p-seat)*23., 23.2)
        yield tube(p-u*19., p+u*330., 24.)


def certify(car, stock, parts, prefix):
    from forebody_machine import overlap, broad, overlap_box
    from forebody_rear_package import volume
    inspection = []
    for i, s in parts.items():
        vv = check_one(s)
        if i in PANELS[:2]:
            # Prove the whole return stops ahead of the cutters in X.
            hi = broad(s)[1, 0]
            assert hi < 1320.
        for tool in cutters(car):
            occupied = overlap(s, tool) if overlap_box(s, tool) else 0.
            assert occupied < .001, (i, occupied)
            inspection.append(float(occupied))
        assert vv > 5.e7 and abs(vv/volume(stock[i])-1.) < .25
    print(prefix, len(inspection), 'rear envelope checks', max(inspection), flush=True)
    return inspection


def produce(root, tmp):
    from forebody_checks import number
    from forebody_rear_package import export, reimport
    from forebody_machine import CARS, cut, build, specific
    from forebody_socket_fit import prepare, fit, inspect
    car = CARS[CODE]
    original = specific(car)
    jobs = changes(original)
    ref = read(root/'Checks/W17-Mount.json')
    items, stock, files, possible, tools = prepare(root, CODE, ref)
    parents = {k:digest(root/k) for k in ('W17-Sockets.step', 'Checks/W17-Sockets.json',
                                           'W17-Rear.step', 'Checks/W17-Rear.json')}
    sockets = read(root/'Checks/W17-Sockets.json')
    assert sockets['sha256'] == parents[sockets['file']]
    assert sockets['source'] == files
    library = {r['local']:r for r in sockets['items']}
    bodies, details = {}, {}
    for i, job in jobs.items():
        assert np.array_equal(items[i].data[0], original[i].data[0])
        blank = build(job, 0)
        if i == 171:
            for idx, cutter in enumerate(cutters(car)):
                blank = cut(blank, cutter, 'Return '+str(idx))
        stock[i] = blank
        bodies[i], details[i] = fit(CODE, i, items, stock, tools(i))
        assert details[i]['order'] == library[i]['order']
        print('Seat', i, details[i]['order'], flush=True)
    packet = dict(work=bodies, parts=original, original=len(original),
                  modes={i:(int(i==171), 0) for i in jobs})
    labels = export(tmp, car, packet, **KIT)
    actual = reimport(tmp, car, labels, **KIT)
    assert sorted(actual) == list(PANELS)
    tunnel = certify(car, stock, actual, 'Read-back')
    for row in labels:
        i = row['local']
        row.update(details[i])
        row.update(inspect(CODE, i, actual[i], items, stock, possible[i]))
        row.update(baseline=fingerprint(original[i].data[0]), net=fingerprint(jobs[i].data[0]),
                   predecessor=library[i]['volume'])
        assert row['id']==library[i]['id'] and row['replace']
    count = sum(len(r['after']) for r in labels)
    assert count == 13 and abs(labels[0]['volume']/labels[1]['volume']-1.) < .000002
    print('Checked', count, 'cockpit seats', flush=True)
    report = dict(code=CODE, authors=authors(), origin={**files, **parents}, shafts=tunnel,
                  file='W17-Mantle.step', sha256=digest(tmp), items=labels)
    return json.loads(json.dumps(report, default=number, allow_nan=False))


def verify(root, report):
    assert report['code']==CODE and report['authors']==authors()
    assert report['file']=='W17-Mantle.step' and digest(root/report['file'])==report['sha256']
    assert [row['local'] for row in report['items']]==list(PANELS)
    assert len(report['shafts'])==12 and max(report['shafts']) < .001
    assert max(v for r in report['items'] for v in r['after'].values()) <= .001
    assert all(digest(root/f)==h for f,h in report['origin'].items())


def run(root, work, trial):
    dest = root/'W17-Mantle.step'
    receipt = root/'Checks/W17-Mantle.json'
    output = work.parent/'shared'/'exchange'/'Mantle.pending.step'
    mark = receipt.with_suffix('.pending')
    assert all(not p.is_symlink() and p.resolve() == p for p in (dest, receipt, mark, output))
    assert not mark.exists() and not output.exists()
    if receipt.is_file():
        verify(root, read(receipt))
        return
    assert not dest.exists()
    try:
        with output.open('xb'):
            pass
        data = produce(root, output)
        if trial:
            return
        with mark.open('x', encoding='utf8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1, allow_nan=False)
        assert read(mark)==data and not dest.exists()
        output.rename(dest)
        try:
            verify(root, data)
            assert not receipt.exists()
            mark.rename(receipt)
        except BaseException:
            if not receipt.exists() and digest(dest)==data['sha256']:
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
    parser.add_argument('--trial', action='store_true')
    opts = parser.parse_args()
    root, work = opts.root.resolve(), opts.work.resolve()
    assert root.name == 'Forebody' and work.name == 'latest' and __debug__
    setup(root)
    run(root, work, opts.trial)
