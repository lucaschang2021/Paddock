"""Photo landmarks on the T camera and physical mounting contacts.

Reproject the actual unquantised and compact meshes. The two ends of the
bar define a local similarity for tip error and pitch. Report the untouched
global position error separately. An evaluation on these fitted photographs
is not a manufacturing tolerance. Camera axis convention is +Y up, mm.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

import numpy as np
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene

from edition import ASSETS, TRACK
from geometry import sample
from grid import GRID
from ray_tree import read_block
from sculpt import specific, part_mesh
from track_projection import project

HERE = Path(__file__).resolve().parent
TARGETS = HERE / 'camera_targets.json'
POST = ('Telemetry antenna', 'Aerial lead')
PLINTH = ('Aerial base seal', 'Aerial plinth', 'Aerial grommet')
DRIVE = ('Plinth fastener', 'Plinth drive')
SHELL = 'Onboard camera'
OPTIC = 'Camera lens surround'
PARTS = set((SHELL, OPTIC, *POST, *PLINTH, *DRIVE))


def get_parts(pieces, compact):
    coords, indices = compact
    start = 0
    answer = []
    for part in pieces:
        v, f = part_mesh(part)
        end = start + len(v)
        if part.group == 5 and part.name in PARTS:
            pos = coords[start:end, :3].astype(float) / 8.
            assert np.max(abs(pos-v[:, :3])) < .08501
            tri = indices[(indices[:, 0] >= start) & (indices[:, 0] < end)]
            tri = tri.astype(int) - start
            assert tri.min() >= 0 and tri.max() < len(v)
            answer.append((part, (v[:, :3], f), (pos, tri)))
        start = end
    assert start == len(coords)
    return answer


def stations(pieces, layer):
    """End and apex centres from the cap rims, not control points."""
    out = dict(tips=[], bases=[], windows=[])
    for item in pieces:
        part, (v, _) = item[0], item[layer]
        if part.name in DRIVE:
            continue
        m, n = sample(part)[0].shape[:2]
        p = v[:m*n].reshape(m, n, 3)
        if part.name == SHELL:
            out['ends'] = np.mean(p[[0, -1]], axis=1)
        elif part.name == OPTIC:
            out['windows'].append(p.reshape(-1, 3).mean(0))
        elif part.name in POST:
            out['tips'].append(p[-1].mean(0))
        elif part.name == PLINTH[1]:
            out['bases'].append(p[-1].mean(0))
    return {k: np.array(v) for k, v in out.items()}


def heights(surface, samples):
    v, f = surface
    scene = EmbreeScene()
    mesh = TriangleMesh(scene, v.astype('f'), f.astype('i'))
    values = []
    for sign in (-1., 1.):
        origins = samples.astype('f').copy()
        origins[:, 1] = 1100. + sign*500.
        directions = np.broadcast_to([0., -sign, 0.], origins.shape).astype('f')
        hits = scene.run(origins, directions, output=1)
        assert np.min(hits['primID']) >= 0, 'Mount overhangs the mating surface'
        values.append(1100. + sign*(500.-hits['tfar']))
    return values


def mounting(pieces, layer):
    """Every lower attachment rim must enter its support.

    Include the complete lower ring and test a trace on the matching upper
    section to exclude a buried piece. Screws and drive inserts have straight
    axes and do not share the section layout of the cubic shells.
    """
    deck, = [item[layer] for item in pieces if item[0].name == SHELL]
    socket = [item for item in pieces if item[0].name in (*POST, *PLINTH, *DRIVE)]
    assert len(socket) == 24
    out = []
    for i in range(0, len(socket), 8):
        block = socket[i:i+8]
        seq = [row[0].name for row in block]
        assert seq[:3] == list(PLINTH) and seq[3] in POST and seq[4:] == list(DRIVE)*2
        depths, reveals, rays = [], [], 0
        for row, below in zip(block, (-1, 0, 1, 2, 1, 4, 1, 6)):
            part = row[0]
            v, _ = row[layer]
            m, n = sample(part)[0].shape[:2]
            rings = v[:m*n].reshape(m, n, 3)
            lower = rings[0]
            start, stop = heights(deck if below < 0 else block[below][layer], lower)
            depths.extend(np.minimum(stop-lower[:, 1], lower[:, 1]-start))
            reveals.extend(rings[-1, :, 1]-stop)
            rays += len(lower)
        assert min(depths) > .04 and min(reveals) > .04, (min(depths), min(reveals))
        out.append(dict(rimRays=rays, depthMM=round(float(min(depths)), 4),
                        revealMM=round(float(min(reveals)), 4)))
    return out


def align(points):
    ends = points[:2]
    axis = ends[1] - ends[0]
    axes = np.array([axis, [-axis[1], axis[0]]])
    return (points-ends.mean(0)) @ axes.T / np.dot(axis, axis)


def front(view, target, model):
    uv = np.vstack((model['ends'], model['tips']))
    native = target['width']
    observed = np.array(target['ends'] + target['tips'], float).reshape(-1, 2)
    guess = project(view['lens'], uv) * native / view.get('frame', [768])[0]
    raw = np.linalg.norm(guess[:2]-observed[:2], axis=1)
    x, y = align(observed), align(guess)
    scale = np.linalg.norm(observed[0]-observed[1])
    # Symmetric nearest-tip error. Use only the two recorded tips for
    # Ferrari where the rear one is merged with the wing in the photo.
    a, b = x[2:], y[2:]
    if len(b) == 3 and len(a) == 2:
        b = b[:2]
    scores = np.linalg.norm(a[:, None, :]-b[None, :, :], axis=2)*scale
    delta = .5*(scores.min(1).mean()+scores.min(0).mean())
    return dict(photo=view['url'], capErrorPx=round(float(raw.mean()), 3),
                tipErrorPx=round(float(delta), 3),
                spreadPx=round(float(np.ptp(b[:, 0])*scale), 3),
                targetPx=round(float(np.ptp(a[:, 0])*scale), 3),
                points=guess.round(3).tolist())


def plan(view, target, model):
    uv = project(view['lens'], model['bases']) * target['width'] / view['frame'][0]
    delta = uv - np.array(target['sockets'])
    return dict(photo=view['url'], rawPx=round(float(np.linalg.norm(delta, axis=1).mean()), 3),
                centredPx=round(float(np.linalg.norm(delta-delta.mean(0), axis=1).mean()), 3),
                points=uv.round(3).tolist())


def check(track):
    if not TRACK:
        raise ValueError('Use the Track assembly')
    data = json.loads(TARGETS.read_bytes())
    face = {p['id']: p for p in data['front']}
    roof = {p['id']: p for p in data['top']}
    frame = {'oblique': HERE / 'oblique.json', 'support': HERE / 'support_views.json'}
    lenses = {k: {p['id']: p for p in json.loads(f.read_bytes())} for k, f in frame.items()}
    raw = (ASSETS / 'Atelier.mesh').read_bytes()
    rows = []
    for i, car in enumerate(GRID):
        key = car.id
        code = car.code.replace(' ', '-')
        subset = get_parts(specific(car), read_block(raw, i+1))
        row = dict(id=key, code=code)
        for layer, medium in enumerate(('native', 'mobile'), 1):
            record = row[medium] = {}
            points = stations(subset, layer)
            tips = points['tips']
            record['tipsMM'] = tips.round(4).tolist()
            record['windowsMM'] = points['windows'].round(4).tolist()
            single = code in ('MCL40','RB22','VCARB-03','VF-26','R26','MAC-26')
            assert len(points['windows']) == (1 if single else 2)
            if single:
                assert points['windows'][0, 2] > 94.
            if key == 'mercedes':
                assert len(tips) == 2 and np.max(np.abs(tips[:, 2])) < .01
                continue
            assert len(tips) == 3 and len(points['bases']) == 3
            assert abs(tips[0, 2]+tips[1, 2]) < .01 and abs(tips[2, 2]) < .01
            assert 78. < tips[1, 2]-tips[0, 2] < 92. and tips[2, 1] < tips[0, 1]
            record['contact'] = mounting(subset, layer)
            if key in face:
                target = face[key]
                view = lenses[target['angle']][key]
                old = {k: np.array(p) for k, p in target['priorMM'].items()}
                row['prior'] = front(view, target, old)
                match = record['front'] = front(view, target, points)
                assert abs(match['targetPx']-match['spreadPx']) < 3.
                assert match['tipErrorPx'] < .5*row['prior']['tipErrorPx']
            if key in roof:
                match = record['plan'] = plan(lenses['support'][key], roof[key], points)
                assert match['centredPx'] < 3.
        print(code, row['mobile'].get('front', {}).get('tipErrorPx'),
              row['mobile'].get('plan', {}).get('centredPx'))
        rows.append(row)
    result = dict(cars=rows, targets=sha256(TARGETS.read_bytes()).hexdigest(),
                  mesh=sha256(raw).hexdigest(), priorSource=data['source'],
                  poses={k: sha256(f.read_bytes()).hexdigest() for k, f in frame.items()},
                  scope='tipErrorPx is symmetric nearest-tip MAE after registering the two ends '
                        'of the housing. capErrorPx is before registration. Plan shows both '
                        'raw and centroid-aligned socket errors. Fitted photos only.')
    (track/'Checks/CameraHead.json').write_text(
        json.dumps(result, indent=2, allow_nan=False)+'\n', encoding='utf8')


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('track', type=Path)
    check(parser.parse_args().track)
