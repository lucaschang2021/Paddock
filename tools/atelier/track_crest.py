"""Extra probes of the upper nose using the existing axle cameras.

Run with the directory containing the two locally held full side contact
sheets. No photographs or cropped images are written. The colour gradient
can catch a stripe or a track boundary, so the raw readings are retained.
These are adjacent samples of the same exposures, not an independent view.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
SOURCE = HERE / 'nose_transitions.json'


def locate(im, x, stations, ordinates):
    """Strongest local colour change, vertical step 2 px, 4.5 px footprint."""
    y = np.interp(x, stations, ordinates)
    slope = np.interp(x, stations, np.gradient(ordinates, 20.))
    from scipy.ndimage import map_coordinates
    t = np.arange(-6., 6.001, .125)
    w = np.arange(-2., 3., .5)
    j = y + slope*w + t[:, None]
    ij = [j-.5, np.broadcast_to(x+w-.5, j.shape)]
    strip = np.stack([map_coordinates(im[:, :, k], ij, order=1)
                      for k in range(3)], axis=-1)
    rgb = np.median(strip, axis=1)
    gradient = np.linalg.norm(rgb[16:]-rgb[:-16], axis=-1)*.5
    dy = t[8:-8]
    peak = (gradient*np.exp(-.5*(dy/3.5)**2)).argmax()
    near = abs(dy-dy[peak]) <= 1.
    delta = (gradient[near]*dy[near]).sum()/max(.00001, gradient[near].sum())
    return [int(x), round(float(y+delta), 3), round(float(gradient[peak]), 2)]


def capture(folder):
    from PIL import Image
    from track_review import SHEETS
    studies = {s['id']:s for s in json.loads((HERE/'bahrain.json').read_bytes())['studies']}
    cases = json.loads((HERE/'forebody_points.json').read_bytes())['cars']
    data = dict(schema=1, sources=[], cars={})
    plates = {}
    for i, (_, expected) in enumerate(SHEETS, 1):
        source = folder/f'test-{i}.jpg'
        if sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f'Unmatched Bahrain side photograph {i}')
        data['sources'].append(expected)
        with Image.open(source) as picture:
            assert picture.size == (1200, 1500)
            plates[i] = np.asarray(picture, dtype='f')
    for code, ref in cases.items():
        s = studies[ref['id']]
        h = s['frame'][1]
        image = plates[s['plate']][(s['row']-1)*h:s['row']*h]
        u, *v = ref['nose']
        stations = u + 20*np.arange(len(v))
        def pick(x):
            return locate(image, x, stations, np.array(v))
        half = [pick(x) for x in stations[:-1]+10]
        # Keep the original landmark ordinates. Use identical abscissas.
        probe = []
        for x, old_y in s['points'][2:5]:
            _, edge, strength = pick(x)
            probe.append([x, old_y, edge, strength])
        data['cars'][code] = dict(half=half, legacy=probe)
    return data


def column_offset(code):
    """Mean distance from the three old marks to local colour transitions."""
    rows = np.asarray(json.loads(SOURCE.read_bytes())['cars'][code]['legacy'])
    return float(np.mean(abs(rows[:, 1]-rows[:, 2])))


def diagnostic(code, side, first, intermediate, installed):
    """Three distinct checks on frozen, unretouched image coordinates.

    Preserve the original five-point and oblique survey, including
    unfavourable changes. At the three intermediate columns also compare
    the *physical* upper edge to the photograph's colour transition.
    """
    from geometry import Piece, sample
    from registration import lens
    from grid import GRID
    from track_root_check import bounds, REFERENCE
    row = json.loads(SOURCE.read_bytes())['cars'][code]
    target = REFERENCE['cars'][code]
    car = next(c for c in GRID if c.id == target['id'])
    assert target['id'] == side['id']
    uv, o, *_ = lens(car, side)
    u, *crest = target['nose']
    x = u + 20*np.arange(len(crest))
    u1, y1, g1 = np.array(row['half']).T
    u2, orig, y2, g2 = np.array(row['legacy']).T
    assert np.array_equal(u1, x[:-1]+10)
    assert np.array_equal(np.column_stack((u2,orig)), side['points'][2:5])
    assert np.min(np.r_[g1,g2])>0.
    def errors(net, *, current=False):
        # Refine at the actual split as in track_mould.form. Its inserted
        # knots also determine where the display samples adjacent intervals.
        from track_mould import BULKHEAD
        dx,width,depth = BULKHEAD[car.id]
        if current:
            # Use the assembled patch with its actual sampling. In particular
            # the sealed RB22 access port uses twice the old angular density.
            from assembly import specific
            piece=next(p for p in specific(car) if p.name=='Survival cell and nose')
            assert np.array_equal(piece.data[0],net), code
            assert piece.seams==((car.front+dx,width,depth),)
        else:
            piece=Piece('Body',0,1,'skin',(net,6,2),())
            piece.seams=((car.front+dx,width,depth),)
        mesh = sample(piece)[0]
        points = mesh@uv.T+o
        def differences(xs, ys):
            return np.round(bounds([points],xs)[0]-ys,4).tolist()
        return dict(upper=differences(x,crest), half=differences(u1,y1), legacy=differences(u2,y2))
    values = dict(early=errors(first), root=errors(intermediate), current=errors(installed,current=True))
    for band in ('upper','half','legacy'):
        early, mid, end = [np.mean(np.abs(z[band])) for z in values.values()]
        if not (end < early and end <= mid):
            raise ValueError(('Recheck upper contour',code,band,early,mid,end))
    return values


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    measured = capture(parser.parse_args().reference)
    if measured != json.loads(SOURCE.read_bytes()):
        raise ValueError('Pixel transitions differ from frozen evidence')
    print('104 interleaved edge probes and 33 legacy columns agree')
