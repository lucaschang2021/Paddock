"""Register the retained pre-keel body and today's assembly in the same images.

This read-only check rebuilds only the position and index buffers of the old
exterior. The static running gear is shared. Vertex AO is immaterial for
ray intersections. Neither a second .mesh nor the original photos are saved.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import struct

import numpy as np

os.environ['ATELIER_SERIES']='track'
from edition import ASSETS
from grid import GRID
from mobile_geometry import unique
from sculpt import model,encode
from track_nose_check import prior_keel,sequence,BEFORE_KEEL
import oblique
import registration


def load(path):
    return json.loads(path.read_bytes())


def replay(data,i,c):
    old=prior_keel(c)
    code=c.code.replace(' ','-')
    assert sequence(old)[1].hexdigest()==BEFORE_KEEL[code]
    layout=[]
    shell=model(unique(c,old),layout=layout)
    dims,body=encode(shell,np.zeros(len(shell[0])),layout=layout)
    # Only two entries are read, the fixed running gear and this exact car.
    old_offset=struct.unpack_from('<I',data,32)[0]
    trial=bytearray(data[:old_offset])
    struct.pack_into('<4I',trial,16*(i+2),len(trial),*dims)
    trial.extend(body)
    assert struct.unpack_from('<I',trial,16)[0]>=16*(len(GRID)+2)
    return trial


def changes(keys,observed,old,new):
    a,b=map(lambda q:np.linalg.norm(np.subtract(q,observed),axis=1),(old,new))
    return [dict(region=k,old=round(float(x),4),new=round(float(y),4),id=i+1)
            for i,(k,x,y) in enumerate(zip(keys,a,b,strict=True)) if abs(x-y)>1.e-6]


def compare(root,out):
    src=(ASSETS/'Atelier.mesh').read_bytes()
    studies=load(registration.SOURCE)['studies']
    angles=load(oblique.SOURCE)
    side=load(root/'Checks'/'Side.json')
    view=load(root/'Checks'/'Angles.json')
    assert sha256(src).hexdigest()==side['mesh']==view['mesh']
    assert side['survey']==sha256(registration.SOURCE.read_bytes()).hexdigest()
    assert view['survey']==sha256(oblique.SOURCE.read_bytes()).hexdigest()
    assert len(studies)==len(angles)==len(view['cars'])==len(side['cars'])==len(GRID)
    data={}
    for i,c in enumerate(GRID):
        code=c.code.replace(' ','-')
        item=next(s for s in studies if s['id']==c.id)
        theta=angles[i]
        before=replay(src,i,c)
        a,b=registration.measure(before,c,item),side['cars'][i]
        g,h=oblique.evaluate(before,c,theta),view['cars'][i]
        assert a['id']==b['id']==g['id']==h['id']==theta['id']==c.id
        left,right=g['points'],h['points']
        for p,q in zip(left,right,strict=True):
            assert p['observed']==q['observed'] and p['name']==q['name']
        x=changes(registration.GROUPS,item['points'],a['matched'],b['matched'])
        y=changes([p['name'] for p in left],[p['observed'] for p in left],
                  [p['matched'] for p in left],[p['matched'] for p in right])
        assert all(p['region'] in ('nose','plane','wing','halo') for p in x+y),(code,x,y)
        data[code]=dict(source=BEFORE_KEEL[code],side=[a['meanPercent'],b['meanPercent']],
                        oblique=[g['meanPixels'],h['meanPixels']],sideChanges=x,obliqueChanges=y)
        print(code,data[code]['side'],data[code]['oblique'],flush=True)
    means={k:np.mean([d[k] for d in data.values()],axis=0).round(6).tolist() for k in ('side','oblique')}
    assert abs(means['side'][1]-side['meanPercent'])<.00006
    assert abs(means['oblique'][1]-view['meanPixels'])<.0006
    record=dict(mesh=side['mesh'],sideSource=side['survey'],obliqueSource=view['survey'],means=means,cars=data,
                measure='Side in percent of projected wheelbase, oblique in original crop pixels, equal weight per car. Per point changes in px.')
    print(means,flush=True)
    assert out.name=='Keel-Measure.json' and not out.is_symlink() and not out.resolve().is_relative_to(root.resolve())
    out.write_text(json.dumps(record,indent=1,allow_nan=False)+'\n',encoding='utf8')


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('track',type=Path)
    cli.add_argument('report',type=Path)
    args=cli.parse_args()
    compare(args.track,args.report)
