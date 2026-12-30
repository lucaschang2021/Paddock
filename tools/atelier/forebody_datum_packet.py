"""A526. Transfer fitted nurbs and the unchanged UV islands into Blender.

Send exact seated meshes and white control samples in memory. The only
persistent auxiliary is a sparse position and normal patch for the linked
photographic stages. No second GLB, image set or render library.
"""
from pathlib import Path
import contextlib
import io
import json
import sys
import numpy as np

from forebody_wall_fit import setup, inputs, digest, read
from forebody_wall_packet import archive, gypsum
from forebody_front_package import panels
from forebody_joint_mesh import tessellate
from forebody_liner_packet import surface
import forebody_datum as dt

CODE = dt.CODE
JOINT = (9, *dt.SEAT)
DIRECT = (1143, 1144, 1147)
WHITE = tuple(sorted((0, 10, *dt.SENSOR, *dt.ADJUST, *dt.LATCH)))


def charts(car, base, revised):
    """Re-align the old UV transfer surface underneath each new insert."""
    a, b = panels(car, base), panels(car, revised)
    assert a.keys() == b.keys()
    fields = {}
    for name, (xyz, faces) in a.items():
        pos, tris = b[name]
        assert xyz.shape == pos.shape and tris.shape == faces.shape, name
        ids = np.flatnonzero((xyz != pos).any(axis=1)).astype('i')
        corners = np.flatnonzero(faces.ravel() != tris.ravel()).astype('i')
        if not len(ids):
            assert not len(corners)
            continue
        assert name.split('-')[0] in ('0', '6')
        data = dict(dims=np.array([len(xyz), len(faces)], 'i'), ids=ids,
                    old=xyz[ids, :3], new=pos[ids, :3], prior=xyz[ids, 3:6], normal=pos[ids, 3:6])
        if len(corners):
            data.update(corners=corners, oldCorner=faces.ravel()[corners], newCorner=tris.ravel()[corners])
        fields.update({name+'_'+k: v for k, v in data.items()})
        print('Register', name, data['dims'], len(ids), len(corners), flush=True)
    assert '0-paint_ids' in fields and '6-paint_ids' in fields
    return fields


def substrate(root, by_id):
    from forebody_datum_fit import signature
    car, _, base, _ = inputs(root, CODE)
    active = dt.fitted(CODE, base)
    # The master GN masks refer to the original cage. The crown skin was
    # knot-inserted and cut in the prior pass, leaving its carrier intact.
    active[25] = dt.shift(base[25], (0., dt.LIFT, 0.))
    for i in WHITE:
        assert by_id[i]['parent'] == signature(base[i]) and by_id[i]['net'] == signature(active[i])
    fields = charts(car, base, active)
    # Do not display tiny probe heads as octagons at inspection distance.
    # Increase surface samples without altering their control points, the
    # authored paint mesh, per-part materials or the source B-reps.
    from dataclasses import replace
    fine = active.copy()
    for i in WHITE:
        p = fine[i]
        if p.kind == 'rod':
            fine[i] = replace(p, data=(*p.data[:4], max(72, p.data[4]*4)))
        else:
            assert p.kind == 'skin', (i, p.kind)
            v, n, m = p.data
            # A deeper fan cannot close the concave aft rim of the two
            # pitot sections. Keep the valid ring there and refine axially.
            a, b = {0: (2, 2), 1: (4, 2), 2: (4, 2)}.get(i, (5, 6))
            fine[i] = replace(p, data=(v, n*a, m*b))
    from forebody_checks import static_pairs, travel
    target, n = static_pairs(car, active, WHITE)
    paired, m = static_pairs(car, fine, WHITE)
    assert target == paired, (paired-target, target-paired)
    sweep = travel(car, fine)
    assert sweep == read(root/'Checks'/'A526-Datum.json')['details']['sweep']
    mechanical = dict(candidates=[n, m], touching=sorted(paired), poses=sweep['poses'],
                      trace=sweep['contactTrace'], new=sweep['newContacts'])
    white = gypsum(car, base, fine, WHITE)
    jobs = []
    for i in WHITE:
        row = by_id[i]
        v = float(white[str(i)+'_now_V'])
        assert abs(v/row['volume']-1.) < .0032, (i, v, row['volume'])
        note = {k: row[k] for k in ('local', 'id', 'title', 'part', 'net', 'group', 'material', 'volume')}
        jobs.append(dict(note, vertices=len(white[str(i)+'_now_P']), delta=v/row['volume']-1.))
    print('White', [(r['local'], r['vertices'], round(r['delta'], 4)) for r in jobs], flush=True)
    return fields, white, jobs, mechanical


def packet(root, test=False):
    setup(root)
    from forebody_datum_fit import verify, reimport, CARS, TOOL, IDS
    receipt = root/'Checks'/'A526-Datum.json'
    step = read(receipt)
    verify(step, root)
    assert set(IDS) == set(JOINT+DIRECT+WHITE)
    records = {p['local']: p for p in step['items']}
    delta, values, white, mechanical = substrate(root, records)
    solids = reimport(root/step['file'], CARS[CODE], step['items'], **TOOL)
    from forebody_datum_survey import surfaces
    from forebody_datum_fit import signature
    from forebody_datum_ink import marks
    _, incoming, outgoing = surfaces(root)
    jobs = []
    for i in JOINT+DIRECT:
        item = records[i]
        title = item['part']
        if i in (1143, 1144):
            stat, data, _ = surface(solids[i], title)
            expected = step['assembly']['rear']['mesh'][str(i)]
        else:
            stat, data = tessellate(solids[i], title)
            expected = step['assembly']['mesh'][str(i)]
        assert stat == expected and not stat['section'] and stat['error'] < .0032, (i, stat, expected)
        assert not stat['fallbackCount']
        v, f, n, _ = data
        for k, array in zip('vfn', (v, f, n)):
            values[str(item['id'])+k] = array
        job = dict(stat, **{k: item[k] for k in ('id', 'part', 'local', 'group', 'net')})
        if i in (17, 18, 25):
            assert signature(incoming[i]) == item['parent'] and signature(outgoing[i]) == item['net']
            offset, proof = marks(i, v+np.asarray(stat['origin']), incoming, outgoing)
            values[str(item['id'])+'warp'] = offset
            job['ink'] = proof
        jobs.append(job)
    patch = root/'A526-DatumPatch.npz'
    if not test:
        archive(patch, delta, False)
    plan = dict(code=CODE, source=step['sha256'], checks=digest(receipt), script=digest(Path(__file__)),
                ink=digest(Path(__file__).with_name('forebody_datum_ink.py')),
                jobs=jobs, white=white, fine=mechanical, patch=digest(patch) if not test else None)
    values['manifest'] = np.frombuffer(json.dumps(plan, allow_nan=False).encode(), 'u1')
    print('Sent', len(values), sum(a.nbytes for a in values.values()), flush=True)
    return values


if __name__ == '__main__':
    folder, tag = sys.argv[1:]
    assert tag == CODE and __debug__
    stream = io.BytesIO()
    with contextlib.redirect_stdout(sys.stderr):
        np.savez(stream, **packet(Path(folder).resolve()))
    sys.stdout.buffer.write(stream.getvalue())
