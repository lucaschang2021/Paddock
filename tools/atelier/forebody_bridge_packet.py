"""Build only the five changed clay objects and two partial paint fields.

The dense white tessellation remains independent of the compressed
mobile representation. Do not substitute a decimation of the latter.
"""
from dataclasses import replace
from pathlib import Path
import json
import sys
import numpy as np

from forebody_mcl_bridge import BUNDLE, CODE, fittings
from forebody_wall_packet import archive, paint, gypsum
from forebody_wall_fit import setup, inputs, digest, read
from forebody_bridge_fit import verify


def white(car, old, new, deck):
    from forebody_checks import static_pairs, travel
    from forebody_front_package import fingerprint

    check = deck['validation']
    for row in deck['items']:
        i = row['local']
        assert fingerprint(old[i].data[0]) == row['baseline']
        assert fingerprint(new[i].data[0]) == row['net']
    for k in (3, 2):
        high = new.copy()
        for i in BUNDLE:
            net, n, m = new[i].data
            high[i] = replace(new[i], data=(net, n*k, m*k))
        fields = gypsum(car, old, high, BUNDLE)
        rows = {}
        for row in deck['items']:
            i = str(row['local'])
            volume = float(fields[i+'_now_V'])
            rows[i] = dict(factor=k, vertices=len(fields[i+'_now_P']),
                           error=abs(volume/row['volume']-1.), volume=volume)
        contact, _ = static_pairs(car, high, BUNDLE)
        print('Dense clay', rows, 'contacts', len(contact), flush=True)
        if sorted(contact) != check['contacts']:
            continue
        try:
            motion = travel(car, high)
        except ValueError as e:
            print('Surface contact', str(e), flush=True)
            continue
        if max(t['error'] for t in rows.values()) < .006:
            return rows, motion, fields
    raise ValueError('Review contact or section convergence')


def stage(root, work):
    setup(root)
    source = root/'Checks'/'MCL40-Bridge.json'
    step = read(source)
    verify(root, step)
    car, _, old, _ = inputs(root, CODE)
    new = fittings(old)
    delta = paint(car, old, new)
    assert {s.split('_')[0] for s in delta} == {'1-0', '1-paint'}
    rows, motion, blank = white(car, old, new, step)
    patch = root/'MCL40-BridgePatch.npz'
    archive(patch, delta, False)
    manifest = dict(code=CODE, source=step['sha256'], checks=digest(source),
                    script=digest(Path(__file__)), patch=digest(patch),
                    jobs=step['items'], dense=rows, travel=motion)
    blank['manifest'] = np.frombuffer(json.dumps(manifest, allow_nan=False).encode(), 'u1')
    archive(work/'profile'/'MCL40-BridgeClay.npz', blank, True)
    print('Bridge surfaces', list(rows), flush=True)


if __name__ == '__main__':
    assert __debug__
    stage(*(Path(p).resolve() for p in sys.argv[1:]))
