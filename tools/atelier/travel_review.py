"""Portable readback of the active aero measurements, no Blender dependency."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import math
import os
from pathlib import Path

HERE=Path(__file__).resolve().parent
PAIRS=['f0-f1','f1-f2','shell-f0','shell-f1','shell-f2','stand-f2','r0-r1','r1-r2']
SECTIONS={'fore':379.,'aft':249.375,'nose':.125}


def require(ok,text):
    if not ok:raise ValueError('Exhibit clearance: '+str(text))


def validate(record,ledger):
    require(record['schema']==1 and record['frames']==25,'frames')
    n=record['frames']
    require({p['id']:p['y'] for p in record['sections']}==SECTIONS,'section positions')
    require(['-'.join(pair)for pair in record['pairs']]==PAIRS,'pairs')
    require(set(record['source'])=={'white_pose_check.py','white_travel.py','wing-distance.cjs'},'source')
    require(set(record['cars'])=={c['code'] for c in ledger['cars']} and len(record['cars'])==11,'roster')
    tests=0
    minimum=math.inf
    for car in ledger['cars']:
        key=car['code']
        item=record['cars'][key]
        require(item['code']==key and item['geometry']==car['whiteGeometry'],key)
        require(item['axle']==car['axleMM'] and 0<=item['fit']<.001,key)
        require(set(item['planes'])==set(SECTIONS) and set(item['gaps'])==set(PAIRS),key)
        evidence=item['witnesses']
        require(evidence['points']==2*len(PAIRS)*n and 0<=evidence['onSkin']<=.002 and
                0<=evidence['opposite']<=.002,(key,'witnesses'))
        for role in ['f0','f1','f2','r0','r1','r2','shell','stand']:
            require(item['triangles'][role]>0,key)
            angles=item['angle'][role]
            end=0.
            if role in ('f1','f2') and record['roles'][role] in car['travel']['frontPieces']:
                end=car['travel']['frontDegrees']
            elif role in ('r1','r2'):
                end=car['travel']['rearDegrees']
            require(len(angles)==n and angles[0]==0 and abs(angles[-1]-end)<.002,(key,role))
            require(all(0<=a<=b for a,b in zip(angles,angles[1:])),(key,role))
        for plane in record['sections']:
            group=item['planes'][plane['id']]
            for role in plane['roles']:
                traces=group[role]
                require(len(traces) in (1,n),key)
                for frame in traces:
                    if plane['id']!='nose' or role in ('shell','f0'):
                        require(frame,(key,plane['id'],role))
                    for line in frame:
                        require(len(line)>=3 and all(-2.e3<x<5.e3 and -2<z<1200 for x,z in line),key)
        for pair,measurements in item['gaps'].items():
            require(len(measurements)==n,key)
            for i,row in enumerate(measurements):
                d=row[0]
                require(len(row)==7 and 0<d<1000 and abs(math.dist(row[1:4],row[4:])-d)<.00003,
                        (key,pair,i+1,row))
                minimum=min(minimum,d)
                tests+=1
    return tests,minimum


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build(folder,path):
    ledger=folder/'Measurements.json'
    data=json.loads(path.read_bytes())
    require(digest(ledger)==data['measurements'],'assembly')
    book=json.loads(ledger.read_bytes())
    n,d=validate(data,book)
    data['cars']={row['code']:data['cars'][row['code']]for row in book['cars']}
    for name,sig in data['source'].items():require(digest(HERE/name)==sig,name)
    for code,car in data['cars'].items():
        require(digest(folder/(code+'.blend'))==car['blend'],code)
    source=(HERE/'white_travel.html').read_text(encoding='utf8')
    require(source.count('@@TRAVEL@@')==1,'template')
    content=json.dumps(data,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    dest=folder/'Travel.html'
    scratch=dest.with_suffix('.pending')
    scratch.write_text(source.replace('@@TRAVEL@@',content),encoding='utf8',newline='\n')
    os.replace(scratch,dest)
    print('Verified',n,'distances, minimum',d,'mm,',dest.stat().st_size,'bytes')


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('folder',type=Path)
    cli.add_argument('report',type=Path)
    args=cli.parse_args()
    build(args.folder,args.report)
