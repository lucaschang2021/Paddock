"""Reopen the shipped white cars and measure the pose of the actual parts.

Blender background, --disable-autoexec --python white_pose_check.py --
<White> <report.json>. Read-only inputs, hash-bound report. No render.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

import bpy
import numpy as np


FRONT=('Main plane','First flap','Trim flap')
REAR=('Rear wing main plane','Lower rear flap','Active rear flap')
FRAMES=list(range(1,26,3))


def digest(path):
    with path.open('rb') as f:
        return sha256(f.read()).hexdigest()


def points(obj,dg):
    view=obj.evaluated_get(dg)
    data=view.data
    v=np.empty(3*len(data.vertices),dtype='f')
    data.vertices.foreach_get('co',v)
    m=np.asarray(view.matrix_world,dtype=float)
    return (v.reshape(-1,3)@m[:3,:3].T+m[:3,3])*1000.


def rod(obj,dg,length):
    xyz=points(obj,dg)
    centre=xyz.mean(axis=0)
    _,_,basis=np.linalg.svd(xyz-centre,full_matrices=False)
    axis=basis[0].copy()
    if axis[1]*centre[1]<0.:axis*=-1.
    # Orient the dominant axis outwards. This reads actual geometry
    # independently of the object label or nominal suspension setting.
    tilt=math.degrees(math.atan2(axis[2],math.hypot(*axis[:2])))
    projected=(xyz-centre)@axis
    limits=centre+np.array([projected.min(),projected.max()])[:,None]*axis
    direction='push' if tilt<0 else 'pull'
    assert abs(tilt)>1. and abs(limits[1,1])>abs(limits[0,1])+100.
    assert obj['Part'].lower().startswith(direction),obj.name
    return dict(axle='front' if centre[0]<length*.5 else 'rear',
                side='left' if centre[1]>0 else 'right',type=direction,
                outwardDegrees=round(tilt,4),spanMM=round(float(np.ptp(projected)),3))


def matrix(part,dg):
    return np.asarray(part.evaluated_get(dg).matrix_world,dtype=float).copy()


def angle(a,b):
    # atan2 keeps the small-angle motion and the parked position stable.
    q=a[:3,:3]@np.linalg.inv(b[:3,:3])
    assert abs(np.linalg.det(q)-1.)<1.e-5
    assert np.max(abs(q@q.T-np.eye(3)))<1.e-5
    v=(q[2,1]-q[1,2],q[0,2]-q[2,0],q[1,0]-q[0,1])
    return math.degrees(math.atan2(math.hypot(*v),np.trace(q)-1.))


def inspect(folder,row,spec,*,assembly=False):
    code=row['code']
    path=folder/(code+('-Assembly.blend' if assembly else '.blend'))
    source=digest(path)
    bpy.ops.wm.open_mainfile(filepath=str(path.resolve()),load_ui=False,use_scripts=False)
    scene=bpy.context.scene
    assert scene['Chassis'].replace(' ','-')==code and scene['Source geometry SHA-256']==row['whiteGeometry']
    scene.frame_set(1)
    dg=bpy.context.evaluated_depsgraph_get()
    parts=[obj for obj in scene.objects if 'Part' in obj]
    assert len(parts)==row['parts']
    roles={}
    for obj in parts:roles.setdefault(obj['Part'],[]).append(obj)
    def span(name):
        part,=roles[name]
        return round(float(np.ptp(points(part,dg)[:,1])),4)
    intake=span('Roll hoop intake')
    tv=span('Onboard camera')
    links=sorted([rod(part,dg,row['axleMM']) for name in ('Push rod','Pull rod')
                  for part in roles.get(name,[])],key=lambda q:(q['axle'],q['side']))
    for end in ('front','rear'):
        pair=[link for link in links if link['axle']==end]
        assert len(pair)==2 and {q['side'] for q in pair}=={'left','right'}
        assert all(spec['suspension'][end].startswith(q['type']+'_rod') for q in pair)
        assert abs(pair[0]['outwardDegrees']-pair[1]['outwardDegrees'])<.1
    targets={name:roles[name] for name in FRONT+REAR}
    parked={obj.name:matrix(obj,dg) for group in targets.values() for obj in group}
    spans={}
    for group in targets.values():
        for part in group:
            y=points(part,dg)[:,1]
            spans[part.name]=[round(float(y.min()),3),round(float(y.max()),3)]
    observed={name:[] for name in targets}
    moved={name:set() for name in targets}
    per_part={part.name:[] for group in targets.values() for part in group}
    for frame in FRAMES:
        scene.frame_set(frame)
        dg=bpy.context.evaluated_depsgraph_get()
        for name,group in targets.items():
            values=[]
            for obj in group:
                mat=matrix(obj,dg)
                ref=parked[obj.name]
                deg=angle(mat,ref)
                if deg<1.e-4:
                    assert np.max(abs(mat[:3,3]-ref[:3,3]))<1.e-6
                else:moved[name].add(obj.name)
                values.append(deg)
                per_part[obj.name].append(deg)
            observed[name].append(round(max(values),5))
    moving_front=[n for n in FRONT if moved[n]]
    moving_rear=[n for n in REAR if moved[n]]
    assert set(moving_front)==set(row['travel']['frontPieces']),moving_front
    assert moving_rear==list(REAR[1:]),moving_rear
    segments={}
    peak_disagreement=0.
    for key in moving_front+moving_rear:
        readings=observed[key]
        endpoint=row['travel']['frontDegrees' if key in FRONT else 'rearDegrees']
        assert readings[0]==0 and min(np.diff(readings))>0.
        assert abs(readings[-1]-endpoint)<.002,(code,key,readings,endpoint)
        for name in moved[key]:
            peak_disagreement=max(peak_disagreement,float(np.max(abs(np.array(per_part[name])-readings))))
        assert peak_disagreement<.002,(key,peak_disagreement)
        ranges=sorted(spans[n] for n in moved[key])
        # A single through-flap and two half-flaps are both used. Check
        # that both sides are actually covered and the central gap is fixed.
        assert ranges[0][0]<-400 and ranges[-1][1]>400
        assert abs(ranges[0][0]+ranges[-1][1])<.25
        if len(ranges)==1:
            assert ranges[0][0]<0.<ranges[0][1]
        else:
            assert key in moving_front and len(ranges)==2
            assert ranges[0][1]<0.<ranges[1][0] and abs(ranges[0][1]+ranges[1][0])<.25
        assert len(roles[key])==row['configuration']['foilSegments'][key]
        segments[key]=ranges
    assert digest(path)==source
    return dict(code=code,source=source,spec=spec['id'],links=links,
                intakeBodyWidthMM=intake,cameraWidthMM=tv,
                front=moving_front,rear=moving_rear,maximumDegrees=observed,activeSpanMM=segments,
                peakAngleDifferenceDeg=round(peak_disagreement,7))


def main():
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--cars',nargs='+')
    o=p.parse_args(sys.argv[sys.argv.index('--')+1:])
    if o.out.suffix!='.json':raise ValueError('Write a JSON report')
    source=Path(__file__).resolve().parents[2]/'specs/fia_2026_11teams_spec.json'
    specs={c['id']:c for c in json.loads(source.read_bytes())['teams']}
    doc=json.loads((o.folder/'Measurements.json').read_bytes())
    assert doc['specSHA256']==digest(source) and len(specs)==len(doc['cars'])==11
    observed={}
    for row in doc['cars']:
        if o.cars and row['code'] not in o.cars:continue
        item=inspect(o.folder,row,specs[row['spec']])
        observed[row['code']]=item
        print('Read',row['code'],[q['outwardDegrees'] for q in item['links'][::2]],
              item['front'],item['rear'],item['intakeBodyWidthMM'],item['cameraWidthMM'],flush=True)
    assert len(observed)==(len(set(o.cars)) if o.cars else 11)
    out=dict(blender=bpy.app.version_string,specSHA256=digest(source),frames=FRAMES,
             axes='World XYZ, metres. Outward rod rise in degrees relative to static floor.',
             scope='Exhibit geometry and keyframes. Not suspension kinematics, loads or telemetry.',
             cars=observed)
    o.out.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':
    main()
