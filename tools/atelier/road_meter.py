"""Compare unretouched track renders with the 11 survey photographs.

These are descriptive, display-referred readings from small corresponding
areas. They mix the effects of pose, occlusion, exposed material, illumination,
film curve, weather, wheel compound, race specification and image resampling.
The field set and markings are reconstructions, not direct measurements.
No image is distributed by this script.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from grid import GRID
from photometry import readings

# Manually traced rectangles, at 364 x 204.75. Two independent tread
# samples keep either tyre from being dominated by the background.
BANDS=('tyres','nose','wing','asphalt','behind')
BOXES={
    'mercedes':(((91,71,114,115),(270,43,291,71)),
                ((196,68,207,85),(203,86,214,97)),((140,108,194,119),(226,98,262,107)),
                ((25,146,152,161),),((17,10,104,25),)),
    'ferrari':(((93,110,106,144),(218,115,233,146)),
               ((159,114,172,128),(144,136,151,152)),((96,154,128,165),(151,160,184,172)),
               ((260,136,343,193),),((28,13,116,48),)),
    'mclaren':(((108,100,122,112),(191,115,204,139)),
               ((146,107,165,116),(107,122,135,130)),((99,162,137,172),(145,153,161,168)),
               ((276,141,352,190),),((67,5,173,27),)),
    'redbull':(((43,97,64,136),(241,92,264,130)),
               ((137,119,154,141),(150,94,164,110)),((91,143,124,158),(170,142,209,155)),
               ((250,179,350,197),),((61,24,131,58),)),
    'aston_martin':(((55,107,81,144),(266,99,287,139)),
                    ((160,112,181,134),(154,136,168,151)),((107,157,148,171),(195,155,238,165)),
                    ((238,186,349,200),),((41,19,127,67),)),
    'alpine':(((47,58,70,88),(296,105,318,140)),
              ((167,91,183,108),(147,116,161,129)),((90,130,124,145),(181,153,242,163)),
              ((8,176,149,197),),((8,7,52,31),)),
    'williams':(((92,94,108,129),(267,124,283,153)),
                ((179,100,197,125),(185,135,198,161)),((131,159,169,173),(209,171,241,182)),
                ((7,132,48,175),),((242,10,331,51),)),
    'rb':(((16,125,36,154),(196,124,214,158)),
          ((103,140,119,153),(110,119,122,130)),((61,162,93,174),(135,161,165,175)),
          ((69,194,173,201),),((250,51,328,107),)),
    'haas':(((112,118,134,147),(282,128,303,154)),
            ((210,137,222,152),(201,119,211,133)),((154,158,195,171),(237,166,265,175)),
            ((15,180,126,200),),((11,6,136,62),)),
    'audi':(((135,88,149,119),(304,66,322,88)),
            ((218,82,233,91),(241,105,254,114)),((180,118,226,130),(279,113,303,123)),
            ((237,146,338,158),),((284,7,349,42),)),
    'cadillac':(((120,97,136,135),(298,111,316,143)),
                ((212,115,227,131),(228,140,239,155)),((160,155,200,169),(251,158,280,167)),
                ((26,165,88,188),),((247,33,347,67),))
}


# The reference boxes were traced at 16:9. The studio meter defaults to
# 16:10, so uniform scaling would sample 10 percent too high on both views.
FRAME=(364.,204.75)


def observe(path,areas):
    s=readings(path,areas,frame=FRAME)
    return dict(hash=sha256(path.read_bytes()).hexdigest(),data=s)


def measure(photos,folders):
    reference=json.loads(Path(__file__).with_name('oblique.json').read_text(encoding='utf8'))
    results=[]
    for car,name,item in zip(GRID,photos,reference,strict=True):
        assert item['id']==car.id
        areas=dict(zip(BANDS,BOXES[car.id],strict=True))
        truth=observe(name,areas)
        row=dict(id=car.id,source=item['url'],reference=truth,
                 regions=BOXES[car.id],renders={})
        for path in folders:
            p=path/(car.code.replace(' ','-')+'-angle.png')
            if not p.is_file():continue
            trial=observe(p,areas)
            def delta(k,mode):
                return np.subtract(trial['data'][k][mode],truth['data'][k][mode])
            trial['levelsMAE']=[round(float(np.mean(np.abs(delta(k,'levels')))),2) for k in BANDS]
            trial['rgbMAE']=[round(float(np.mean(np.abs(delta(k,'avg')))),2) for k in BANDS]
            trial['carMAE']=round(float(np.mean(trial['levelsMAE'][:3])),2)
            row['renders'][path.name]=trial
        if not row['renders']:continue
        values={name:img['carMAE'] for name,img in row['renders'].items()}
        results.append(row)
        print(car.id,values)
    totals={folder.name:round(float(np.mean([r['renders'][folder.name]['carMAE'] for r in results])),3)
            for folder in folders if results and all(folder.name in row['renders'] for row in results)}
    print('All vehicle patches',totals)
    return dict(scale=list(FRAME),regions=BANDS,results=results,totals=totals,
                metric='Absolute difference in luma percentiles 10, 50, 90 and 98, encoded RGB. '
                       'Car summary uses the first three categories. Independent road and backdrop samples.')


if __name__=='__main__':
    cli=ArgumentParser()
    cli.add_argument('views',nargs='+',type=Path)
    cli.add_argument('--photos',nargs=11,type=Path,required=True,help='Local originals, in grid order')
    cli.add_argument('--out',type=Path)
    args=cli.parse_args()
    data=measure(args.photos,args.views)
    if args.out:
        args.out.write_text(json.dumps(data,indent=2)+'\n',encoding='utf8',newline='\n')
