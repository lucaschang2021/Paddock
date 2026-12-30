"""Measure a detached Bahrain foil at native resolution.

Two wheel-registered side exposures, one independent oblique and explicit
picks on the front rim. Origin shifts are reported, never baked into the
cameras. The wing fore/aft silhouette is evaluated only on the near side.
"""
from pathlib import Path
import numpy as np
from PIL import Image

from track_projection import side_lens, project
from forebody_wall_fit import read, digest
from geometry import sample
from forebody_sakhir import SEATS

HERE = Path(__file__).resolve().parent
HASH = {
    'test-1.jpg':'5263f2d7c12a2e7e911727f67e7069e113230b958c24fb91105915cfaee2ef09',
    'bahrain-07-redbull.webp':'8d7fb571bbac9be4e724926b69d90e68843378cb43fe1a0f0548911c29906c84',
    'bahrain-14-redbull.webp':'9959506503c861303f848fe08b3f07926ff90704acb6c8dcc8d47a0bd974dc01',
    'bahrain-05-haas.webp':'97d67c5b027e04be1ee10525e48fe4d86056bfbebefa21145427bd8ba78c4a24',
    'bahrain-15-haas.webp':'37ce6b95093257fa7a59bfae0ee6dad759b710c034dc6c44dd6c4f8e2dc8d675',
    'gp-haas-4.webp':'2096cf850bdaf9d0d5fd553af5f03812e0205c52281d8bf7b6cfe3f121677354',
    'gp-redbull-4.webp':'30e2e3ea6e3147d7f7b787077f43fc5b86e72041be8538e7b4259d1ed7607d7f'
}
# Side frames: edge picks are x0,y0,x1,y1. Outermost x of the lip and
# upper y of its leading ring are auxiliary registration landmarks.
MARKS = {
    'RB22': {
        'Side': ((486.,69.5,520.,78.5),(558.,49.)),
        'Track': ((1053.,852.,1132.,872.),(1189.,809.)),
        'Angle': ((1018.,620.,1102.,653.),(1167.,616.))},
    'VF-26': {
        'Side': ((470.,63.,507.,73.5),(544.,54.)),
        'Track': ((1180.,1018.,1252.,1039.),(1312.,998.)),
        'Angle': ((1360.,489.,1646.,531.),(1468.,546.))}
}
# Native hub centres, angles in radians fitted only to the front tyres.
SIDE = {
    'RB22': ('bahrain-07-redbull.webp',-.08422806,.01975264,[2015.27,1116.59],[423.90,1123.8]),
    'VF-26': ('bahrain-15-haas.webp',-.09323351,.02979120,[2087.72,1279.32],[628.83,1289.28])
}
WINDOWS = {
    'RB22': {'Side':(460,11,596,99), 'Track':(910,706,1267,937),
             'Angle':(958,478,1281,687), 'Race':('gp-redbull-4.webp',(1411,72,1955,424))},
    'VF-26': {'Side':(434,12,570,100), 'Track':(1044,884,1401,1115),
              'Angle':(1276,351,1667,604), 'Race':('gp-haas-4.webp',(1299,941,1673,1183))}
}


def cameras(car, work):
    code = car.code
    trace = work/'checks/WheelTrace.json'
    row = read(trace)['cars'][code]
    match = read(work/'checks/WheelCamera.json')
    assert match['trace'] == digest(trace)
    for k in ('front','rear'):
        row[k] = match['cars'][code]['probes'][k]['fitted']
    assert row['file'] == 'test-1.jpg' and row['offset'] == (900 if code == 'VF-26' else 0)
    name, a, e, front, rear = SIDE[code]
    high = side_lens(car, dict(azimuth=a, elevation=e, front=front, rear=rear))
    if code == 'RB22':
        from alternate_views import solve
        alt = read(HERE/'alternate_views.json')[code]
        assert alt['file'] == 'bahrain-14-redbull.webp' and alt['size'] == [2700,1800]
        lens, tyre, hub = solve(car, alt)
        assert tyre < 2. and hub < .6
        lens[4:] *= 2700./alt['width']
    else:
        alt, = [k for k in read(HERE/'support_views.json') if k['id'] == car.id]
        assert alt['file'] == 'bahrain-05-haas.webp'
        lens = np.array(alt['lens'], float)
        lens[4:] *= 2700./alt['frame'][0]
    return {
        'Side': ('under',side_lens(car,row),WINDOWS[code]['Side'],row['file'],(0,row['offset'])),
        'Track': ('under',high,WINDOWS[code]['Track'],name,(0,0)),
        'Angle': ('pad',list(lens),WINDOWS[code]['Angle'],alt['file'],(0,0))
    }


def region(points):
    return np.r_[points.min(0),points.max(0)]


def centre(box):
    return .5*(box[:2]+box[2:])


def survey(car, work, parts, sides):
    ref = work.parent/'shared/reference'
    code = car.code
    c = sample(parts[SEATS[code][0]])[0]
    rim = c[c[:,:,0].mean(axis=1).argmin()]
    poses = cameras(car,work)
    files = [job[3] for job in poses.values()]+[WINDOWS[code]['Race'][0]]
    keys = {k:digest(ref/k) for k in files}
    assert all(keys[k] == HASH[k] for k in files)
    out = {}
    for key, (method, pose, window, file, offset) in poses.items():
        target, anchor = (np.array(a) for a in MARKS[code][key])
        def screen(xyz):
            if method == 'under':
                return xyz@pose[0].T+pose[1]
            return project(pose,xyz)
        bounds = region(screen(rim))
        both = key == 'Angle' and code == 'VF-26'
        pts = np.vstack(sides) if both else sides[0]
        box = region(screen(pts))
        reference = centre(bounds) if key == 'Angle' else bounds[[2,1]]
        relative = centre(box)-centre(target)-(reference-anchor)
        size = (box[2:]-box[:2])-(target[2:]-target[:2])
        raw = centre(box)-centre(target)
        with Image.open(ref/file) as image:
            x0,y0,x1,y1 = np.array(window)+np.tile(offset,2)
            assert 0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height
            if key == 'Track':
                r = np.array(image.crop(tuple(target.astype(int))).convert('RGB'))[:,:,0]
                assert (r < 77).mean() > .46
        assert np.all(box[:2] > window[:2]) and np.all(box[2:] < window[2:])
        out[key] = dict(file=file,window=window,offset=offset,
                        target=target.tolist(),rim=anchor.tolist(),both=both,
                        box=box.round(4).tolist(),rimModel=reference.round(4).tolist(),
                        centrePx=raw.round(4).tolist(),sizePx=size.round(4).tolist(),
                        lipRelativePx=relative.round(4).tolist())
    return dict(views=out,references=keys)
