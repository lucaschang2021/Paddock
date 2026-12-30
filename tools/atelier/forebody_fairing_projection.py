"""Reproject the released Halo tooling at the existing measured camera settings.

Compare matched image-space contours only. The registration points were used
during fitting, so this does not estimate 3-D dimensional accuracy.
"""
import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np

from forebody_photograph import setup
from forebody_under_fit import (BOW, POST, LIP, CARS, under, observe, score, mounted,
                                 apply_to, verify, read, fingerprint)
from forebody_fairing import rolled
from forebody_fairing_fit import verify as verify_fairing, digest


def project(root, ref, code):
    path = lambda label: root/'Checks'/(code+'-'+label+'.json')
    foot, crest = (read(path(label)) for label in ('Under', 'Fairing'))
    verify(foot, code, root)
    verify_fairing(crest, code, root)
    c, initial = mounted(code)
    fitted = apply_to(code, initial)
    bow, post, lip = [next(p for p in fitted if p.name == k) for k in (BOW, POST, LIP)]
    cover = under.make(code, bow, post)
    assert fingerprint(cover.data[0]) == foot['items'][0]['net']
    cover = replace(cover, data=(cover.data[0], 12, 4))
    previous = observe(c, initial, fitted, cover, ref)
    score(previous)
    assert json.loads(json.dumps(previous)) == foot['evidence'], code
    new_lip = rolled(code, post, lip)
    assert fingerprint(lip.data[0]) == crest['items'][0]['parent']
    assert fingerprint(new_lip.data[0]) == crest['items'][0]['net']
    revised = [new_lip if p is lip else p for p in fitted]
    result = observe(c, initial, revised, cover, ref)
    score(result)
    for k in ('file', 'row', 'sha256', 'roi', 'lower', 'contrast', 'before'):
        assert previous[k] == result[k]
    return dict(code=code, under=digest(path('Under')), fairing=digest(path('Fairing')),
                source=crest['sha256'], prior=previous['after'], fitted=result)


def summary(rows, region):
    def values(row):
        return sum((row[r]['deltaPx'] for r in region), [])
    reports = []
    for item in rows.values():
        reports.append([values(item['fitted']['before']), values(item['prior']),
                        values(item['fitted']['after'])])
    a, b, c = np.abs(np.concatenate(reports, axis=1))
    return dict(samples=len(c), meanPx=[round(float(i.mean()), 6) for i in (a, b, c)],
                peakPx=[float(i.max()) for i in (a, b, c)],
                smaller=int((c < b).sum()), greater=int((c > b).sum()))


def check(root, ref, codes):
    setup(root)
    rows = {}
    for code in codes:
        entry = project(root, ref, code)
        rows[code] = entry
        print(code, *(v['combinedMeanPx'] for v in
              (entry['fitted']['before'], entry['prior'], entry['fitted']['after'])), flush=True)
    return dict(cars=rows, script=digest(Path(__file__)), halo=summary(rows, ['halo']),
                housing=summary(rows, ['housing']), combined=summary(rows, ['halo', 'housing']))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('root', type=Path)
    p.add_argument('reference', type=Path)
    p.add_argument('study', type=Path)
    p.add_argument('--check', action='store_true')
    opts = p.parse_args()
    root = opts.root.resolve()
    doc = check(root, opts.reference.resolve(), CARS)
    path = opts.study.resolve()/'FairingProjection.json'
    assert __debug__ and root.name == 'Forebody' and not path.is_symlink()
    assert doc['combined']['samples'] == 305 and len(doc['cars']) == 11
    assert doc['housing']['samples'] == 77
    payload = json.dumps(doc, allow_nan=False, indent=1)+'\n'
    if not opts.check:
        if path.exists():
            assert read(path) == doc
        else:
            with path.open('x', encoding='utf8', newline='\n') as f:
                f.write(payload)
    assert read(path) == doc
    print(doc['combined'], flush=True)


if __name__ == '__main__':
    main()
