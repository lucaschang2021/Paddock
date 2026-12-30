"""Measure the fitted Assembly files. This checker never saves a scene.

blender --background --factory-startup --disable-autoexec --python-exit-code 1
        --python tools/atelier/forebody_mechanics.py -- <Forebody> [code ...]
Run from the worktree with the original Track/White measurement packet present.
"""
from collections import Counter
from pathlib import Path
import json
import sys

import bpy
import numpy as np

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from white_pose_check import FRONT, REAR, FRAMES, digest, inspect, points

def read(path):
    return json.loads(path.read_bytes())

def section(obj,dg,length):
    """Intersect the evaluated triangulation with its midspan normal plane."""
    mesh=obj.evaluated_get(dg).data
    xyz=points(obj,dg)
    o=xyz.mean(0)
    _,_,span=np.linalg.svd(xyz-o,full_matrices=False)
    axis=span[0].copy()
    if axis[1]*o[1]<0:axis*=-1.
    t=(xyz-o)@axis
    t-=.5*(t.min()+t.max())
    mesh.calc_loop_triangles()
    indices=np.empty(3*len(mesh.loop_triangles),dtype='i')
    mesh.loop_triangles.foreach_get('vertices',indices)
    a=indices
    b=np.roll(indices.reshape(-1,3),1,axis=1).ravel()
    cross=(t[a]<0)&(t[b]>=0)
    a,b=a[cross],b[cross]
    pts=xyz[a]+(xyz[b]-xyz[a])*(t[a]/(t[a]-t[b]))[:,None]
    assert len(pts)>=6,(obj.name,len(pts))
    # Opposite ends of the longest segment fix the chord. The transverse
    # direction is constrained to the slice, not the global vertical axis.
    i,j=np.unravel_index(np.linalg.norm(pts[None]-pts[:,None],axis=2).argmax(),(len(pts),len(pts)))
    if pts[j,0]<pts[i,0]:i,j=j,i
    u=pts[j]-pts[i]
    chord=np.linalg.norm(u)
    u/=chord
    v=np.cross(axis,u)
    if v[2]<0:v*=-1.
    xy=(pts-pts[i])@np.array([u,v]).T
    angle=np.arctan2(*(xy-xy.mean(0)).T[::-1])
    xy=xy[np.argsort(angle)]
    thickness=np.ptp(xy[:,1])
    return dict(part=obj['Part'],side='left' if o[1]>0 else 'right',
                axle='front' if o[0]<length*.5 else 'rear',centre=o.round(2).tolist(),
                span=round(float(np.ptp(t)),3),profile=xy.round(4).tolist(),
                chord=round(float(chord),3),thickness=round(float(thickness),3),
                ratio=round(float(thickness/chord),5))

def remeasure(folder,packet,row,spec):
    code=row['code']
    assert packet['file']==code+'-Assembly.blend'
    adapted=dict(row,parts=packet['count'],whiteGeometry=packet['source'])
    pose=inspect(folder,adapted,spec,assembly=True)
    assert pose['source']==packet['sha256']
    scene=bpy.context.scene
    scene.frame_set(1)
    dg=bpy.context.evaluated_depsgraph_get()
    parts=[obj for obj in scene.objects if 'Part' in obj]
    counts=Counter(obj['Part'] for obj in parts)
    wing=('Main plane','First flap','Trim flap','Rear wing main plane','Lower rear flap','Active rear flap')
    assert all(counts[k]==row['configuration']['foilSegments'][k] for k in wing)
    assert len(pose['front'])==(1 if code in ('W17','AMR26')else 2)
    trim=pose['activeSpanMM']['Trim flap']
    if code=='W17':assert len(trim)==2 and trim[1][0]>100.
    if code=='AMR26':assert len(trim)==1 and trim[0][0]<0<trim[0][1]
    arms=[section(obj,dg,row['axleMM'])for obj in parts if obj['Part']in('Upper wishbone','Lower wishbone','Push rod','Pull rod','Track rod')]
    arms.sort(key=lambda a:(a['axle'],a['side'],a['part'],a['centre'][0]))
    assert len(arms)==24
    for end in ('front','rear'):
        for side in ('left','right'):
            group=[a for a in arms if a['axle']==end and a['side']==side]
            assert len(group)==6 and max(q['ratio']for q in group)<.61
            assert sum(q['part']=='Upper wishbone' for q in group)==2
            assert sum(q['part']=='Lower wishbone' for q in group)==2
            assert sum(q['part']in ('Pull rod','Push rod') for q in group)==1
    print(code,'sections',len(arms),'rod angles',[q['outwardDegrees']for q in pose['links'][::2]],
          'trim',trim,flush=True)
    survey=Counter({name:counts[name]for name in (
        *FRONT,*REAR,'Tyre wake board','Board hanger','Diffuser sidewall','Diffuser fence',
        'Pitot aerial tip','Flap hinge','Endplate shoe','Onboard camera','Flap actuation link')})
    assert not any('beam wing' in s.lower()or 'wheel brow' in s.lower() for s in counts)
    assert survey['Tyre wake board']>=2 and survey['Diffuser fence']>=2
    widths={}
    for name in wing:
        y=np.concatenate([points(p,dg)[:,1]for p in parts if p['Part']==name])
        assert abs(y.min()+y.max())<.45 and np.ptp(y)>800.
        widths[name]=round(float(np.ptp(y)),3)
    pose.update(profiles=arms,counts=survey,widths=widths)
    return pose

def main(folder,codes):
    assert __debug__ and folder.name=='Forebody' and not folder.is_symlink()
    spec=Path(__file__).resolve().parents[2]/'specs'/'fia_2026_11teams_spec.json'
    ref=read(folder.parent/'Track'/'White'/'Measurements.json')
    assert digest(spec)==ref['specSHA256']
    teams={r['id']:r for r in read(spec)['teams']}
    members=read(folder/'Assembly.json')
    cars={}
    for row in ref['cars']:
        code=row['code']
        if codes and code not in codes:continue
        cars[code]=remeasure(folder,members[code],row,teams[row['spec']])
    if codes:
        assert set(codes)==set(cars)
        return
    assert len(cars)==len(teams)==11
    dst=folder/'Checks'/'Mechanics.json'
    tmp=dst.with_suffix('.pending')
    assert not dst.is_symlink()and not tmp.is_symlink()
    doc=dict(spec=ref['specSHA256'],version=bpy.app.version_string,frames=FRAMES,units='mm',cars=cars)
    tmp.write_text(json.dumps(doc,ensure_ascii=False,allow_nan=False,indent=1)+'\n',encoding='utf8')
    tmp.replace(dst)
    print('Checked',len(cars),'assemblies',sum(len(r['profiles'])for r in cars.values()),'cross sections',flush=True)

if __name__=='__main__':
    folder,*codes=sys.argv[sys.argv.index('--')+1:]
    main(Path(folder),codes)
