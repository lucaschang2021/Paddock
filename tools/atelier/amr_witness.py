"""Independent AMR26 Bahrain front three-quarter witness, native photo pixels.

Run with the shared reference directory. The parked car gives an estimated
pinhole pose, not EXIF data. The near side is +Z. Compare the visible painted
envelope (GLB groups 4 and 5, Livery.circuit) on each specified scanline.
Exclude carbon stays, suspension, wing pylons and test wires.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image
from scipy.optimize import least_squares

from track_projection import lens, project


PHOTO = 'bahrain-01-aston_martin.webp'
PHOTO_ID = '59aed38e5ca37e8f2220a235ad764b05ffb20b825dee74cbb0bb55f7f19875fd'
FRAME = [3200, 1800]
LENS = [-25.211221265, 12.372302138, -4.299363794, 156.369401893,
        .680963447, 1753.260401079, 928.935223624]

# Frozen mm support vertices from AMR26.glb, SHA256
# ec2a2517ad40f6af08e66f89efd23aee63a9fd1a1eb002f1b26d3161efcd528b.
# Each pair is one slick (groups 8..11), then front and rear endplates.
# Last two are approximate outboard rim lip centres. The rear lock indicator
# sits deep inside the wheel and is not a reliable centre in this view.
# X,Y,Z, image normal u,v, observed u*x+v*y, tolerance in source pixels.
CONTROL = np.array([
    [-1977.919,378.394,-918.070, -1,0,-624,3],
    [-1566.791,700.005,-862.844, 0,-1,-956,3],
    [-1566.689,699.754,848.818, 0,-1,-986,3],
    [-1324.589,267.526,923.589, 1,0,1962,3],
    [1450.974,521.761,-922.787, -1,-.17,-1583.5-.17*610,4],
    [1823.765,703.378,-879.330, 0,-1,-441.5,4],
    [1823.979,702.072,784.110, 0,-1,-465,3],
    [2064.664,286.450,932.063, 1,0,2902,3],
    [-2593.351,102.008,-899.600, -1,0,-467,14],
    [-2137.976,87.620,899.600, 1,0,1749,16],
    [1917.949,906.372,-568.018, -1,0,-1900,15],
    [2450.765,777.000,562.927, 1,0,2766,15],
    [-1645,360.3,930.8, 1,0,1885,12], [-1645,360.3,930.8, 0,1,1222,7],
    [1745,359.6,938.4, 1,0,2819,10], [1745,359.6,938.4, 0,1,699,7],
])

# x,y, comparison, feature, estimated read radius, local scan slope.
# xMax at fixed y, yMin at fixed x. White ink ends inside the lower shoulder,
# so xAtLeast is a one-sided constraint only. Do not fit that ink as an edge.
ANCHORS = [
    (2260,516.5,'yMin','outlet crown',2,.2),
    (2302.5,530,'xMax','outlet top round',2,1.45),
    (2316.5,545,'xMax','outlet outer radius',2,.7),
    (2328.5,571,'xMax','outlet dark lip',3,.25),
    (2244.5,730,'xMax','waist below outlet',2,.2),
    (2248.5,740,'xMax','shoulder return',2,.55),
    (2255.5,750,'xMax','shoulder return',2,1.05),
    (2266.5,758,'xMax','shoulder flare',2,1.4),
    (2326,830,'xAtLeast','lower shoulder visible ink',2,.25),
    (2325,855,'xAtLeast','lower shoulder visible ink',2,-.6),
]


def residual(t):
    return (project(t,CONTROL[:,:3])*CONTROL[:,3:5]).sum(1)-CONTROL[:,5]


def solve(drop=(), prior=100.):
    keep = np.ones(len(CONTROL),bool)
    keep[list(drop)] = False
    def objective(t):
        return np.r_[(residual(t)/CONTROL[:,6])[keep], np.log(t[3]/prior)/.7]
    fit = least_squares(objective, [-25,12.4,-4.3,125,.68,1755,925],
        loss='soft_l1', f_scale=1.8, bounds=([-36,4,-12,24,.5,1500,750],
                                            [-14,20,4,350,.85,1900,1100]))
    if not fit.success:
        raise ValueError(fit.message)
    return fit.x


def result(reference):
    photo = Path(reference)/PHOTO
    assert sha256(photo.read_bytes()).hexdigest() == PHOTO_ID
    with Image.open(photo) as im:
        assert list(im.size) == FRAME
        green = np.asarray(im.convert('RGB'))[:,:,1].astype(int)
    assert np.allclose(solve(),LENS,rtol=1e-5,atol=1e-4)
    # Refit without each wheel or auxiliary family. Also vary the distance
    # prior. Report worst local shift at fixed scan coordinate across depths
    # 0..2 m behind the car centre, not a statistical confidence interval.
    variants = [solve(k) for k in ((0,1),(2,3,12,13),(4,5),(6,7,14,15),
                                   (8,9,10,11),(12,13,14,15))]
    variants += [solve(prior=d) for d in (40.,200.)]
    centre,frame,back,d,scale,c = lens(LENS)
    anchors = []
    for x,y,mode,name,read,slope in ANCHORS:
        i,j = int(x),int(y)
        if mode == 'xAtLeast':
            assert green[j,i] > 100
        else:
            line = green[:,i] if mode=='yMin' else -green[j]
            k = j if mode=='yMin' else i
            assert np.diff(line[k-2:k+4]).argmax() == 2
        xy = np.array([x,y])
        ray = (xy-c)@frame/scale
        p = centre+ray+np.arange(0.,2001.,500.)[:,None]*(ray/d-back)
        normal = [-slope,1] if mode=='yMin' else [1,-slope]
        shift = max(abs((project(t,p)-xy)@normal).max() for t in variants)
        anchors.append(dict(x=x,y=y,mode=mode,feature=name,readPx=read,
                            posePx=round(float(shift),2)))
    errors = np.abs(residual(LENS))
    return dict(photo=PHOTO,sha256=PHOTO_ID,frame=FRAME,lens=LENS,
                maePx=dict(tyres=round(float(errors[:8].mean()),2),
                           wings=round(float(errors[8:12].mean()),2),
                           rims=round(float(errors[12:].mean()),2)),anchors=anchors)


if __name__ == '__main__':
    print(json.dumps(result(sys.argv[1]),separators=(',',':')))
