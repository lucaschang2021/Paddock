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


def compare(folder,live,partial=False):
    cars=json.loads((HERE.parents[1]/'Paddock/Resources/Atelier.json').read_text(encoding='utf-8'))
    report=dict(width=SIZE[0],height=SIZE[1],gaussianSigma=SIGMA,units='display RGB 0-255',
                device=json.loads((live/'Device.json').read_text(encoding='utf-8')))
    rows=[]
    for car in cars:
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
            for i,name in enumerate(frames):
                a,b=preview[i],reference[i]
                assert min(np.std(a),np.std(b))>14,name
                row=dict(frame=name,kind='feature' if feature else 'paint',
                         meanAbsoluteError=score(a,b,full),meanDifference=round(float((a-b).mean()),3))
                if not feature:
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
            summary['meanErrorOnPaint']=round(sum(row['paintError'] for row in group)/len(group),3)
            summary['correctClosestMatch']=sum(row['frame']==row['closestReference'] for row in group)
        print(kind,summary)
        report[kind]=summary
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
