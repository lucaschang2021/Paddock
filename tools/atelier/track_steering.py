"""Check the optional photographed steering pose against actual GLB tyres.

Applies the fixed projective camera used by oblique.py. This comparison
is a fit to visible tyre edges, not an independent estimate of wheel lock.
Standing car, CAD, photo registration and body comparisons are unchanged.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct

import numpy as np

from grid import GRID
from track_projection import STEER,steered,steering_metrics


def tyres(path):
    with open(path,'rb') as src:
        magic,version,size,length,chunk=struct.unpack('<5I',src.read(20))
        assert magic==0x46546c67 and version==2 and size==path.stat().st_size and chunk==0x4e4f534a
        doc=json.loads(src.read(length))
        start=length+28
        for name in ('Front left','Front right'):
            mesh=next(m for m in doc['meshes'] if m['name']==name)
            vertex=next(p for p in mesh['primitives']
                        if doc['materials'][p['material']]['name'].startswith('Slick'))
            item=doc['accessors'][vertex['attributes']['POSITION']]
            section=doc['bufferViews'][item['bufferView']]
            assert item['type']=='VEC3' and item['componentType']==5126
            assert section.get('byteStride',12)==12
            src.seek(start+section.get('byteOffset',0)+item.get('byteOffset',0))
            yield np.frombuffer(src.read(item['count']*12),dtype='<f4').reshape(-1,3).astype(float)*1000.


def shot(car,case,source,studio):
    code=car.code.replace(' ','-')
    path=source/(code+'.glb')
    front=list(tyres(path))
    before,after=steering_metrics(car,case,front)
    spec=STEER.get(car.id,0.)
    degree=[float(np.degrees(steered(car,s)[2])) for s in (-1,1)]
    if after>before+.008:raise ValueError(f'Check front tyre fit on {code}, {before} to {after}')
    print(code,round(before,3),'->',round(after,3),degree,flush=True)
    digest=sha256(path.read_bytes()).hexdigest()
    if studio:
        receipt=json.loads((studio/(code+'-angle.json')).read_text(encoding='utf8'))
        assert receipt['glb']==digest
        assert abs(receipt['steeringDeg']-spec)<.0001
        assert abs(receipt['frontRestPx']-before)<.001
        assert abs(receipt['frontPosedPx']-after)<.001
        assert receipt['registration']<.19
    return dict(team=car.id,stem=code,glb=digest,steeringDeg=spec,
                leftDeg=degree[0],rightDeg=degree[1],beforePx=before,afterPx=after,
                samples=int(np.isfinite(np.array(case['tyres'][:2],float)).sum()))


if __name__=='__main__':
    arg=ArgumentParser()
    arg.add_argument('source',type=Path,help='Directory containing the 11 track GLBs')
    arg.add_argument('--studio',type=Path)
    arg.add_argument('--report',type=Path)
    opts=arg.parse_args()
    data=json.loads(Path(__file__).with_name('oblique.json').read_text(encoding='utf8'))
    items=[shot(c,next(d for d in data if d['id']==c.id),opts.source,opts.studio) for c in GRID]
    def average(key):
        return float(np.average([e[key] for e in items],weights=[e['samples'] for e in items]))
    report=dict(vehicles=items,beforePx=average('beforePx'),afterPx=average('afterPx'),
                edges=sum(e['samples'] for e in items),checkedStudio=bool(opts.studio),
                evaluation='Front tyre edge fit at 768x432, fixed lens. Illustration only, no telemetry.')
    assert report['afterPx']<report['beforePx']
    if opts.report:
        opts.report.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8',newline='\n')
