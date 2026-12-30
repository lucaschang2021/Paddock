"""Installed side outlines with occlusion at the original pick coordinates.

Use the released eight-ticks-per-mm draw, including common components.
Only the two wheel centres of the existing side camera set registration.
Classify each pick against the full car independently of the isolated
edge position. Do not infer dimensional accuracy from image distances.
"""
import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from forebody_bridge_sight import orthographic, cameras, rays
from grid import GRID
from registration import parts


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def contour(triangles, lo, hi, probes):
    """Exact intersections, every half pixel plus every non-grid pick."""
    assert np.isfinite(triangles).all()
    grid = .5 * np.arange(2*lo, 2*hi+1, dtype=float)
    query = np.unique(np.r_[grid, probes])
    edges = np.stack((triangles, np.roll(triangles, 1, axis=1)), axis=2).reshape(-1, 2, 2)
    a, b = np.moveaxis(edges, 1, 0)
    keep = (a[:,0] != b[:,0])
    a, b = a[keep], b[keep]
    left, right = np.sort(np.searchsorted(query, np.column_stack((a[:,0], b[:,0]))), axis=1).T
    spans = right - left
    index = np.repeat(np.arange(len(a)), spans)
    col = np.arange(len(index)) + (left - (spans.cumsum()-spans))[index]
    p = a[index]
    d = b[index]-p
    yh = p[:,1] + d[:,1]*(query[col]-p[:,0])/d[:,0]
    top = np.full(len(query), np.inf)
    base = np.full(len(query), -np.inf)
    np.minimum.at(top,col,yh)
    np.maximum.at(base,col,yh)
    samples = np.column_stack((query, top, base))
    line = samples[np.searchsorted(query, grid)]
    line = line[np.isfinite(line).all(axis=1)]
    assert len(line)>100 and np.all(np.diff(line[:,0])==.5)
    assert np.all(line[:,2]>=line[:,1])
    # Test the vectorised path against direct triangle edge crossings.
    for x, y, z in line[::max(1,len(line)//9)]:
        cut = (a[:,0]>x)!=(b[:,0]>x)
        origin = a[cut]
        delta = b[cut]-origin
        v = origin[:,1]+(x-origin[:,0])*delta[:,1]/delta[:,0]
        assert max(abs(y-v.min()),abs(z-v.max())) < 1.e-7
    picks = {float(x):(float(y),float(z)) for x,y,z in samples[np.searchsorted(query,probes)]}
    for x,v in list(picks.items()):
        if not np.isfinite(v).all():
            # At a shortened end there is no point on this part at the
            # photograph's x. Never extend the curve or use the nose here.
            assert x > max(a[:,0].max(), b[:,0].max())
            picks[x] = None
    return [float(line[0,0]), *line[:,1:].T.round(3).tolist()], picks


def statistics(values):
    if not values:
        return dict(count=0)
    return dict(count=len(values),mae=round(float(np.mean(np.abs(values))),4),
                bias=round(float(np.mean(values)),4),max=round(float(max(map(abs,values))),4))


# New upper-edge seeds, read on the original photo at EXISTING chin
# columns. The two rows are measured independently, before looking at CAD.
# Retain all earlier picks, even if one is later flagged as unstable.
UPPER = {
    'W17': {1170:211},
    'MCL40': {1156:200,1169:210},
    'AMR26': {1093:165,1097:166,1106:171},
    'A526': {1139:185,1142:186,1145:188,1147:189},
    'FW48': {1122:176,1125:178,1128:179,1132:181},
    'VF-26': {1146:181,1162:187,1172:191},
    'R26': {1099:169,1103:170,1107:172,1113:175},
    'MAC-26': {1122:173,1125:175,1130:178},
}


def opposite(ref, hand):
    from PIL import Image
    from forebody_side_trace import locate
    code=hand['code']
    seeds=json.loads(Path(__file__).with_name('forebody_trace_points.json').read_bytes())[code]
    crown=dict(zip(*seeds['crest'],strict=True))
    lower=dict(zip(*seeds['chin'],strict=True))
    extra=UPPER.get(code,{})
    assert set(extra)==lower.keys()-crown.keys()
    if not lower:return []
    assert digest(ref/hand['file'])==hand['sha256']
    off=hand['offset']
    w,h=hand['frame']
    with Image.open(ref/hand['file']) as photo:
        image=np.asarray(photo.crop((0,off,w,off+h)).convert('RGB'),float)
    rows=[]
    for x,low in lower.items():
        pair=[]
        for side,guess in (('crest',(crown|extra)[x]),('chin',low)):
            tests=[locate(image,([x],[guess+j]))[0] for j in (-1,0,1)]
            val=tests[1][1]
            spread=round(float(np.ptp([v[1] for v in tests])),3)
            if side=='chin' or x in crown:
                assert val==next(v[1] for v in hand['groups'][side]['points'] if v[0]==x+.5)
            pair.append(dict(photo=val,seed=guess,strength=tests[1][2],spread=spread))
        rows.append(dict(x=x+.5,fresh=x in extra,checks=pair))
    return rows


def exposed(tag,emit,cast,x,y,side):
    # Test either side of this exact boundary, independently of photo height.
    delta=.0625 if side==1 else -.0625
    taps=np.array([[x,y-delta],[x,y+delta]])
    outer,inner=map(int,cast(*emit(taps)))
    state='clear' if outer==0 and inner==tag else 'covered' if inner!=tag else 'joint'
    return state,outer,inner


def pairs(photo,groups,picks,emit,cast):
    # A vertical shift and a section-height discrepancy are different
    # observables. Use only the same column, two independently visible
    # rims and a unique local photographic maximum. Units stay in pixels.
    result={}
    for name,hi,lo,tag in (('nose','crest','chin',1),('halo','top','lower',2)):
        marks={key:{p[0]:p for p in groups[key]['points']} for key in (hi,lo)}
        rows=photo if tag==1 else [
            dict(x=x)for x in sorted(marks[hi].keys()&marks[lo].keys())]
        for row in rows:
            x=row['x']
            if tag==1:
                checks=row['checks']
                y=[r['photo'] for r in checks]
                high,low=picks[x]
                topstate=exposed(1,emit,cast,x,high,1)[0]
                bottom=marks[lo][x]
                assert y[1]==bottom[1] and round(low,5)==bottom[2]
                state=[topstate,bottom[3]]
                if x in marks[hi]:
                    assert marks[hi][x][1:4]==[y[0],round(high,5),topstate]
                reliable=all(v['spread']<=1. and v['strength']>32 and
                             abs(v['photo']-v['seed'])<2.1 for v in checks)
            else:
                a,b=marks[hi][x],marks[lo][x]
                y=[a[1],b[1]]
                high,low=a[2],b[2]
                state=[a[3],b[3]]
                reliable=True
            row.update(photo=y,model=[None if v is None else round(v,5) for v in (high,low)],states=state)
            assert y[1]>y[0]
            if state!=['clear','clear']:row['skip']='occluded'
            elif not reliable:row['skip']='unstable'
            else:
                up,down=np.array(row['model'])-y
                assert high<low
                row.update(height=round(float(down-up),5),centre=round(float(up+down)/2.,5))
        valid=[r for r in rows if 'skip' not in r]
        result[name]=dict(columns=rows,valid=len(valid),
                          height=statistics([r['height'] for r in valid]),
                          centre=statistics([r['centre'] for r in valid]))
    return result


def measure(raw, car, ref, study):
    code = car.code.replace(' ','-')
    hand, camera, other = cameras(study,ref,code)
    assert hand['code']==camera['code']==code
    extensions=opposite(ref,hand)
    optics = orthographic(car,hand,camera)
    xyz, faces, mask = parts(raw,car)
    xy = optics[0](xyz)
    marks = np.where(mask['nose'],1,np.where(mask['halo'],2,3))
    assert not (mask['nose'] & mask['halo']).any()
    cast, mesh = rays(xyz,faces,marks)
    curves, groups = {}, {}
    sample_count = 0
    for name, tag, keys, span in (('nose',1,('root','crest','chin'),(650,1199)),
                                   ('halo',2,('top','lower','window'),(398,900))):
        probes = [r[0] for k in keys for r in hand['groups'][k]['points']]
        triangles = xy[faces[mask[name]]]
        curves[name], picks = contour(triangles,*span,probes)
        if name=='nose':paired_picks=picks
        vertices = triangles.reshape(-1,2)
        end = vertices[vertices[:,0].argmax()]
        for key in keys:
            side = hand['groups'][key]['side']
            assert side in (1,2)
            readings = hand['groups'][key]['points']
            assert [r[:2] for r in readings]==[r[:2] for r in camera['groups'][key]['points']]
            points, err, visible, ends = [], [], [], []
            for x,y,_,_ in readings:
                if picks[x] is None:
                    assert name == 'halo' and key == 'top' and x == max(probes)
                    assert 0 < x-end[0] < 3.
                    observed = int(cast(*optics[1](np.array([[x,y]])))[0])
                    assert observed != tag
                    points.append([x,y,None,'end',None,observed])
                    ends.append(dict(x=x,vertex=end.round(5).tolist(),shortfall=round(float(x-end[0]),5)))
                    continue
                predicted = picks[x][side-1]
                state,outer,inner=exposed(tag,optics[1],cast,x,predicted,side)
                points.append([x,y,round(predicted,5),state,outer,inner])
                err.append(predicted-y)
                if state=='clear':
                    visible.append(predicted-y)
            groups[key] = dict(item=name,side=side,points=points,visible=statistics(visible),**statistics(err))
            if ends:
                groups[key]['ends'] = ends
            assert groups[key]['count'] + len(ends) == len(points)
            sample_count += len(points)
    return dict(code=code, file=hand['file'], sha256=hand['sha256'], second=other['sha256'],
                samples=sample_count, curves=curves, groups=groups,
                pairs=pairs(extensions,groups,paired_picks,optics[1],cast))


def survey(path,ref,study):
    raw = path.read_bytes()
    plate = {car.code.replace(' ','-'):measure(raw,car,ref,study) for car in GRID}
    assert len(plate)==11
    total = sum(v['samples'] for v in plate.values())
    count = sum(g['visible']['count'] for v in plate.values() for g in v['groups'].values())
    assert total==553 and 0<count<total
    return dict(mesh=sha256(raw).hexdigest(),samples=total,clear=count,
                method=digest(Path(__file__)),optics=digest(Path(__file__).with_name('forebody_bridge_sight.py')),
                reader=digest(Path(__file__).with_name('registration.py')),
                seeds=digest(Path(__file__).with_name('forebody_trace_points.json')),
                edge=digest(Path(__file__).with_name('forebody_side_trace.py')),
                registration=digest(study/'WheelCamera.json'),trace=digest(study/'WheelTrace.json'),cars=plate)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('mesh',type=Path)
    p.add_argument('ref',type=Path)
    p.add_argument('study',type=Path)
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    root = args.study.resolve()
    assert __debug__ and root.is_dir() and args.mesh.name=='Atelier.mesh'
    data=survey(args.mesh,args.ref,root)
    target=root/'InstalledSight.json'
    temp=target.with_suffix('.pending')
    assert not target.is_symlink() and not temp.is_symlink() and not temp.exists()
    if not args.check:
        if target.exists():
            prior=json.loads(target.read_bytes())
            assert list(prior['cars'])==list(data['cars']) and prior['trace']==data['trace']
        with temp.open('x',encoding='utf8') as f:
            json.dump(data,f,ensure_ascii=False,separators=(',',':'),allow_nan=False)
        assert json.loads(temp.read_bytes())==data
        temp.replace(target)
    assert data==json.loads(target.read_bytes())
    print(data['mesh'][:16], data['clear'], '/',data['samples'])


if __name__=='__main__':
    main()
