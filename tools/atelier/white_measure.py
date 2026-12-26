"""Collect bounded checks for the white series. No model is rewritten.

Run after white_guard, white_motion_check, track_brake_check, the STEP
continuity probe, the export readback and the fixed-camera registrations.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from math import dist
import json


def read(file):
    return json.loads(file.read_bytes())


def code(key):
    return key.upper().removeprefix('F1').replace(' ','').replace('-','')


def index(rows,key='code'):
    output={code(r[key]):r for r in rows}
    assert len(output)==len(rows)==11
    return output


def build(audit,root,repo):
    source=repo/'specs/fia_2026_11teams_spec.json'
    refs=read(repo/'assets_ref/index.json')
    spec=read(source)
    h=sha256(source.read_bytes()).hexdigest()
    assert h==refs['specSHA256']
    hard=spec['global_hard_invariants_mm']
    teams=index(spec['teams'],'chassis')
    db=root/'Checks'
    white=root/'White'
    ca=read(white/'Continuity.json')
    smooth=index(ca['cars'],'car')
    fits=[read(db/(n+'.json')) for n in ('Side','Angles','CameraSensitivity','StationDetails')]
    assert len({r['mesh'] for r in fits})==1
    side,angle,camera=[index(r['cars']) for r in fits[:3]]
    stations={r['id']:r for r in fits[3]['cars']}
    nose=index(read(db/'Nose.json')['cars'])
    pairs=index(read(audit/'QA-final.json'))
    motion=index(read(audit/'QA-actuation.json'),'car')
    brakes=read(audit/'BrakeCheck.json')
    rolling=read(db/'Wheels.json')
    brakes_by_car=index(brakes['checks'])
    cars=[]
    for key,r in refs['teams'].items():
        label=r['model']
        k=code(label)
        team=teams[k]
        data=read(audit/'after'/(label+'.json'))
        info=read(white/(label+'.json'))
        m=pairs[k]
        rig=motion[k]
        settings=m['configuration']
        shape=data['meshHash']
        assert shape==info['source']==m['geometry'] and data['team']==key
        assert data['parts']==m['parts']==info['count']
        assert side[k]['id']==angle[k]['id']==key
        assert settings['frontRod']==team['suspension']['front'].split('_')[0]
        assert settings['rearRod']==team['suspension']['rear'].split('_')[0]
        assert len(rig['front'])==settings['movingFrontProfiles']
        assert settings['rearProfiles']==hard['active_aero_mechanics']['rear_wing_total_elements']
        assert len(rig['samples'])==9 and not any(p['new'] for p in rig['samples'])
        assert len(m['proofs'])==20 and not any(m['patchMinMM'])
        assert m['widthMM']<=hard['overall_width_max']
        assert m['wheelbaseMM']<=hard['wheelbase_max']
        def spread(name):
            a,b=data[name+'MM']
            return round(b[2]-a[2],3)
        worst=max(angle[k]['points'],key=lambda e:dist(e['matched'],e['observed']))
        cur=smooth[k]['surfaces']
        assert smooth[k]['step']==sha256((root/'STEP'/(label+'.step')).read_bytes()).hexdigest()
        paired=smooth[k]['bilateral']
        assert 'Halo' in paired
        assert all(v['maxReflectedMM']<.001 and v['maxPlaneAngleDeg']<.001 for v in paired.values())
        corner=brakes_by_car[k]['corners']
        assert len(corner)==4 and all(q['forks']>0 for q in corner)
        car=dict(code=label,team=key,spec=team['id'],whiteGeometry=shape,step=smooth[k]['step'],
            widthMM=round(m['widthMM'],4),axleMM=m['wheelbaseMM'],contactsMM=m['patchMinMM'],
            floorMM=spread('floor'),frontWingMM=spread('wing'),parts=m['parts'],
            configuration=settings,
            travel=dict(frontPieces=rig['front'],frontDegrees=rig['primaryDegrees'],rearDegrees=rig['rearDegrees'],
                maxPivotDriftMM=rig['maxPivotDriftMM'],checkedFrames=[p['frame'] for p in rig['samples']],
                newPartCrossings=0,maxFrontMM=rig['samples'][-1]['frontMaxMM'],maxRearMM=rig['samples'][-1]['rearMaxMM']),
            cornerChecks=sum(p['rimClearancePoses'] for p in corner),
            grooveChecks=m['geometryCheck']['seams'],skins=len(cur),pairs=len(m['proofs']),
            bilateral=dict(samples=sum(v['samples'] for v in paired.values()),
                maxPositionMM=max(v['maxReflectedMM'] for v in paired.values()),
                maxPlaneDeg=max(v['maxPlaneAngleDeg'] for v in paired.values()),halo=paired['Halo']),
            curvatureProbes=sum(v['comparisons'] for v in cur.values()),
            photo=dict(sideMeanPx=side[k]['meanPixels'],obliqueMeanPx=angle[k]['meanPixels'],
                obliqueWorstPx=angle[k]['maxPixels'],worstArea=worst['name'],
                sideFirstRearPx=camera[k]['sideFirstDistancePx'],
                nosePoints=nose[k]['points'],noseBeforePx=nose[k]['previousPx'],noseNowPx=nose[k]['currentPx'],
                tCamPx=stations[key]['camera']['meanPx'],carrierPx=stations[key]['drum']['meanPx']))
        cars.append(car)
        print(label,car['curvatureProbes'],car['frontWingMM'],car['photo']['worstArea'])
    report=dict(specSHA256=h,mesh=fits[0]['mesh'],cars=cars,
        reference=dict(wheels=rolling['wheels'],source=rolling['regulations'],brakes=brakes['common']),
        limitations=[
            'Exterior reconstruction using visible reference landmarks, not homologation or manufacturer CAD.',
            'Side coordinates use a 1200 px frame. Oblique coordinates use a 768 x 432 px frame. Residuals include camera pose, load and suspension differences. They are not dimensional tolerances.',
            'The nominal rim designation differs from the bead seat diameter in Article C10.7.2. The front wing stays within its reference volumes. Single mobile-flap examples are clamped at the lower pylon connection.',
            'The poses demonstrate estimated linkage travel. Tests cover sampled member pairs, not a continuous dynamics solution.',
            'Surface derivatives are compared at internal seams on each named STEP skin. No continuity claim between distinct manufactured pieces.'
        ])
    (white/'Measurements.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')


if __name__=='__main__':
    cli=ArgumentParser()
    cli.add_argument('audit',type=Path)
    cli.add_argument('track',type=Path)
    args=cli.parse_args()
    build(args.audit,args.track,Path(__file__).resolve().parents[2])
