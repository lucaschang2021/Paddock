"""Offline aperture checks on the installed circuit assembly.

Run python tools/atelier/track_intake_check.py report.json [--step Track/STEP].
The public side views supplied registration estimates, not production
dimensions. No photographs, image masks or network access are required.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import os

os.environ.setdefault('ATELIER_SERIES','track')
ROOT = Path(__file__).resolve().parent

import numpy as np
from scipy.ndimage import binary_fill_holes, label
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import trimesh

from assembly import offset, shared, specific
from geometry import sample
from contacts import points
from edition import TRACK
from grid import GRID
from track_projection import side_lens

# Hand-marked limits in the 1200 px row-local frame, right/bottom exclusive.
# The last two quantities are the approximate forward edge of the support
# and the estimated area of the exposed background. Small coloured edges,
# glare and the tan background on FW48 make the limits uncertain by 1-2 px.
# Plate and row identifiers, URLs and lens parameters come from bahrain.json.
REFERENCES = {
    'mercedes':     (503,98,514,111,533,111),
    'ferrari':      (515,82,533,101,546,243),
    'mclaren':      (504,89,513, 96,529, 49),
    'redbull':      (526,98,535,106,557, 51),
    'aston_martin': (511,75,516, 87,527, 46),
    'alpine':       (498,70,505, 84,521, 85),
    'williams':     (518,71,530, 79,546, 77),
    'haas':         (510,92,524, 99,543, 87),
    'audi':         (501,74,509, 81,527, 48),
    'cadillac':     (503,72,509, 82,526, 44),
}
BRIDGE = 'Roll hoop bridge'
HOOD = {BRIDGE,'Roll hoop intake','Airbox splitter','Airbox horn',
        'Dorsal fin','Engine cowling'}
SCALE = 8
LIMITS = dict(maxEdgeErrorPx=2.,maxSupportErrorPx=2.,maxAreaFractionError=.2,
              maxObstructedFraction=.01)


def require(value,message):
    if not value:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def visibility(c,parts,bridge,row):
    left,top,right,bottom,front,area = REFERENCES[c.id]
    uv,origin,back,k = side_lens(c,row)
    x,y,x1,y1 = left-23,top-14,front+9,bottom+12
    # Check both sides of every mounted part, including machined solids.
    # A 1 px guard is wider than the quantisation displacement.
    def in_frame(piece):
        if piece.kind=='machined':
            from sculpt import part_mesh
            vertices=part_mesh(piece)[0][:,:3]
        else:
            vertices=sample(piece)[0].reshape(-1,3)
        image = vertices@uv.T + origin + offset(c,piece.group)*uv[:,0]
        return (np.all(image.max(axis=0) >= (x-1,y-1)) and
                np.all(image.min(axis=0) <= (x1+1,y1+1)))
    support = parts[bridge]
    parts = [p for p in parts if in_frame(p)]
    bridge = next(i for i,p in enumerate(parts) if p is support)
    # The beam is a solid ring. Inspect its topology after the same 1/8 mm
    # position quantisation and zero-area rejection as the display mesh.
    v,f,ids = points(c,parts)
    p = np.rint(v[:,:3]*8).astype(np.int64)
    q = p[f]
    keep = np.any(np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]),axis=1)
    f,ids = f[keep],ids[keep]
    p = p.astype(np.float32)/8.
    index,inverse = np.unique(f[ids==bridge],return_inverse=True)
    solid = trimesh.Trimesh(vertices=p[index],faces=inverse.reshape(-1,3))
    require(solid.is_volume and solid.is_watertight and solid.body_count==1
            and solid.euler_number==0,'Expected one closed genus-one bridge')
    # Cull only triangles whose projected bounds are completely outside
    # the frame. The remaining rays include both sides and the full car.
    tri = (p@uv.T+origin)[f]
    active = ((tri.max(axis=1)>=[x,y]) & (tri.min(axis=1)<=[x1,y1])).all(axis=1)
    f,ids = f[active],ids[active]
    s = SCALE
    yy,xx = np.mgrid[y*s:y1*s,x*s:x1*s]
    samples = (np.stack((xx,yy),axis=-1)+.5)/s
    start = (samples.reshape(-1,2)-origin)@uv/k**2 + back*4000.
    rays = np.broadcast_to(-back,start.shape).astype('f',order='C')
    start = start.astype('f',order='C')

    def cast(use):
        faces = f[use]
        require(len(faces)>0,'No faces in the measurement frame')
        scene = EmbreeScene()
        mesh = TriangleMesh(scene,p,faces)  # Keep the geometry alive until run() returns.
        hit = scene.run(start,rays,output=1)['primID']
        return np.where(hit<0,-1,ids[use][hit]).reshape(xx.shape)

    shell = cast(ids==bridge)>=0
    hood = cast(np.isin(ids,[i for i,piece in enumerate(parts)
                             if piece.name in HOOD]))>=0
    car = cast(slice(None))
    opening = binary_fill_holes(shell)&~shell
    require(label(opening)[1]==1,'The bridge must have one through passage')
    blocked = opening&(car>=0)
    clear = opening&~blocked
    require(clear.any(),'Passage completely obstructed')
    silhouette = (binary_fill_holes(car>=0)&(car<0))
    islands,n = label(silhouette)
    counts = np.bincount(islands.ravel())[1:]
    require(n>=1 and np.sum(counts>=s*s)==1 and np.all(silhouette[clear]),
            'Unexpected gap in the mounted roll structure')
    # Compare the isolated bridge with the assembled silhouette separately:
    # a decal or a gap out to the background cannot pass as a bore.
    pts = samples[clear]
    bounds = np.r_[pts.min(axis=0)-.5/s,pts.max(axis=0)+.5/s]
    ref = np.array([left,top,right,bottom])
    delta = bounds-ref
    strip = hood[(top-y)*s:(bottom-y)*s]
    require(np.all(strip.any(axis=1)),'Support misses the measurement strip')
    lip = x1 - float(np.median(np.argmax(strip[:,::-1],axis=1)))/s
    ratio = float(blocked.sum())/opening.sum()
    measured = float(clear.sum())/s**2
    blockers = Counter(parts[i].name for i in car[blocked])
    result = dict(referenceBox=ref.tolist(),box=bounds.tolist(),edgeError=delta.tolist(),
                  referenceSupportX=front,supportX=lip,referenceArea=area,area=measured,
                  isolatedArea=float(opening.sum())/s**2,obstructedFraction=round(float(ratio),6),
                  blockingArea={name:n/s**2 for name,n in sorted(blockers.items())},
                  eulerNumber=int(solid.euler_number),triangles=len(solid.faces))
    failures = []
    if np.max(np.abs(delta))>LIMITS['maxEdgeErrorPx']:
        failures.append('window bounds')
    if abs(lip-front)>LIMITS['maxSupportErrorPx']:
        failures.append('support position')
    if abs(measured/area-1.)>LIMITS['maxAreaFractionError']:
        failures.append('visible area')
    if ratio>LIMITS['maxObstructedFraction']:
        failures.append('occluded by '+', '.join(blockers))
    return result,failures


def step_lines(c,row,folder):
    """Probe the re-opened STEP, using the measured centre and leading post."""
    from OCP.gp import gp_Dir,gp_Lin
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from step import point
    path = folder/(c.code.replace(' ','-')+'.step')
    require(path.is_file(),'Missing '+path.name)
    reader = STEPControl_Reader()
    require(reader.ReadFile(str(path))==IFSelect_RetDone and reader.TransferRoots()==1,
            'Cannot reopen '+path.name)
    walk = IntCurvesFace_ShapeIntersector()
    walk.Load(reader.OneShape(),1.e-6)
    uv,origin,back,_ = side_lens(c,row)
    left,top,right,bottom,front,_ = REFERENCES[c.id]
    def cast(u,direction):
        x,y = np.linalg.solve(uv[:,:2],np.array([u,(top+bottom)*.5])-origin)
        line = gp_Lin(point(x,y,0.),direction)
        walk.Perform(line,-1400.,1400.)
        require(walk.IsDone(),'STEP line intersection failed')
        return int(walk.NbPnt())
    # Y-up model coordinates become (X,-Z,Y) in the engineering file.
    transverse = gp_Dir(0.,-1.,0.)
    camera = gp_Dir(float(back[0]),float(-back[2]),float(back[1]))
    centre = (left+right)*.5
    result = dict(file=path.name,sha256=digest(path),centreHits=cast(centre,transverse),
                  cameraHits=cast(centre,camera),postHits=cast((front+right)*.5,transverse))
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    parser.add_argument('--step',type=Path,help='directory of exported circuit .step assemblies')
    args = parser.parse_args()
    if not TRACK:
        parser.error('Set ATELIER_SERIES=track for this check.')
    require({c.id for c in GRID}==set(REFERENCES)|{'rb'},'Unexpected circuit line-up')
    study = json.loads((ROOT/'bahrain.json').read_bytes())
    rows = {r['id']:r for r in study['studies']}
    common = shared()
    records = []
    for c in GRID:
        row = rows[c.id]
        rec = dict(code=c.code,plate=row['plate'],row=row['row'],failures=[])
        records.append(rec)
        try:
            parts = common + specific(c)
            found = [i for i,p in enumerate(parts) if p.name==BRIDGE]
            if c.id=='rb':
                rec['status'] = 'No distinct passage resolved in the reference. No bridge added.'
                require(not found,'Unmeasured bridge on VCARB 03')
            else:
                require(len(found)==1,'Expected one installed bridge')
                i = found[0]
                require(parts[i].group==5 and parts[i].kind=='periodic',
                        'Unexpected roll structure group or topology')
                rec['projection'],rec['failures'] = visibility(c,parts,i,row)
                if args.step:
                    rays = rec['step'] = step_lines(c,row,args.step)
                    if rays['centreHits'] or rays['cameraHits'] or rays['postHits']<2:
                        rec['failures'].append('STEP through passage or leading post')
        except Exception as exc:
            rec['failures'].append(f'{type(exc).__name__} {exc}')
        rec['passed'] = not rec['failures']
        print(c.code,'OK' if rec['passed'] else ', '.join(rec['failures']),flush=True)
    report = dict(passed=all(r['passed'] for r in records),windowCount=len(REFERENCES),
        description='Side-view estimates in 1200 px row coordinates. Areas in px^2. '
                    'Bounds exclude the right and bottom edges. Inferred passage depth and '
                    'hidden supports cannot be established from a single photographic angle. '
                    'The optional STEP probes sample the bore and post, not structural strength.',
        sources=[study['source'],study['second']],samplesPerPixel=SCALE**2,limits=LIMITS,
        modelSHA256=digest(ROOT/'track_intake.py'),studySHA256=digest(ROOT/'bahrain.json'),
        cars=records)
    args.report.parent.mkdir(exist_ok=True,parents=True)
    args.report.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    if not report['passed']:
        raise SystemExit('Roll-structure check failed. See the individual car records.')


if __name__=='__main__':
    main()
