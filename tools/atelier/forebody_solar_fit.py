"""Estimate a single distant light from track shadows in the A526 high photograph.

The geometry stays frozen. Cast from visible asphalt to the light with an
independent hit test against the wheel-registered camera. Fit on separated
front-wing, rear-wheel and plank regions. Hold back the other two patches.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

import numpy as np
from PIL import Image
from scipy.optimize import differential_evolution
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh

from grid import GRID
from registration import parts


SOURCE = Path(__file__).with_name('support_views.json')
FIT = ('wing', 'rear', 'floor')
BOXES = dict(wing=(2250, 307, 2474, 552), rear=(337, 991, 457, 1086),
             floor=(1207, 679, 1560, 832), tip=(2096, 401, 2244, 584), deck=(1594, 519, 1894, 745))


def sign(p):
    return sha256(p.read_bytes()).hexdigest()


def measure(mesh, folder):
    pose, = [s for s in json.loads(SOURCE.read_bytes()) if s['id'] == 'alpine']
    path = folder / pose['file']
    with Image.open(path) as im:
        photo = np.asarray(im.convert('RGB'))
    assert photo.shape == (1800, 2700, 3) and pose['frame'] == [830, 553]
    t = np.array(pose['lens'])
    t[4:] *= 2700 / 830
    a, b, r = np.radians(t[:3])
    right = np.array([-np.sin(a), 0., np.cos(a)])
    back = np.array([-np.cos(a)*np.cos(b), np.sin(b), -np.sin(a)*np.cos(b)])
    down = np.cross(right, back)
    frame = np.stack([right*np.cos(r)-down*np.sin(r), right*np.sin(r)+down*np.cos(r)])
    eye = np.array([0., 400., 0.]) + back * (t[3] * 1000.)
    car, = [c for c in GRID if c.code == 'A526']
    raw = mesh.read_bytes()
    xyz, faces, masks = parts(raw, car)
    scene = EmbreeScene()
    keep = TriangleMesh(scene, np.asarray(xyz, dtype='f'), np.ascontiguousarray(faces[masks['car']], dtype='i'))
    assert keep is not None

    def cast(origin, towards):
        direction = np.array(np.broadcast_to(towards, origin.shape), dtype='f', order='C', copy=True)
        direction /= np.linalg.norm(direction, axis=1, keepdims=True)
        return scene.run(origin, direction) >= 0

    def patch(rect, step):
        left, top, rightmost, bottom = rect
        yy, xx = np.mgrid[top:bottom:step, left:rightmost:step]
        points = np.column_stack((xx.ravel(), yy.ravel()))
        rays = (points + .5 - t[5:]) @ frame / t[4] - back * (t[3]*1000.)
        assert np.all(rays[:, 1] < 0)
        ground = eye - rays*(eye[1]/rays[:, 1:2])
        ground[:, 1] = .3
        ground = np.ascontiguousarray(ground, dtype='f')
        visible = ~cast(ground, eye - ground)
        shade = photo[points[:, 1], points[:, 0]].mean(1) < 67.
        return ground[visible], shade[visible]

    def fit(step, seed):
        train = [patch(BOXES[k], step) for k in FIT]
        rays = np.concatenate([p for p, _ in train])
        target = np.concatenate([q for _, q in train])
        weights = np.concatenate([np.full(len(q), 1. / q.sum()) for _, q in train]) / len(train)

        def loss(v):
            return float(np.sum(weights[cast(rays, [v[0], 1., v[1]]) != target]))

        result = differential_evolution(loss, [(-1.3, 1.3), (-1.3, 1.55)], maxiter=19,
                                        popsize=7, seed=seed, polish=False)
        return result.x

    fine = fit(3, 20)
    alternate = fit(5, 44)
    vector = np.array([fine[0], 1., fine[1]])
    unit = vector / np.linalg.norm(vector)
    delta = float(np.linalg.norm(fine - alternate))
    print('light', vector, 'resample slope delta', delta, flush=True)
    assert delta < .07
    scores = {}
    for k, rect in BOXES.items():
        sample, shade = patch(rect, 1)
        test = cast(sample, vector)
        overlap = float(np.sum(test & shade) / np.sum(test | shade))
        print(k, len(shade), round(overlap, 4), flush=True)
        scores[k] = dict(box=list(rect), fit=k in FIT, rays=len(shade), dark=int(shade.sum()),
                         predicted=int(test.sum()), iou=round(overlap, 6))
    assert min(v['iou'] for v in scores.values()) > .65
    assert all(scores[k]['iou'] > .77 for k in BOXES if k not in FIT)
    return dict(code='A526', origin=pose['file'], photograph=sign(path), optics=sign(SOURCE),
                source=sign(Path(__file__)), mesh=sha256(raw).hexdigest(), samples=scores,
                elevation=float(np.degrees(np.arcsin(unit[1]))), slopeDelta=delta,
                blenderXYZ=unit[[0, 2, 1]] * np.array([1., -1., 1.]))


if __name__ == '__main__':
    args = ArgumentParser()
    args.add_argument('latest', type=Path)
    args.add_argument('mesh', type=Path)
    args.add_argument('--check', action='store_true')
    options = args.parse_args()
    assert __debug__
    output = options.latest / 'checks/A526-Solar.json'
    record = measure(options.mesh, options.latest.parent / 'shared/reference')
    record['blenderXYZ'] = record['blenderXYZ'].tolist()
    if options.check:
        assert json.loads(output.read_bytes()) == record
    else:
        temp = output.with_suffix('.pending')
        assert not output.is_symlink() and not temp.is_symlink() and not temp.exists()
        temp.write_text(json.dumps(record, allow_nan=False, indent=1), encoding='utf-8')
        temp.replace(output)
