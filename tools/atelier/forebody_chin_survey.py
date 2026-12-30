"""A526 chin registration. Only wheel marks determine the image transforms.

The original side fit, paired visible columns, and nine oblique pose trials
remain independent. The photo chord is not a CAD thickness in millimetres.
"""
from pathlib import Path
import numpy as np
from PIL import Image

from forebody_chin import apply, CODE
from forebody_datum_survey import surfaces, samples, side, japan, MARKS, locate
from forebody_front_package import fingerprint
from forebody_wall_fit import read, digest
from forebody_photograph import measure
from forebody_cap_trials import alpine_views
from tip_sweep import states

HERE = Path(__file__).resolve().parent


def survey(root, work, models=None):
    if models is None:
        c, _, prior = surfaces(root)
        now = apply(c, prior)
    else:
        c, prior, now = models
    study, ref = work/'checks', work.parent/'shared/reference'
    files = {f: digest(study/(f+'.json')) for f in ('WheelCamera','WheelTrace','DatumSurvey')}
    d = read(study/'DatumSurvey.json')
    assert files['WheelCamera'] == d['registration'] and files['WheelTrace'] == d['trace']
    initial = read(study/'WheelCamera.json')['cars'][CODE]
    anchor = read(study/'WheelTrace.json')['cars'][CODE]
    assert d['nose'] == fingerprint(prior[0].data[0])
    assert d['source'] == digest(HERE/'alternate_views.json')
    guide = d['oblique']
    files_photo = {guide['file']: guide['sha256'], anchor['file']: anchor['sha256']}
    other = next(r for r in read(HERE/'support_views.json') if r['id'] == c.id)
    assert other['file'] == 'bahrain-17-alpine.webp'
    files_photo[other['file']] = digest(ref/other['file'])
    for name, value in files_photo.items():
        assert digest(ref/name) == value
    grids = [samples(m) for m in (prior, now)]
    views = [side(c, g, initial) for g in grids]
    a, b = [v['groups'] for v in views]
    for key in ('root', 'top', 'lower', 'window'):
        assert a[key] == b[key], key
    for key in ('crest','chin'):
        assert a[key]['mae'] == d['after']['groups'][key]['mae']
        assert len(a[key]['points']) == len(b[key]['points'])
        assert b[key]['mae'] < a[key]['mae'], key
    assert a['chin']['mae']-b['chin']['mae'] > .65
    print('Side', {k: [z[k]['mae'] for z in (a, b)] for k in ('crest','chin')}, flush=True)
    with Image.open(ref/guide['file']) as im:
        rgb = np.asarray(im.convert('RGB'), np.float32)
        scale = im.width/512.
    points = {k: np.array(locate(rgb, v)) for k, v in MARKS.items()}
    assert all(np.allclose(points[k], guide['target'][k]) for k in points)
    tests = []
    for r in guide['views']:
        before, after = [japan(g, r['pose'], points, scale) for g in grids]
        assert before == r['after'] and before['halo'] == after['halo'] and before['under'] == after['under']
        tests.append(dict(pose=r['pose'], before=before['nose'], after=after['nose']))
    dx = [r['after']['mae']-r['before']['mae'] for r in tests]
    print('Japan wheel pose changes', np.round(dx, 4), flush=True)
    assert len(dx) == 9 and dx[0] < 0. and max(dx) < .30
    check = alpine_views(c)
    chords, flow = {}, {}
    for key, m in [('before', prior), ('after', now)]:
        chords[key] = {k: dict(full=measure(e), odd=measure(e[1::2]))
                       for k, (e, _) in check(m[0]).items()}
        flow[key] = states(m[0].data[0]).tolist()
    for name in (guide['file'], other['file'], 'profile'):
        first, last = (chords[key][name] for key in ('before','after'))
        print(name, [(first[q]['mae'], last[q]['mae']) for q in ('full','odd')], flush=True)
        for part in ('full','odd'):
            assert first[part]['n'] == last[part]['n']
            assert last[part]['mae'] <= first[part]['mae']+(.01 if name == 'profile' else 0.)
    delta = np.subtract(flow['after'], flow['before'])
    print('Reflection test', flow, flush=True)
    assert max(delta[:4]) < .381 and delta[4] <= 25 and min(flow['after'][-2:]) > 0.
    return dict(code=CODE, sources=files, photos=files_photo, registration=digest(HERE/'support_views.json'),
                first=views[0], last=views[1], oblique=tests, chords=chords, flow=flow,
                nose=fingerprint(now[0].data[0]), parent=fingerprint(prior[0].data[0]),
                method=digest(Path(__file__)))
