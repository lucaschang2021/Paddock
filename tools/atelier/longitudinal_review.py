"""Build the offline STEP section viewer. Validation is standard-library only."""
from argparse import ArgumentParser
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path

HERE=Path(__file__).resolve().parent
NOSE='Survival cell and nose'
LABELS=['axis','pylon','foil']
WING={'Main plane','First flap','Trim flap'}
MOUNTS={'Nose pylon','Pylon shoe return'}
STATIONS=[5.,15.,35.,70.,100.,160.,235.,300.]


def expect(value,detail):
    if not value:
        raise ValueError('Longitudinal section: '+str(detail))


def verify_rows(item,volume,codes):
    """Check the transmitted world curves, not just the displayed table."""
    expect(item['schema']==1 and item['chord']==.018,'schema')
    expect(set(item['cars'])==set(volume['cars'])==set(codes),'teams')
    totals=Counter()
    for code,r in item['cars'].items():
        expect(code==r['code'] and code in item['index'],code)
        expect(r['team']==item['index'][code]['id'],code)
        expect(len(r['prior'])==64 and len(r['step'])==64 and len(r['dxf'])==64,code)
        truth=volume['cars'][code]['underside']
        expect(truth['stationsMM']==STATIONS,code)
        n=0
        for phase in ('before','after'):
            panels=r[phase]['planes']
            check=r[phase]['limits']
            expect(0<check[0]<=item['chord']+.0000001 and check[1]<=.002 and check[2]<=.002,code)
            expect([p['label'] for p in panels]==LABELS,code)
            for k,plane in enumerate(panels):
                tag=code+' '+phase+' '+plane['label']
                a,b=plane['tilt'],plane['offset']
                if k!=1:
                    expect((a,b)==(0.,379. if k==2 else 0.),tag)
                co,si=math.cos(a),math.sin(a)
                labels={g['component']for g in plane['loops']}
                expect(WING<=labels and ((NOSE in labels)==(k!=2)),tag)
                expect(('Nose pylon'in labels)==(k==1),tag)
                expect(k!=2 or labels==WING,tag)
                for ring in plane['loops']:
                    xyz=ring['xyz']
                    expect(len(xyz)>=3 and xyz[0]!=xyz[-1],tag)
                    expect(all(math.isfinite(x) and abs(co*y-si*z-b)<.000081 for x,y,z in xyz),tag)
                    n+=len(xyz)
                    totals['loops']+=1
                totals['planes']+=1
            hull=[g['xyz'] for g in panels[0]['loops'] if g['component']==NOSE]
            expect(min(x for ring in hull for x,_,_ in ring)==r[phase]['tip'],code)
            for d,reading,ref in zip(STATIONS,r[phase]['readings'],truth[phase+'MM'],strict=True):
                x=d+r[phase]['tip']
                hits=[]
                for ring in hull:
                    for (u,_,z),(v,_,w) in zip(ring,ring[1:]+ring[:1]):
                        if min(u,v)<=x<max(u,v):
                            hits.append(z+(w-z)*(x-u)/(v-u))
                expect(len(hits)>=2 and len(hits)%2==0,code)
                expected=[d,min(hits),max(hits),max(hits)-min(hits)-ref[0]]
                expect(len(reading)==4 and all(abs(e-v)<.000051 for e,v in zip(expected,reading)),code)
                expect(abs(expected[-1])<=.04,(code,d,expected[-1]))
                totals['crossings']+=1
        expect(r['vertices']==n,code)
        totals['vertices']+=n
    return dict(totals)


def build(track,book):
    from longitudinal import validate_dxf,digest,source_signature
    from track_nose_check import BEFORE_KEEL
    from grid import GRID
    item=json.loads(book.read_bytes())
    item['index']={c.code.replace(' ','-'):dict(id=c.id,label=c.team,axle=c.front)for c in GRID}
    vol=track/'Checks/NoseVolume.json'
    expect(item['volume']==digest(vol) and item['source']==source_signature(),'inputs changed')
    item['stats']=verify_rows(item,json.loads(vol.read_bytes()),item['index'])
    for code,r in item['cars'].items():
        path=track/'DXF'/(code+'-nose.dxf')
        expect(r['prior']==BEFORE_KEEL[code],code)
        expect(digest(track/'STEP'/(code+'.step'))==r['step'],code)
        expect(digest(path)==r['dxf'] and validate_dxf(r,path)==r['vertices'],code)
    data=json.dumps(item,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    page=(HERE/'longitudinal_review.html').read_text(encoding='utf-8')
    expect(page.count('@@DATA@@')==1,'template')
    dest=track/'Longitudinal.html'
    temp=dest.with_suffix('.pending')
    temp.write_text(page.replace('@@DATA@@',data),encoding='utf8',newline='\n')
    os.replace(temp,dest)
    print('Longitudinal',dest.stat().st_size,item['stats'])


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('track',type=Path)
    parser.add_argument('record',type=Path)
    args=parser.parse_args()
    build(args.track,args.record)
