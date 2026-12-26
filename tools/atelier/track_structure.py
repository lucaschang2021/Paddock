"""Assemble the offline structural inspector without copying the models.

Run after track_cuts.py --browser, track_clay.py and the Track studio.
The external station tables can be opened locally, one table per car.
"""
from argparse import ArgumentParser
from collections import Counter
import json
import math
import os
from pathlib import Path
import re

os.environ['ATELIER_SERIES']='track'
from PIL import Image
from assembly import GROUPS
from grid import GRID
from track_clay import SIDE,PLATES
from track_projection import side_lens
from track_cuts import read_file, digest, FORMAT

HERE=Path(__file__).resolve().parent
VIEWS={
    'side':'正侧面','angle':'前侧视角','survey':'辅助视角','plan':'俯视',
    'front':'正前方','rear':'正后方','under':'仰视','frame':'移除车轮',
    'intake':'进气口','suspension':'悬架','deck':'座舱与侧箱','cowling':'发动机罩',
    'outlet':'散热出口','diffuser':'扩散器','floor':'底板组件',
    'sole':'底板下表面','plank':'防磨板','heel':'后部底板'
}
GROUP_NAMES=['单体壳','前翼','尾翼','左侧箱','右侧箱','发动机罩','座舱保护架','底板',
             '左前轮','右前轮','左后轮','右后轮']


def check(condition,where):
    if not condition:
        raise ValueError(str(where))


def validate(car,path,table):
    key=car.code
    raw=read_file(table)
    stats=raw['stats']
    check(raw['id']==car.id and raw['code']==key and raw['version']==FORMAT and
          raw['axis']=='X' and raw['unit']=='mm' and not raw['selected'],key)
    check(raw['stepSHA256']==digest(path) and raw['toolSHA256']==digest(HERE/'track_cuts.py'),
          (key,'stale sections'))
    check(raw['groups']==list(GROUPS) and len(GROUPS)==len(GROUP_NAMES),key)
    parts=raw['parts']
    check(stats['parts']==len(parts) and len(parts)>900 and not stats['unresolved'],key)
    check(set(p['group'] for p in parts)==set(range(len(GROUPS))),key)
    for p in parts:
        check(p['name'] and re.fullmatch(r'#[0-9a-fA-F]{6}',p['rgb']),p)
    a,b=raw['xRange']
    pitch=raw['pitch']
    check(pitch==50 and 0<raw['deflectionMm']<=.1 and raw['joinToleranceMm']<=.002,(key,pitch))
    sequence=list(range(math.ceil((a-1e-4)/pitch)*pitch,math.floor((b+1e-4)/pitch)*pitch+1,pitch))
    check([s['x'] for s in raw['sections']]==sequence and len(sequence)==stats['stations'],(key,'stations'))
    total=Counter()
    points=0
    flags=Counter()
    for station in raw['sections']:
        for event in station['issues']:
            check(event['kind'] in ('tangent','fallback') and 0<=event['part']<len(parts),event)
            flags[event['kind']]+=1
        for loop in station['loops']:
            check(loop['closed'] and 0<=loop['part']<len(parts) and loop['method'] in ('brep','mesh'),key)
            total[loop['method']]+=1
            poly=loop['points']
            check(len(poly)>=3 and all(abs(y)<1450 and -350<z<1700 for y,z in poly),(key,station['x']))
            area=sum(y*z1-y1*z for (y,z),(y1,z1) in zip(poly,poly[1:]+poly[:1]))
            check(math.isfinite(area) and area>0,(key,'winding',station['x']))
            points+=len(poly)
    check(total['brep']==stats['methods']['brep'] and total['mesh']==stats['methods']['mesh']
          and sum(total.values())==stats['loops'] and points==stats['points']
          and flags['fallback']==stats['fallbacks'] and flags['tangent']==stats['tangencies'],key)
    return raw


def asset(path):
    with Image.open(path) as im:
        w,h=im.size
        check(w>=1200 and h>180 and im.format=='PNG',path)
        im.verify()
    return dict(size=[w,h],sha256=digest(path))


def build(root,*,geometry_only=False):
    root=Path(root)
    folder=root/'Structure'
    check(set(VIEWS)==set(PLATES)|{'side','angle','survey'},'Views')
    cars=[]
    rows={}
    plates=json.loads((root/'Checks/Clay.json').read_bytes())
    renderer=digest(HERE/'track_clay.py')
    lens=digest(HERE/'track_projection.py')
    for c in GRID:
        stem=c.code.replace(' ','-')
        step=root/'STEP'/(stem+'.step')
        table=folder/(stem+'.js')
        row=validate(c,step,table)
        assets={key:asset(folder/(stem+'-'+key+'.png')) for key in VIEWS}
        for k,info in assets.items():
            r=plates[stem+'-'+k+'.png']
            token=r['source']
            check(token['code']==c.code and token['step']==row['stepSHA256'] and
                  token['renderer']==renderer and token['projection']==lens and token['view']==k and
                  r['image']==info['sha256'] and info['size']==r['size'],(stem,k,'stale grey model'))
        for view,target in [] if geometry_only else [('side','Profiles/'+stem+'.png'),('angle','Studio/'+stem+'-angle.png'),
                            ('survey','Studio/'+stem+'-survey.png')]:
            assets['paint-'+view]=asset(root/target)
            w,h=assets[view]['size']
            a,b=assets['paint-'+view]['size']
            check(abs(h*a/w-b)<3,(stem,view,'paired aspect'))
        # Project the vehicle centre plane at mid height onto the exact
        # side lens used by both the clay and the paint rendering.
        matrix,offset,_,_=side_lens(c,SIDE[c.id])
        scale=matrix[0,0]/1200
        origin=(offset[0]+matrix[0,1]*425)/1200
        stats=row['stats']
        cars.append(dict(id=c.id,stem=stem,team=c.team,front=c.front,code=c.code,slope=scale,origin=origin,
                         step=row['stepSHA256'],parts=stats['parts'],pitch=row['pitch'],
                         stations=stats['stations'],mesh=stats['methods']['mesh']))
        rows[stem]=dict(step=row['stepSHA256'],table=digest(table),stats=stats,images=assets)
    manifest=dict(cars=cars,views=VIEWS,groups=GROUP_NAMES,painted=not geometry_only)
    template=(HERE/'track_structure.html').read_text(encoding='utf8')
    check(template.count('__INSPECTOR__')==1,'HTML data binding')
    page=template.replace('__INSPECTOR__',json.dumps(manifest,ensure_ascii=False,allow_nan=False,
                                                     separators=(',',':')).replace('<','\\u003c'))
    if geometry_only:
        page=page.replace('href="Track.html"','href="../Index.html"').replace('返回赛道图鉴','查看创意版')
    target=root/'Structure.html'
    target.write_text(page,encoding='utf8',newline='\n')
    audit=dict(version=1,painted=not geometry_only,axis='X',unit='mm',pitch=50,cars=rows,viewer=digest(target))
    (root/'Checks').mkdir(exist_ok=True)
    (root/'Checks/Structure.json').write_text(json.dumps(audit,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print(target,len(rows),'cars,',sum(c['stations'] for c in cars),'transverse stations,',
          len(rows)*len(VIEWS),'unpainted views')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--geometry-only',action='store_true',help='Inspect a completed set of CAD sections before painting')
    opts=parser.parse_args()
    build(opts.directory,geometry_only=opts.geometry_only)
