"""Same-lens A526 overlay for the second photographic reference.

Only the near tube is visible on the lower lip of the arch in this
three-quarter frame. Do not trace through it to the far side.
"""
from pathlib import Path
import numpy as np

from forebody_datum_survey import CODE, read, digest, samples, surfaces
from forebody_side_trace import envelope, group
from track_projection import project


def registration(root, ref, study):
    report = study/'DatumSurvey.json'
    primary = read(report)
    entry = primary['oblique']
    assert primary['method'] == digest(Path(__file__).with_name('forebody_datum_survey.py'))
    assert primary['geometry'] == digest(Path(__file__).with_name('forebody_datum.py'))
    assert len(entry['views']) == 9 and entry['size'] == [3200, 1800]
    assert digest(ref/entry['file']) == entry['sha256']
    view = entry['views'][0]
    t = np.array(view['pose'])
    def px(v):
        return project(t, v.reshape(-1, 3)).reshape(*v.shape[:2], 2)*6.25
    out = dict(file=entry['file'], frame=entry['size'], offset=0,
               sha256=entry['sha256'], code=CODE, method=digest(Path(__file__)),
               source=digest(report), windows=dict(all=[1290, 640, 1904, 966],
               halo=[1414, 742, 430, 235], crest=[2350, 1090, 800, 470]))
    _, old, current = surfaces(root)
    for when, model in (('before', old), ('after', current)):
        nose, halo, near = samples(model)
        curves, groups = {}, {}
        for name, field, bounds, tag, side in (
                ('nose', [nose], (2330, 3160), 'crest', 1),
                ('halo', halo, (1390, 1820), 'top', 1),
                ('under', [near], (1460, 1612), 'lower', 2)):
            edge = envelope([px(a) for a in field], *bounds)
            raw = entry['target'][name]
            item = group(edge, name, side, raw)
            check = view[when][name]
            assert max(abs(check[k]-item[k]) for k in ('mae', 'max', 'bias')) <= .0002
            assert np.max(abs(np.array(check['prediction'])-np.array(item['points'])[:, 2])) < .0002
            groups[tag] = item
            assert np.all(np.diff(edge[:, 0]) == .5)
            curves[name] = [float(edge[0, 0]), *edge[:, 1:].T.round(3).tolist()]
        out[when] = dict(groups=groups, curves=curves)
    return out
