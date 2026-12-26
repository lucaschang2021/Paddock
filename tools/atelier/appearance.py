"""Compare fixed-lens WebGL buffers with the Cycles originals in display space.

This is a regression check on two lighting implementations, not a comparison
with manufacturers' paint measurements. The mean covers all three channels
and the full frame. A second measurement excludes the unchanged background.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image,ImageFilter

from comparison import KEYS

HERE=Path(__file__).resolve().parent
SIZE=(848,530)
SIGMA=.82


def pixels(path,live=False):
    with Image.open(path) as source:
        if live:
            assert source.size==SIZE,path
        assert source.width*5==source.height*8,path
        rgb=source.convert('RGB').resize(SIZE,Image.Resampling.LANCZOS)
        # Reduce subpixel sensitivity to tessellation and AA. Treat both
        # frames the same way, without fitting gains or colour transforms.
        return np.asarray(rgb.filter(ImageFilter.GaussianBlur(SIGMA)),dtype='f')


def score(first,second,mask):
    a,b=first[mask],second[mask]
    return round(float(np.abs(a-b).mean()),3)


def anchor_check(folder,live):
    # Image-space QA of the two reference compositions. Sensor crop and
    # shift are fixed by optics.py. No feature matching or colour fitting.
    # The live frontal lens looks down by 0.00285 rad, the off-axis
    # difference from the studio lens is below 0.00001 rad.
    fx=(2.102/1.028)/(5.96/2.67)
    # The orthographic lens covers the same 2.37 m in both versions at 8:5.
    report=[]
    for view,ratio,dx,dy in [('front',fx,0.,.0095*fx),('cockpit',1.,0.,0.)]:
        source=folder/'Studio/Optics'/('W17-'+view+'.png')
        capture=live/('W17-reference-'+view+'.png')
        clipped,full=(capture,source) if view=='front' else (source,capture)
        with Image.open(clipped) as image:
            w,h=image.size
            assert w*5==h*8
            x,y=(.5+dx)*w,.5*h+dy*w
            rect=(x-ratio*w*.5,y-ratio*h*.5,x+ratio*w*.5,y+ratio*h*.5)
            result=image.convert('RGB').resize(SIZE,Image.Resampling.LANCZOS,box=rect)
            a=np.asarray(result.filter(ImageFilter.GaussianBlur(SIGMA)),dtype='f')
        b=pixels(full)
        traced,interactive=(b,a) if view=='front' else (a,b)
        region=np.s_[83:487,286:562] if view=='front' else np.s_[36:497,42:806]
        report.append(dict(view=view,source=sha256(source.read_bytes()).hexdigest(),crop=clipped.name,box=rect,
                           meanAbsoluteError=score(traced,interactive,np.s_[:]),
                           centreError=score(traced,interactive,region),
                           bias=round(float((interactive-traced).mean()),3)))
    return report


def dry_ground(index):
    """Intersect the actual paint camera with bare concrete in the car's shadow field."""
    from scipy.ndimage import binary_erosion
    from floor_light import assembly, ASSETS
    scene,mesh=assembly(index,(ASSETS/'Atelier.mesh').read_bytes())
    w,h=SIZE
    az,el=-.733,.318
    back=np.asarray([np.sin(az)*np.cos(el),np.sin(el),np.cos(az)*np.cos(el)],'f')
    eye=np.asarray([-.268,.408,0.],'f')+9.*back
    right=np.asarray([np.cos(az),0.,-np.sin(az)],'f')
    up=np.cross(back,right)
    y,x=np.indices((h,w),dtype='f')
    scale=5.96/(1.015*w)
    rays=-9.*back+(x.ravel()[:,None]+.5-.5*w)*scale*right+(.5*h-y.ravel()[:,None]-.5)*scale*up
    ground=(eye[1]-.0025)/-rays[:,1]
    hit=eye+ground[:,None]*rays
    distance=scene.run(np.broadcast_to(eye,rays.shape).copy(),rays,query='DISTANCE')
    assert mesh is not None
    open_floor=binary_erosion((distance>=ground).reshape(h,w),iterations=3)
    local=(np.abs(hit[:,0])<3.27)&(np.abs(hit[:,2])<1.59)
    mask=open_floor&local.reshape(h,w)
    assert 45000<mask.sum()<115000
    return mask


def floor_check(folder,live):
    # This example was photographed through the real desktop camera.
    # Match the whole projection and paint before scoring its ground strip.
    report=folder/'Checks/Cameras.json'
    if not report.is_file() or not (live/'W17-wet.png').exists():
        return
    for capture in json.loads(report.read_text(encoding='utf-8'))['captures']:
        if capture['stem']!='W17':
            continue
        location=folder/'Renders'/capture['folder']
        shot=json.loads((location/'camera.json').read_text(encoding='utf-8'))
        expected=dict(team='mercedes',view=5,mode=1,recipe=2,gloss=83,colour='c4cbd0',
                      centre=[-1.62,.468,0],aspect=1.6,yaw=-np.pi/2,pitch=-.00285,span=5.96/2.67)
        if any(shot.get(k)!=v for k,v in expected.items()):
            continue
        image=location/'W17-custom.png'
        a,b=pixels(live/'W17-wet.png',True),pixels(image)
        first=round(SIZE[1]*.836)
        return dict(camera=location.name,reference=sha256(image.read_bytes()).hexdigest(),
                    firstRow=first,pixels=SIZE[0]*(SIZE[1]-first),
                    meanAbsoluteError=score(a,b,np.s_[first:]),
                    meanDifference=round(float((a[first:]-b[first:]).mean()),3),
                    fullFrameError=score(a,b,np.s_[:]))


def finishes(folder,live):
    # Only compare pixels where the coating has a measurable effect.
    roots=[folder/'Finishes'/(key+'.png') for key in KEYS]
    reference=np.stack([pixels(name) for name in roots])
    test=np.stack([pixels(live/name.name,True) for name in roots])
    varied=np.ptp(reference,axis=0).max(axis=-1)>16
    assert varied.sum()>1200
    frames=[]
    for name,image,truth in zip(roots,test,reference,strict=True):
        errors=[score(image,other,varied) for other in reference]
        frames.append(dict(name=name.stem,source=sha256(name.read_bytes()).hexdigest(),
                         closestReference=KEYS[int(np.argmin(errors))],differences=errors,
                         meanAbsoluteError=score(image,truth,np.s_[:]),paintError=score(image,truth,varied)))
    matches=sum(1 for row in frames if row['name']==row['closestReference'])
    return dict(frames=frames,correctClosestMatch=matches,pixels=int(varied.sum()),
                meanAbsoluteError=score(test,reference,np.s_[:]),
                paintError=score(test,reference,np.s_[:,varied]))


def inspect_sweep(folder,live,stem,scan):
    # Compare the *change* in radiance as the light travels. Subtracting
    # the temporal mean per pixel prevents the static livery or background
    # from earning a high correlation for a stationary reflection.
    stations=[-200,-100,0,100,200]
    indices=[round((s*.01-scan['startMetres'])/scan['stepMetres']) for s in stations]
    motion=next(row for row in scan['movies'] if row['name']==stem)
    film=folder/'Sweeps'/(stem+'.mp4')
    assert sha256(film.read_bytes()).hexdigest()==motion['video']
    expression='+'.join(f'eq(n,{i})' for i in indices)
    raw=subprocess.check_output(['ffmpeg','-nostdin','-xerror','-v','error','-threads','3','-i',str(film),
        '-an','-vf',"select='"+expression+"'",'-fps_mode','passthrough','-threads','2',
        '-pix_fmt','rgb24','-f','rawvideo','-'])
    w,h=motion['size']
    frames=np.frombuffer(raw,dtype='u1').reshape(len(indices),h,w,3)
    traced=np.array([np.asarray(Image.fromarray(f).resize(SIZE,Image.Resampling.LANCZOS)
                         .filter(ImageFilter.GaussianBlur(SIGMA)),dtype='f') for f in frames])
    realtime=np.stack([pixels(live/f'{stem}-light-{s}.png',True) for s in stations])
    a=traced-traced.mean(axis=0)
    b=realtime-realtime.mean(axis=0)
    signal=float(np.sum(a*b)/(np.linalg.norm(a)*np.linalg.norm(b)))
    peak=np.max(np.ptp(traced,axis=0),axis=-1)>24
    if not np.isfinite(signal) or not peak.any():
        raise ValueError(f'Missing light response: {stem}')
    return dict(model=stem,source=motion['video'],stationsCentimetres=stations,frameNumbers=indices,
                meanAbsoluteError=score(traced,realtime,np.s_[:]),responseCosine=round(signal,5),
                highlightPixels=int(peak.sum()),errorOnHighlights=score(traced,realtime,np.s_[:,peak]),
                meanResponseError=score(a,b,np.s_[:]))


def compare(folder,live,partial=False):
    cars=json.loads((HERE.parents[1]/'Paddock/Resources/Atelier.json').read_text(encoding='utf-8'))
    report=dict(width=SIZE[0],height=SIZE[1],gaussianSigma=SIGMA,units='display RGB 0-255',
                device=json.loads((live/'Device.json').read_text(encoding='utf-8')))
    rows=[]
    for index,car in enumerate(cars):
        stem=car['code'].replace(' ','-')
        for views in (['feature'],['mix1','mix2','mix3']):
            frames=[stem+'-'+v+'.png' for v in views]
            feature=views[0]=='feature'
            sources=[folder/('Studio' if feature else 'Paints')/name for name in frames]
            if partial and not all(p.exists() for p in sources):
                continue
            reference=[pixels(p) for p in sources]
            preview=[pixels(live/name,True) for name in frames]
            full=np.ones((SIZE[1],SIZE[0]),bool)
            if not feature:
                # Same lens and lamp positions, different materials. Use
                # only the three physically rendered images to find pixels
                # affected by changing finishes, including colour bleeding.
                paint=np.max(np.ptp(reference,axis=0),axis=-1)>16
                assert paint.sum()>1200,stem
                if not partial:
                    concrete=dry_ground(index)
            for i,name in enumerate(frames):
                a,b=preview[i],reference[i]
                assert min(np.std(a),np.std(b))>14,name
                row=dict(frame=name,kind='feature' if feature else 'paint',
                         meanAbsoluteError=score(a,b,full),meanDifference=round(float((a-b).mean()),3))
                if not feature:
                    if not partial:
                        row.update(dryGroundPixels=int(concrete.sum()),dryGroundError=score(a,b,concrete))
                    row.update(pixels=int(paint.sum()),paintError=score(a,b,paint),
                               closestReference=frames[min(range(3),key=lambda j:score(a,reference[j],paint))])
                rows.append(row)
    report.update(frames=rows)
    for kind in ('feature','paint'):
        group=[row for row in rows if row['kind']==kind]
        if not group:
            continue
        summary={'count':len(group),'meanAbsoluteError':round(sum(row['meanAbsoluteError'] for row in group)/len(group),3)}
        if kind=='paint':
            if not partial:
                summary['meanErrorOnDryGround']=round(float(np.mean([s['dryGroundError'] for s in group])),3)
            summary['meanErrorOnPaint']=round(sum(row['paintError'] for row in group)/len(group),3)
            summary['correctClosestMatch']=sum(row['frame']==row['closestReference'] for row in group)
        print(kind,summary)
        report[kind]=summary
    if not partial or all((live/(key+'.png')).is_file() for key in KEYS):
        common=finishes(folder,live)
        report['finishes']=common
        print('common colour',common['meanAbsoluteError'],common['paintError'],common['correctClosestMatch'])
    scans=folder/'Checks/Sweeps.json'
    if scans.exists() and not partial:
        records=json.loads(scans.read_text(encoding='utf-8'))
        models=[c['code'].replace(' ','-') for c in cars]+list(KEYS)
        lamps=[inspect_sweep(folder,live,model,records) for model in models]
        summary=dict(count=sum(len(s['frameNumbers']) for s in lamps),models=lamps,
                     meanAbsoluteError=round(float(np.mean([s['meanAbsoluteError'] for s in lamps])),3),
                     meanResponseCosine=round(float(np.mean([s['responseCosine'] for s in lamps])),5))
        report['inspection']=summary
        print('moving inspection',summary['count'],summary['meanAbsoluteError'],summary['meanResponseCosine'])
    if not partial or (live/'W17-reference-front.png').is_file():
        report['optics']=anchor_check(folder,live)
        for item in report['optics']:
            print(item['view'],item['meanAbsoluteError'],item['centreError'],item['bias'])
    wet=floor_check(folder,live)
    if wet:
        print('wet floor',wet)
        report['wetFloor']=wet
    if not partial:
        assert len(rows)==4*len(cars)
        report['viewer']=sha256((folder/'Paddock-Atelier.html').read_bytes()).hexdigest()
        (folder/'Checks').mkdir(exist_ok=True)
        (folder/'Checks/Appearance.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return report


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    args=parser.parse_args()
    folder=args.root.resolve()
    with tempfile.TemporaryDirectory() as target:
        subprocess.run(['node',str(HERE/'capture-look.cjs'),str(folder),target],check=True)
        compare(folder,Path(target))
