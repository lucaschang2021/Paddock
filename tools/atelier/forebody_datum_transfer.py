"""Reproject the A526 post die, compare the app's rail fit with the STEP mesh.

The small cropped images are measurement inputs, never used as paint.
The same photographed pixels and projected cheek are used for all three
variants. Comparing the old print position on the *new* support isolates
the print correction from the structural changes.
"""
from pathlib import Path
import json
import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates

from forebody_datum_livery import HEEL, shader
from forebody_brow_art import DIE, POST, post_box
from forebody_wall_fit import read, digest, setup
from track_projection import project, side_lens

HERE = Path(__file__).resolve().parent
CROPS = ((707, 85, 22, 18), (1695, 929, 53, 39))


def transfer(positions, offsets):
    u = np.clip(-positions[:, 0]/540., 0., 1.)
    y = positions[:, 1]*.001-.780
    z = np.abs(positions[:, 2])*.001-.255
    x = 2.*u-1.
    a = .054275234+x*(.226418143+x*(-.022178470+x*(-.069275433-.125277314*x)))
    a += y*(.563332-.061435*x-.713178*x*x)-z*(.136629+.410733*x)
    lift = np.clip(.044*u*u*(3.-2.*u)+(u*(1.-u))**2*a, 0., .044)
    err = np.abs(1000.*lift+offsets[:, 1])
    ix = (-331.5 < positions[:, 0]) & (positions[:, 0] < -138.5)
    assert len(positions) > 30000 and np.count_nonzero(ix) > 500
    assert err.max() < .31 and err[ix].max() < .16
    return dict(rail=len(err), worstMM=float(err.max()), lettering=int(ix.sum()),
                p99MM=float(np.percentile(err[ix], 99)), letteringMaxMM=float(err[ix].max()))


def registration(ref, study, k, pts, triangles, offsets):
    from grid import GRID
    x, y, w, h = CROPS[k]
    if k == 0:
        photo = read(study/'WheelTrace.json')['cars']['A526']
        register = read(study/'WheelCamera.json')['cars']['A526']
        car = next(item for item in GRID if item.id == 'alpine')
        for end in ('rear', 'front'):
            photo[end] = register['probes'][end]['fitted']
        frame, origin, back, _ = side_lens(car, photo)
        screen = pts@frame.T+origin
        homogeneous = np.ones(len(pts))
    else:
        from track_projection import lens
        photo = read(study/'DatumSurvey.json')['oblique']
        theta = np.asarray(photo['views'][0]['pose'])
        screen = project(theta, pts)*6.25
        centre, _, back, distance, _, _ = lens(theta)
        homogeneous = 1.-(pts-centre)@back/distance
    # Clip to the photographed ink pocket. Interpolate at the pixel
    # centres on the visible skin, with homogeneous interpolation in JP.
    clip = screen[triangles]
    inside = ((clip[:, :, 0].min(1)<x+w) & (clip[:, :, 0].max(1)>x) &
              (clip[:, :, 1].min(1)<y+h) & (clip[:, :, 1].max(1)>y))
    fields = np.column_stack((pts, pts+offsets))
    grid = np.full((h, w, 6), 1.e6)
    depth = np.full((h, w), -np.inf)
    for row, ids in zip(clip[inside], triangles[inside], strict=True):
        a, b, c = row
        start = np.maximum([0, 0], np.ceil(row.min(0)-[x+.5, y+.5])).astype(int)
        end = np.minimum([w, h], np.ceil(row.max(0)-[x+.5, y+.5])).astype(int)
        if np.min(end-start) <= 0:
            continue
        matrix = np.column_stack((b-a, c-a))
        if abs(np.linalg.det(matrix)) < 1.e-8:
            continue
        j, i = np.mgrid[start[1]:end[1], start[0]:end[0]].reshape(2, -1)
        param = (np.column_stack((i, j))+[x+.5, y+.5]-a)@np.linalg.inv(matrix).T
        weights = np.column_stack((1.-param.sum(1), param))
        okay = weights.min(1) >= -1.e-6
        if not np.any(okay):
            continue
        j, i = j[okay], i[okay]
        basis = weights[okay]/homogeneous[ids]
        hits = (basis/basis.sum(1)[:, None])@fields[ids]
        toward = hits[:, :3]@back
        near = toward > depth[j, i]
        grid[j[near],i[near]] = hits[near]
        depth[j[near],i[near]] = toward[near]
    image = ref/photo['file']
    assert digest(image) == photo['sha256']
    with Image.open(image) as frame:
        top = y+photo.get('offset', 0)
        rgb = np.asarray(frame.convert('RGB').crop((x, top, x+w, top+h)), float)
    dark = np.clip(((92., 175.)[k]-rgb[:, :, 0])/(43., 95.)[k], 0., 1.)
    # Do not count the upper edge of the chassis or the sky behind it.
    dy, dx = np.mgrid[:h, :w]
    keep = ((dy>2) & (dy<16) & (dx>=2) & (dx<=20)) if k == 0 else (
        (dy>=6) & (dy<31.6+.21*dx) & (dx<42+.72*dy) & (dx>=2))
    return grid[keep], dark[keep]


def projection(mask, record, box, transported=False):
    x, y, w, h = box
    surface, observed = record
    j = 3 if transported else 0
    u = (-surface[:, j]-x)/w+.5
    v = (y-surface[:, j+1])/h+.5
    pred = map_coordinates(mask, [mask.shape[0]*v-.5, mask.shape[1]*u-.5], order=1)
    # Soft Dice on the visible pocket, not geometric accuracy of the part.
    return float(2.*np.sum(pred*observed)/(np.sum(pred**2)+np.sum(observed**2)))


def inspect(root, ref, study, cache=None):
    setup(root)
    from forebody_datum_packet import packet
    if cache is None:
        values = packet(root, test=True)
    else:
        with np.load(cache, allow_pickle=False) as incoming:
            values = {k: incoming[k] for k in incoming.files}
    doc = json.loads(values['manifest'].tobytes())
    assert doc['script'] == digest(HERE/'forebody_datum_packet.py')
    assert doc['source'] == digest(root/'A526-Datum.step')
    assert doc['ink'] == digest(HERE/'forebody_datum_ink.py')
    assert shader() in (HERE/'track.glsl').read_text('utf8')

    def piece(i):
        row, = [r for r in doc['jobs'] if r['local'] == i]
        k = str(row['id'])
        net = (values[k+'v']+np.array(row['origin']))[:, [0, 2, 1]]*[1., 1., -1.]
        delta = values[k+'warp'][:, [0, 2, 1]]*[1000., 1000., -1000.]
        return net, values[k+'f'].astype('i'), delta

    bow, _, movement = piece(17)
    results = transfer(bow, movement)
    p, tri, delta = piece(18)
    a, b, width, height = post_box('A526')
    with Image.open(DIE) as art:
        mask = np.asarray(art.getchannel('A').crop((a, b, a+width, b+height)), float)/255.
    proof = {}
    for i, location in enumerate(('Bahrain', 'Suzuka')):
        record = registration(ref, study, i, p, tri, delta)
        base = POST['A526'][1:5]
        raw, carried, after = (projection(mask, record, base), projection(mask, record, base, True),
                                projection(mask, record, HEEL))
        assert after > max(raw, carried)+.18, (location, raw, carried, after)
        proof[location] = dict(selected=len(record[0]), roi=list(CROPS[i]), previous=raw,
                               transported=carried, registered=after)
    return dict(code='A526', source=doc['source'], lift=results, position=list(HEEL), printFit=proof,
                photos={p: digest(study/p) for p in ('WheelTrace.json','WheelCamera.json','DatumSurvey.json')},
                authors={p.name: digest(p) for p in (Path(__file__), HERE/'forebody_datum_livery.py',
                                                      HERE/'forebody_datum_ink.py', DIE, HERE/'track.glsl')})
