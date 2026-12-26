"""Longitudinal X-Z and inclined pylon sections of the 2026 nose assemblies.

Current parts are re-imported from the delivered AP214 assemblies. Recreate
the retained design from its signed parametric nets in memory. These are
exterior solids with overlapping registration surfaces, not wall gauges.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
import os
from pathlib import Path

os.environ['ATELIER_SERIES']='track'
from track_cuts import boundary,stitch,bounds,digest,SectionError
import numpy as np
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.gp import gp_Trsf
from OCP.TopAbs import TopAbs_SOLID
from assembly import specific,GROUPS
from grid import GRID
from step import shapes,build,check
from verify import open_assembly
from track_nose_check import prior_keel,sequence,BEFORE_KEEL
from track_bridge_check import NOSE,LEG,SHOE,FOIL

NAMES=(NOSE,LEG,SHOE,FOIL,'First flap','Trim flap','Central flap housing',
       'Central actuator spine','Flap actuator','Active wing fairing')
PASSES=('axis','pylon','foil')
CHORD=.018


def components(pieces):
    counts=Counter()
    for p in pieces:
        counts[p.name]+=1
        if p.group in (0,1) and p.name in NAMES:
            yield p,f'{p.name} {counts[p.name]:02d}'


def axes(pieces):
    # Use the two seat centres themselves. The strut bows away from a
    # straight chord and can leave the section in the middle.
    post,=[p for p in pieces if p.name==LEG and p.data[0][:,:,2].mean()<0.]
    head,shoe=post.data[0][-1].mean(axis=0),post.data[0][0].mean(axis=0)
    y0,z0,y1,z1=-shoe[2],shoe[1],-head[2],head[1]
    assert y0>0. and y1>0. and z1>z0
    tilt=math.atan2(y1-y0,z1-z0)
    return [(0.,0.),(y0*math.cos(tilt)-z0*math.sin(tilt),tilt),(379.,0.)]


def section(body,datum,alpha,chord=CHORD):
    # Rotate into the transverse cutter's orthonormal frame. Inverse
    # mapping onto the side elevation retains true X and Z coordinates.
    c,s=math.cos(alpha),math.sin(alpha)
    mat=gp_Trsf()
    mat.SetValues(0,c,-s,0,-1,0,0,0,0,s,c,0)
    rot=BRepBuilderAPI_Transform(body,mat,True).Shape()
    lo,hi=bounds(rot)
    if datum<=lo+.0001 or datum>=hi-.0001:return [],0.,0.,0.
    for approximate in (True,False):
        try:
            paths,mode,err,off=boundary(rot,None,datum,chord,approximate)
            loops,join=stitch(paths)
            break
        except SectionError:
            if not approximate:raise
    xyz=[]
    for loop in loops:
        coords=[[-v,round(c*datum+s*u,4),round(c*u-s*datum,4)]for v,u in loop]
        xyz.append(coords)
    return xyz,err,off,join


def planes(parts):
    # Keep the exact pose until after intersection. Even rounding tilt to
    # ten decimals can separate a tangent pair at the MCL40 shoulder.
    return [dict(label=name,offset=float(off),tilt=float(tilt),loops=[])
            for name,(off,tilt) in zip(PASSES,axes(parts),strict=True)]


def spans(rows,x):
    h=[]
    for line in rows:
        for (a,_,u),(b,_,v) in zip(line,line[1:]+line[:1]):
            if min(a,b)<=x<max(a,b):
                h.append(u+(v-u)*(x-a)/(b-a))
    if len(h)<2 or len(h)%2:raise ValueError((x,h))
    return min(h),max(h)


def solid_sections(parts,model,fetch):
    planeset=planes(parts)
    ns=0
    errors=np.zeros(3)
    for p,name in components(parts):
        if p.name in (LEG,SHOE) and p.data[0][:,:,2].mean()>0:continue
        shape=fetch(p,name)
        ns+=1
        for station in planeset:
            if p.name==NOSE and station['label']=='foil':continue
            if p.name in (LEG,SHOE) and station['label']!='pylon':continue
            if p.name not in (NOSE,LEG,SHOE,FOIL,'First flap','Trim flap') and station['label']!='axis':continue
            curves,*checks=section(shape,station['offset'],station['tilt'])
            errors=np.maximum(errors,checks)
            for line in curves:
                station['loops'].append(dict(component=p.name,name=name,xyz=line))
    for st in planeset:
        labels={r['component']for r in st['loops']}
        assert FOIL in labels and 'First flap' in labels and 'Trim flap' in labels,(model,st['label'],labels)
        assert st['label']=='foil' or NOSE in labels,(model,st['label'],labels)
        if st['label']=='pylon':assert LEG in labels,(model,labels)
    return dict(planes=planeset,checked=ns,limits=np.round(errors,7).tolist())


def measure(track,c):
    code=c.code.replace(' ','-')
    path=track/'STEP'/(code+'.step')
    doc,tree,_,groups,children=open_assembly(path,c)
    sets=[children(groups[key])for key in GROUPS[:2]]
    p0=prior_keel(c)
    p1=specific(c)
    uid=sequence(p0)[1].hexdigest()
    assert uid==BEFORE_KEEL[code]
    physical={}
    def current(p,name):
        body,=shapes(tree.GetShape_s(sets[p.group][name]),TopAbs_SOLID)
        physical[name]=(sequence([p])[1].hexdigest(),body)
        return body
    def baseline(p,name):
        old=sequence([p])[1].hexdigest()
        if name in physical and physical[name][0]==old:
            return physical[name][1]
        body=build(p,0)
        check(body)
        return body
    today=solid_sections(p1,code,current)
    prior=solid_sections(p0,code,baseline)
    r=json.loads((track/'Checks/NoseVolume.json').read_bytes())['cars'][code]['underside']
    for key,data in (('before',prior),('after',today)):
        body=[q['xyz']for q in data['planes'][0]['loops']if q['component']==NOSE]
        origin=min(min(p[0]for p in q)for q in body)
        data['tip']=origin
        tests=[]
        for d,group in zip(r['stationsMM'],r[key+'MM'],strict=True):
            bottom,top=spans(body,origin+d)
            tests.append([d,round(bottom,4),round(top,4),round(top-bottom-group[0],4)])
        data['readings']=tests
    record=dict(code=code,team=c.id,step=digest(path),prior=uid,before=prior,after=today)
    return record


def overview(r):
    for k in ('before','after'):
        a=r[k]
        print(r['code'],k,a['tip'],[len(s['loops'])for s in a['planes']],a['limits'],
              'diff',[p[-1]for p in a['readings']],flush=True)


def groups(record):
    for phase,token in [('after','CURRENT'),('before','BASE')]:
        for sec in record[phase]['planes']:
            alpha=sec['tilt']
            c,s=math.cos(alpha),math.sin(alpha)
            for loop in sec['loops']:
                i=NAMES.index(loop['component'])
                part=('NOSE','STRUT','FOOT','MAIN','MIDDLE','UPPER','CASE','SPINE','PUSH','COWL')[i]
                label='-'.join((token,sec['label'].upper(),part))
                col=(7,30,43,152,154,156,70,70,32,71)[i]
                yield label,(col if phase=='after' else 8),sec,loop,c,s


def validate_dxf(record,path):
    import ezdxf
    drawing=ezdxf.readfile(path)
    assert drawing.units==4 and not drawing.audit().has_errors
    n=0
    for ent,(label,col,sec,loop,c,s) in zip(drawing.modelspace(),groups(record),strict=True):
        assert ent.dxftype()=='LWPOLYLINE' and ent.closed and ent.dxf.layer==label
        assert drawing.layers.get(label).is_on()==label.startswith('CURRENT')
        assert ent.dxf.extrusion.y<0.
        for a,b in zip(ent.vertices_in_wcs(),loop['xyz'],strict=True):
            assert math.dist(a,b)<.00016,(a,b)
            n+=1
    return n


def drawing(root,record):
    # The horizontal drawing axis is world X. Local Y follows the inclined
    # cutting plane. WCS vertices remain on the source car, in millimetres.
    import ezdxf
    path=root/'DXF'/(record['code']+'-nose.dxf')
    doc=ezdxf.new('R2010',units=4)
    for label,col,sec,loop,c,s in groups(record):
        if label not in doc.layers:
            layer=doc.layers.add(label,color=col)
            if label.startswith('BASE'):layer.off()
        local=[(x,s*y+c*z)for x,y,z in loop['xyz']]
        entity=doc.modelspace().add_lwpolyline(local,close=True,dxfattribs={
            'layer':label,'extrusion':(0.,-c,s),'elevation':-sec['offset']})
        assert len(entity)>=3
    doc.set_modelspace_vport(height=631.,center=(0,0))
    view=doc.viewports.get('*Active')[0]
    view.dxf.target=(record['after']['tip']+325.,0.,276.)
    view.dxf.direction=(0.,-1.,0.)
    tmp=path.with_suffix('.pending.dxf')
    doc.saveas(tmp)
    record['vertices']=validate_dxf(record,tmp)
    record['dxf']=digest(tmp)
    os.replace(tmp,path)


def source_signature():
    library=Path(__file__).parent
    names=[Path(__file__).name,'track_cuts.py','step.py','track_foreplane.py',
           'track_nose_check.py','track_body.py','track_root.py']
    return {name:digest(library/name)for name in names}


def make(track,book):
    # Hold only a compact progress record. Do not copy assemblies or images.
    import ezdxf  # Fail before any STEP work if the drawing library is missing.
    out=dict(schema=1,chord=CHORD,source=source_signature(),
             volume=digest(track/'Checks/NoseVolume.json'),cars={})
    if book.is_file():
        existing=json.loads(book.read_bytes())
        if all(existing[k]==out[k] for k in out if k!='cars'):out=existing
    failures=[]
    for c in sorted(GRID,key=lambda t:t.id!='mclaren'):
        code=c.code.replace(' ','-')
        current=out['cars'].get(code)
        if current and current['step']==digest(track/'STEP'/(code+'.step')):
            file=track/'DXF'/(code+'-nose.dxf')
            if file.exists() and digest(file)==current['dxf']:
                assert current['vertices']==validate_dxf(current,file)
                print('Current',code,flush=True)
                continue
        try:
            print('Cutting',code,flush=True)
            result=measure(track,c)
            overview(result)
            drawing(track,result)
            out['cars'][code]=result
            temp=book.with_suffix('.pending')
            temp.write_text(json.dumps(out,allow_nan=False,separators=(',',':'))+'\n',encoding='utf8')
            os.replace(temp,book)
            print('Accepted',code,result['vertices'],flush=True)
        except Exception:
            import traceback
            traceback.print_exc()
            failures.append(code)
    if failures:raise RuntimeError(failures)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('track',type=Path)
    parser.add_argument('record',type=Path)
    args=parser.parse_args()
    make(args.track,args.record)
