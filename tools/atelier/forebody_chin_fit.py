"""Round trip the A526 terminal shell and register its unchanged neighbours.

All sections are measured on the imported STEP at identical chassis X.
The offsets are local to the nose. Later control rings, the cockpit and the
wing motion are references, never fit variables.
"""
from pathlib import Path
import json
import sys

import numpy as np

if __name__ == '__main__':
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()/'Source'))

from forebody_arch import CARS, fit, mass, trim
from forebody_chin import CODE, IDS, GUIDES, CUTS, LAND, apply
from forebody_datum import placements
from forebody_datum_fit import signature, TOOL as PRIOR, verify as check_prior
from forebody_datum_survey import surfaces
from forebody_rear_package import export, reimport
from forebody_wall_fit import digest, read
from step import build, check

HERE = Path(__file__).resolve().parent
NAME = 'A526-Chin'
BASE = 'Checks/A526-Datum.json'


def authors():
    return {file: digest(HERE/file) for file in (
        'forebody_chin.py', 'forebody_chin_fit.py', 'forebody_chin_survey.py',
        'forebody_datum.py', 'forebody_datum_fit.py', 'forebody_datum_survey.py',
        'forebody_cap_trials.py', 'forebody_checks.py')}


def measure(c, old, new):
    from forebody_checks import static_pairs, travel, mesh_verify, gauge, validate_solid, bridges
    from track_nose_check import section_report
    a, n = static_pairs(c, old, IDS)
    b, m = static_pairs(c, new, IDS)
    assert a == b, (a-b, b-a)
    for i in (975, 978, 992):
        assert any(s.startswith('0 ') and f' / {i} ' in s for s in b)
        assert new[i] is old[i]
    sweep = travel(c, new)
    assert sweep['poses'] == 25 and sweep['newContacts'] == 0
    margins, limits = gauge(c,new[0])
    assert min(margins.values()) > 0. and margins['radius'] > 45.
    shell = section_report(c, new[0])
    assert shell['minimumCurvaturePerM'] > 0 and shell['flankAngleDeg'] < .0001
    assert shell['radius950'] >= 20. and shell['radiusXA'] >= 45.
    pack = bridges(c, new)
    for state in pack.values():
        assert state['faces']['zero'] == state['faces']['reversed'] == 0
    keys = ('reach', 'clearanceFront', 'minimumCover', 'side', 'keel', 'crown')
    for item in [shell, *(s['limits'] for s in pack.values())]:
        assert min(item[k] for k in keys) > .25, item
    exact = {str(i): validate_solid(c, new[i]) for i in IDS}
    mesh = {str(i): mesh_verify(new[i], True) for i in IDS}
    return dict(candidates=[n,m], contacts=sorted(b), sweep=sweep, margins=margins,
                limits=limits, shell=shell, bridges=pack, rawMM3=exact, preview=mesh)


def sections(first, last, record):
    from forebody_contour import surface, points
    a, b = surface(first)[0], surface(last)[0]
    assert a.Bounds() == b.Bounds()
    u, _, v, end = a.Bounds()
    t = np.linspace(v, end, 4097)
    x = np.array([a.Value(u, float(z)).X() for z in t])
    assert np.all(np.diff(x) > 0.)
    result = []
    for comparison in record['sections']:
        d = comparison['setback']
        target = record['origin']+d
        index = np.searchsorted(x, target)
        assert 0 < index < len(t)
        lo, hi = t[index-1:index+1]
        for _ in range(42):
            mid = .5*(lo+hi)
            if a.Value(u, mid).X() < target:
                lo = mid
            else:
                hi = mid
        p, q = (points(g, mid, 1024) for g in (a,b))
        assert max(np.max(abs(r[:,0]-target)) for r in (p,q)) < .00001
        delta = q[:,2]-p[:,2]
        after, before = np.ptp(q[:,2]), np.ptp(p[:,2])
        assert abs(before-comparison['new']) < .001
        assert after >= before-.00005, (d, before, after)
        assert np.ptp(q[:,1]) > 0. and abs(q[:,1].min()+q[:,1].max()) < .001
        if d >= 1090.:
            assert np.max(abs(q-p)) < .00005
        result.append(dict(setback=d, old=before, new=after, width=np.ptp(q[:,1]),
                           upper=q[:,2].max()-p[:,2].max(), lower=q[:,2].min()-p[:,2].min(),
                           travel=float(np.max(abs(delta)))))
    assert len(result) == 24
    return result

ALL = IDS+GUIDES
KIT = dict(study='A526 terminal joints', modules={0: 'Shell', 1: 'Control access', 2: 'Foreplane support'})


def annulus(piece, shell, socket):
    """Pare down the stock cone to a tangent land before machining its socket.

    Intersecting the entire cone with the large periodic skin creates a
    seam through the tiny annulus. Instead use the normal to the machined
    seat, then find first contact on the exact B-rep. Retain a 2 micron
    release and only cut the bore using the analytic socket cylinder.
    """
    from dataclasses import replace
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    start, end, large, small, count = piece.data
    def lathe(t):
        base = start+(end-start)*t
        radius = large+(small-large)*t
        return build(replace(piece,data=(base,end,radius,small,count)),0.)
    lo, hi = 0., .959
    for _ in range(24):
        mid = (lo+hi)*.5
        distance = BRepExtrema_DistShapeShape(shell,lathe(mid))
        assert distance.IsDone()
        if distance.Value() < .002:
            lo = mid
        else:
            hi = mid
    insert = lathe(hi)
    gap = fit(insert,shell)[1]
    print('Bezel',round(hi,7),'clearance',gap,flush=True)
    assert .5 < hi < .875 and .0019 < gap < .0021
    return trim(insert,[socket])


def machine(parts):
    ids = sorted(set(ALL).union(*(set(t) for t in CUTS.values())))
    raw = {i: build(parts[i],0.) for i in ids}
    for s in raw.values():
        check(s)
    assert {i: parts[i].name for i in GUIDES} == {
        975: 'Central flap housing', 978: 'Nose pylon', 992: 'Nose pylon'}
    assert parts[964].name == 'Main plane' and parts[976].name == 'Flap actuator'
    # Each tool is an unchanged neighbour or a newly positioned mate.
    # Keep the three supports separately selectable in the assembly.
    result = {i: raw[i] for i in ALL}
    for i, group in CUTS.items():
        result[i] = (annulus(parts[i], raw[0], raw[14]) if i == 13 else
                     trim(raw[i], [raw[j] for j in group]))
        ratio = mass(result[i])/mass(raw[i])
        assert .15 < ratio < .99, (i, ratio)
        print('Cut', i, parts[i].name, 'retained volume ratio', round(ratio,5), flush=True)
    packet = dict(work=result, parts=parts, original=len(parts),
                  modes={i: (2 if i in GUIDES else int(i != 0),0) for i in ALL})
    return packet, raw


def check_seats(shapes):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    def pair(i, j):
        return fit(BRepBuilderAPI_Copy(shapes[i]).Shape(), BRepBuilderAPI_Copy(shapes[j]).Shape())
    rows = []
    for i, tools in CUTS.items():
        for j in tools:
            a, d = pair(i,j)
            b, e = pair(j,i)
            assert abs(a) < .001 and abs(b) < .001 and max(d,e) < .005, (i,j,a,b,d,e)
            rows.append(dict(pair=[i,j],gap=max(d,e),forward=a, reverse=b))
    assert len(rows)==8
    return rows


def produce(root, work, temp, *, probe=False):
    from forebody_chin_survey import survey
    c, _, prior = surfaces(root)
    now = apply(c,prior)
    before = read(root/BASE)
    check_prior(before,root)
    anchor = {r['local']: r for r in before['items']}
    for j in IDS:
        assert anchor[j]['net'] == signature(prior[j])
    print('Create the six bodies', flush=True)
    packet, tools = machine(now)
    entries = export(temp,c,packet,**KIT)
    actual = reimport(temp,c,entries,**KIT)
    for r in entries:
        i = r['local']
        check(actual[i])
        r.update(parent=signature(prior[i]), net=signature(now[i]),
                 tool=list(CUTS.get(i, ())), stockMM3=mass(tools[i]))
        assert r['replace'] and r['local']+683==r['id']
    head = entries[0]
    assert head['local'] == 0
    head['origin'] = float(now[0].data[0][:,:,0].min())
    assert head['origin'] == anchor[0]['origin']
    initial = reimport(root/before['file'],c,before['items'],**PRIOR)
    head['sections'] = sections(initial[0],actual[0],anchor[0])
    print('Verify external joints on the reopened bodies', flush=True)
    seats = check_seats(tools | actual)
    assert abs(mass(actual[978])-mass(actual[992])) < .05
    assert all(mass(q) > 0. for q in actual.values())
    for i in (9,18):
        forward, d = fit(initial[i],actual[0])
        assert d < .005 and abs(forward) < .001, (i, d, forward)
    print('Sections', len(head['sections']), 'max joint gap', max(s['gap'] for s in seats), flush=True)
    if probe:
        return
    photos = survey(root,work,(c,prior,now))
    metrics = measure(c,prior,now)
    print('Checked sweep', metrics['sweep']['poses'], flush=True)
    data = dict(code=CODE,file=NAME+'.step',sha256=digest(temp),authors=authors(),
                parent=digest(root/BASE),items=entries, measurements=metrics, seats=seats,
                fit=placements(prior[0],now[0]),land=LAND, photos=photos)
    return json.loads(json.dumps(data,allow_nan=False))


def verify(root, data, staged=None):
    assert data['code'] == CODE and data['file'] == NAME+'.step'
    assert data['sha256'] == digest(staged or root/data['file'])
    assert data['authors'] == authors() and data['parent'] == digest(root/BASE)
    assert [r['local'] for r in data['items']] == list(ALL)
    parent = {r['local']: r for r in read(root/BASE)['items']}
    for r in data['items']:
        i = r['local']
        assert r['id']==683+i and r['replace'] and r['volume'] > 0.
        assert r['reopenVolumeDelta'] < max(.002,2.e-6*r['volume'])
        assert r['tool']==list(CUTS.get(i,()))
        if i in IDS:
            assert r['parent'] == parent[i]['net'] != r['net']
        else:
            assert r['parent']==r['net'] and r['volume'] < r['stockMM3']
    shell = data['items'][0]
    assert data['photos']['nose']==shell['net'] and data['photos']['parent']==shell['parent']
    cuts = shell['sections']
    assert len(cuts)==24 and min(r['new']-r['old'] for r in cuts)>-.00005
    assert len(data['seats'])==8 and data['land']==LAND
    for pair in data['seats']:
        assert max(abs(pair['forward']),abs(pair['reverse'])) < .001 and pair['gap'] < .005
    swing = data['measurements']['sweep']
    assert swing['poses']==25 and swing['newContacts']==0
    return data

def install(root,parts,files,swaps,targets,nose):
    ledger = root/'Checks'/(NAME+'.json')
    record = verify(root,read(ledger))
    assert files[BASE]==record['parent']
    active = reimport(root/record['file'],CARS[CODE],record['items'],**KIT)
    for row in record['items']:
        j, i = row['local'], row['id']
        p = parts[i]
        assert (p.name,p.group,p.material)==(row['part'],row['group'],row['material'])
        assert (i in swaps) == (j in IDS), j
        swaps[i] = active[j]
        targets[i] = row['volume']
        if j == 0:
            assert nose['net'] == row['parent']
            nose.update(datumNet=row['parent'],net=row['net'],chin=row['title'])
    files[record['file']] = record['sha256']
    files['Checks/'+ledger.name] = digest(ledger)
    return dict(ids=[i+683 for i in ALL], version=digest(ledger), seats=len(record['seats']),
                poses=record['measurements']['sweep']['poses'])


def run(root, work, mode):
    from forebody_photograph import setup
    setup(root)
    assert __debug__ and mode in ('probe','trial','issue','verify')
    dest = root/(NAME+'.step')
    note = root/'Checks'/(NAME+'.json')
    temp = work.parent/'shared/exchange'/(NAME+'.pending.step')
    stage = note.with_suffix('.pending')
    assert all(p.resolve()==p and not p.is_symlink() for p in (dest,note,temp,stage))
    assert not temp.exists() and not stage.exists()
    if note.exists():
        verify(root, read(note))
        print('Rechecked',note.name,flush=True)
        return
    assert not dest.exists() and mode != 'verify'
    try:
        with temp.open('xb'):
            pass
        result = produce(root,work,temp,probe=mode=='probe')
        if mode=='probe':
            return
        verify(root,result,temp)
        if mode=='trial':
            return
        with stage.open('x',encoding='utf8') as f:
            json.dump(result,f,indent=1,ensure_ascii=False,allow_nan=False)
        assert read(stage)==result and not dest.exists() and not note.exists()
        temp.rename(dest)
        try:
            verify(root,result)
            stage.rename(note)
        except BaseException:
            if not note.exists() and digest(dest)==result['sha256']:
                dest.rename(temp)
            raise
        print('Issued',dest,result['sha256'],flush=True)
    finally:
        for p in (temp,stage):
            if p.is_file() and not p.is_symlink() and p.resolve()==p:
                p.unlink()


if __name__ == '__main__':
    folder, target, task = sys.argv[1:]
    run(Path(folder).resolve(),Path(target).resolve(),task)
