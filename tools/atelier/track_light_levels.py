"""Re-measure the final integrals against the calibrated camera plates.

Run on a local reference library. A report contains region statistics, source
hashes and camera settings only. This measures display values on the fitting
set, not paint spectra, panel dimensions or out-of-sample performance.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

import profile_colour as side
import survey_meter as high
import road_horizon as horizon


def digest(path):
    with path.open('rb') as f:
        return sha256(f.read()).hexdigest()


def reference(folder, item):
    root=folder.resolve(strict=True)
    image=(root/item['file']).resolve(strict=True)
    if not image.is_relative_to(root) or digest(image)!=item['sha256']:
        raise ValueError('Unmatched plate '+item['file'])
    return image


def points(a):
    return np.round(a,3).tolist()


def profile(car, photo, png):
    names,x,y=side.stats(car,photo,png)
    assert tuple(names[:6])==side.BODY
    diff=(y-x)[:6]
    weight=np.array([1.,1.,1.,2.,1.,1.])
    err=np.average(abs(diff),axis=0,weights=weight)
    span=np.average(abs(diff[:,3]-diff[:,0]),weights=weight)
    metrics=dict(luma=float(err[:4].mean()),rgb=float(err[4:7].mean()),
                 colourBalance=float(err[7:].mean()),lumaRange=float(span))
    return dict(order=list(side.BODY),weight=weight.tolist(),levels=side.LEVELS.tolist(),
                columns=['P12','P50','P85','P96','red','green','blue','red-green','blue-green'],
                reference=points(x[:6]),observed=points(y[:6]),
                error={k:round(v,3) for k,v in metrics.items()})


def survey(car, photo, png, blob):
    views=json.loads(Path(high.__file__).with_name('support_views.json').read_bytes())
    w,h=next(v['frame'] for v in views if v['id']==car.id)
    size=(960,round(960*h/w))
    regions=high.masks(car,blob,*size)
    x=high.levels(photo,size,regions)
    y=high.levels(png,size,regions)
    return dict(size=list(size),order=list(high.BANDS),weight=high.WEIGHTS.tolist(),
                levels=high.LEVELS.tolist(),counts=[len(ids) for ids in regions.values()],
                reference=points(x),observed=points(y),error=high.error(y,x))


def angle(car, photo, png, blob):
    size=(960,540)
    regions,pose=horizon.regions(car,blob,size)
    x=horizon.observe(photo,size,horizon.reference_regions(car,size,regions))
    y=horizon.observe(png,size,regions)
    return dict(size=list(size),order=list(regions),weight=horizon.WEIGHT.round(6).tolist(),
                rearShiftPx=horizon.REAR_SHIFT[car.id],
                levels=horizon.LEVELS.tolist(),counts=[len(ids) for ids in regions.values()],
                columns=['P10','P50','P90','P98','red','green','blue','channelRange'],
                openRays=pose['open'],contributors=pose['group'],
                reference=points(x),observed=points(y),error=horizon.compare(y-x))


def readback(track, library, row, car, mesh=None):
    code=car.code.replace(' ','-')
    assert row['model']==code
    blob=(track/'GLB'/(code+'.glb')).read_bytes()
    model=sha256(blob).hexdigest()
    values=dict(code=code,glb=model)
    primary,=[item for item in row['photographs'] if item['usage']=='oblique']
    support,=[item for item in row['photographs'] if item['usage']=='support']
    for view,path,image,setting in (
            ('profile',track/'Profiles'/code,row['profile'],'daylight'),
            ('angle',track/'Studio'/(code+'-angle'),primary,'outdoor'),
            ('survey',track/'Studio'/(code+'-survey'),support,'illumination')):
        proof=json.loads(path.with_suffix('.json').read_bytes())
        png=path.with_suffix('.png')
        if (proof['scene']!=view or proof['glb']!=model or proof['team']!=car.id
                or not proof.get(setting) or digest(png)!=proof['png']):
            raise ValueError('Re-expose '+code+' '+view)
        src=reference(library,image)
        detail=profile(car,src,png) if view=='profile' else {'angle':angle,'survey':survey}[view](car,src,png,blob)
        if view=='profile' and mesh is not None:
            from profile_surfaces import report
            detail['surfaces']=report(mesh,car,src,png)
        values[view]=dict(photo=image['sha256'],png=proof['png'],lights=proof[setting],**detail)
    return values


def build(track, library):
    refs=Path(__file__).resolve().parents[2]/'assets_ref/index.json'
    index=json.loads(refs.read_bytes())['teams']
    mesh=(refs.parents[1]/'Paddock/Resources/Track/Atelier.mesh').read_bytes()
    cars={}
    for c in side.GRID:
        item=readback(track,library,index[c.id],c,mesh)
        cars[c.id]=item
        print(item['code'],item['profile']['error']['luma'],item['angle']['error']['combined'],item['survey']['error']['weighted'],flush=True)
    report=dict(references=digest(refs),luma=side.LUMA.tolist(),cars=cars,
                units='Absolute differences in 8-bit display values on the registered references.',
                profileMethod='Four luma quantiles, mean channels, channel balance and P96 minus P12 span. Double sidepod weight.',
                surfaceMethod='First hit on the mounted Track mesh. Erode one pixel on the tip and two elsewhere. Unweighted region mean. Nose highlights use P85 and P96 on tip and shoulder.',
                angleMethod='Four luma quantiles, RGB means, and channel range (P65 to P96). Five registered patches and five projected surface regions. The separate rear wing sample is reported outside the ten-region mean. Only that sample window in the source image follows the median rear Y residual of the fixed lens. The range does not measure paint colour accuracy.',
                surveyMethod='Five luma quantiles on masked surface regions. Occlusion, edge and background exclusions in survey_meter.',
                limits='Fit check. Not Delta E, independent validation or measured reflectance.')
    assert len(cars)==len(index)==11
    out=track/'Checks'/'LightLevels.json'
    out.write_text(json.dumps(report,ensure_ascii=False,indent=1,allow_nan=False)+'\n',encoding='utf8')


if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('track',type=Path)
    parser.add_argument('library',type=Path)
    args=parser.parse_args()
    build(args.track,args.library)
