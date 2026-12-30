"""A526 optional ride-up trial. No geometry or camera edits are written.

Move both edges together, taper to zero before the monocoque seam, and
test native photographs at their own pixel scales. The chassis, wheels
and front wing never become fitting parameters. This is a silhouette
test. A passing example would still need its own new seats and motion test.
"""
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
from PIL import Image

from forebody_chin import apply
from forebody_photograph import setup,cap,measure
from forebody_wall_fit import read,digest


def screen(root,work):
    setup(root)
    import alpine_probe as a
    from forebody_datum_survey import surfaces,samples,side,japan
    from forebody_front_package import fingerprint
    from track_projection import project
    from track_root_check import bounds

    car,_,prior=surfaces(root)
    issued=apply(car,prior)
    part=issued[0]
    code='A526'
    log=read(root/'Checks/A526-Chin.json')['photos']
    study=work/'checks'
    ref=work.parent/'shared/reference'
    reg=read(study/'WheelCamera.json')['cars'][code]
    guide=read(study/'DatumSurvey.json')['oblique']
    assert fingerprint(part.data[0])==log['nose']
    for file,h in log['photos'].items():
        assert digest(ref/file)==h
    points={k:np.array(v)for k,v in guide['target'].items()}
    lens=a.Fit(car)
    high=next(t for t in read(a.SRC/'support_views.json') if t['id']==car.id)
    hi=high['file']
    assert hi=='bahrain-17-alpine.webp'
    with Image.open(ref/hi) as im:
        assert im.width==2700
        band=np.asarray(im.crop((0,0,im.width,336)))
        pix=np.round(band[:,:,:3]@[.299,.587,.114],1)
    xs=np.arange(2283,2293)
    front=max(a.peak(pix[y],2287,2303,.9)for y in range(264,285))
    high_edges=np.array([[a.peak(pix[:,x],235,274,.76,-1),a.peak(pix[:,x],274,306,.76)]
                         for x in xs]).T
    results=[]
    for rise in (0.,3.,6.,9.,12.,15.):
        pts=part.data[0].copy()
        pts[:6,:,1]+=np.array([1.,1.,1.,1.,.85,.25])[:,None]*rise
        assert np.allclose(np.ptp(pts[:,:,1],axis=1),np.ptp(part.data[0][:,:,1],axis=1))
        m=issued.copy()
        m[0]=replace(part,data=(pts,*part.data[1:]))
        g=samples(m)
        profile=side(car,g,reg)['groups']
        low=[japan(g,r['pose'],points,6.25)['nose'] for r in guide['views']]
        if not rise:
            assert [r['after'] for r in log['oblique']]==low
        z=cap(m[0])
        q=project(high['lens'],z.reshape(-1,3)).reshape(*z.shape[:2],2)*(2700./830.)
        xpos=q[:,:,0].max()
        # Register only in X. Preserve the photographed Y origin.
        delta=np.array(bounds([q],xs+.5+xpos-front))-high_edges
        bahrain=dict(tipOffsetX=xpos-front,top=measure(delta[0]),bottom=measure(delta[1]),
                     depth=measure(delta[1]-delta[0]))
        result=dict(riseMM=rise,side={k:profile[k]['mae'] for k in ('root','crest','chin')},
                    suzuka=low,frontal=measure(lens.errors(pts)),bahrain=bahrain)
        results.append(result)
        print(rise,[round(z,2) for z in result['side'].values()],
              'JP',low[0]['mae'],round(np.median([t['mae'] for t in low]),3),
              'front',result['frontal']['mae'],'BH',bahrain['top']['mae'],bahrain['bottom']['mae'],
              'depth',bahrain['depth']['mae'],flush=True)
    return dict(nose=log['nose'],reference=log['photos'],trials=results)
