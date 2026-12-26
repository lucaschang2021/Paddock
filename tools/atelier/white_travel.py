"""Open the actual white scenes, evaluate all 25 integer display frames.

Send only evaluated wing surfaces and the two nose mounting parts to the
distance routine over a pipe. Coordinates are millimetres from the front
axle, positive X to the rear and positive Z upwards.
"""
from argparse import ArgumentParser
from base64 import b64encode
from collections import defaultdict
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import sys

import bpy
import numpy as np

HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))
from white_pose_check import points,matrix,angle,digest,FRONT,REAR

ROLES=dict(zip(['f0','f1','f2','r0','r1','r2','shell','stand','shoe'],
               FRONT+REAR+('Survival cell and nose','Nose pylon','Pylon shoe return'),strict=True))
TAGS={v:k for k,v in ROLES.items()}
PAIRS=[['f0','f1'],['f1','f2'],['shell','f0'],['shell','f1'],['shell','f2'],
       ['stand','f2'],['r0','r1'],['r1','r2']]
SECTIONS=[dict(id='fore',y=379.,roles=['f0','f1','f2']),
          dict(id='aft',y=249.375,roles=['r0','r1','r2']),
          dict(id='nose',y=.125,roles=['shell','f0','f1','f2'])]
COUNT=25


def encode(v):
    return b64encode(v.tobytes()).decode('ascii')


def cell(obj,dg):
    mesh=obj.evaluated_get(dg).data
    mesh.calc_loop_triangles()
    idx=np.empty(len(mesh.loop_triangles)*3,dtype='<u4')
    mesh.loop_triangles.foreach_get('vertices',idx)
    v=points(obj,dg).astype('<f8')
    assert len(idx)>0 and idx.min()>=0 and idx.max()<len(v)
    return v,dict(xyz=encode(v),index=encode(idx),transforms=[])


def verify_contacts(scene,objects,rows):
    """Independent Blender BVH check. Both witnesses must be on the indicated
    evaluated surfaces and agree with the distance to the opposing part."""
    from mathutils import Vector
    residual=[0.,0.]
    tested=0
    for i in range(COUNT):
        scene.frame_set(i+1)
        dg=bpy.context.evaluated_depsgraph_get()
        index=defaultdict(list)
        for ob in objects:
            obj=ob.evaluated_get(dg)
            matrix=obj.matrix_world.copy()
            index[TAGS[ob['Part']]].append((obj,matrix,matrix.inverted()))
        def nearest(label,q):
            best=math.inf
            for view,w,inv in index[label]:
                ok,hit,_,_=view.closest_point_on_mesh(inv@q)
                if ok:best=min(best,(w@hit-q).length*1000.)
            return best
        for name,h in rows.items():
            a,b=name.split('-')
            values=h[i]
            for own,other,p in [(a,b,values[1:4]),(b,a,values[4:7])]:
                w=Vector(p)*.001
                error=nearest(own,w)
                delta=abs(nearest(other,w)-values[0])
                residual[0]=max(residual[0],error)
                residual[1]=max(residual[1],delta)
                tested+=1
                if max(error,delta)>.002:
                    raise RuntimeError((i+1,own,other,p,error,delta))
    return dict(points=tested,onSkin=residual[0],opposite=residual[1])


def solve(folder,row):
    code=row['code']
    file=folder/(code+'.blend')
    sig=digest(file)
    bpy.ops.wm.open_mainfile(filepath=str(file),load_ui=False,use_scripts=False)
    s=bpy.context.scene
    assert s['Chassis'].replace(' ','-')==code and s['Source geometry SHA-256']==row['whiteGeometry']
    s.frame_set(1)
    view=bpy.context.evaluated_depsgraph_get()
    objects=sorted((ob for ob in s.objects if ob.get('Part') in TAGS),key=lambda o:o.name)
    groups=defaultdict(list)
    base={}
    angle_log={k:[]for k in ROLES}
    for ob in objects:
        xyz,rec=cell(ob,view)
        base[ob.name]=(xyz,rec,matrix(ob,view))
        groups[TAGS[ob['Part']]].append(rec)
    assert all(k in groups for pair in PAIRS for k in pair),(code,groups.keys())
    peak=0.
    for i in range(COUNT):
        s.frame_set(i+1)
        dg=bpy.context.evaluated_depsgraph_get()
        moving=defaultdict(list)
        for ob in objects:
            xyz,record,parked=base[ob.name]
            mat=matrix(ob,dg)
            key=TAGS[ob['Part']]
            moving[key].append(angle(mat,parked))
            rel=mat@np.linalg.inv(parked)
            rel[:3,3]*=1000.
            flat=rel[:3].flatten().tolist()
            record['transforms'].append(flat)
            actual=points(ob,dg)
            err=np.linalg.norm(xyz@rel[:3,:3].T+rel[:3,3]-actual,axis=1)
            peak=max(peak,float(err.max()))
        for k in groups:angle_log[k].append(round(max(moving[k]),6))
    assert peak<.001,(code,peak)
    # The fast path below uses rigid mappings verified against evaluated
    # vertices at every frame. It never falls back to the coarse source net.
    payload=json.dumps(dict(groups=groups,pairs=PAIRS,sections=SECTIONS,count=COUNT),allow_nan=False)
    result=subprocess.run(['node',str(HERE/'wing-distance.cjs')],input=payload,
          stdout=subprocess.PIPE,text=True,encoding='utf8',check=True,
          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    out=json.loads(result.stdout)
    out['witnesses']=verify_contacts(s,objects,out['gaps'])
    assert digest(file)==sig
    out.update(blend=sig,code=code,geometry=row['whiteGeometry'],axle=row['axleMM'],
               fit=peak,angle={k:v for k,v in angle_log.items()if v})
    print(code,{k:round(min(p[0]for p in history),4)for k,history in out['gaps'].items()},
          'mm',round(peak,7),flush=True)
    return out


def write(book,data):
    tmp=book.with_suffix('.pending')
    tmp.write_text(json.dumps(data,separators=(',',':'),allow_nan=False)+'\n',encoding='utf8')
    os.replace(tmp,book)


def main(args):
    manifest=args.folder/'Measurements.json'
    doc=json.loads(manifest.read_bytes())
    hashes={k:digest(HERE/k)for k in ('white_travel.py','white_pose_check.py','wing-distance.cjs')}
    report=dict(schema=1,source=hashes,measurements=digest(manifest),blender=bpy.app.version_string,
                frames=COUNT,sections=SECTIONS,roles=ROLES,pairs=PAIRS,cars={})
    if args.output.is_file():
        old=json.loads(args.output.read_bytes())
        if all(report[k]==old.get(k) for k in report if k!='cars'):report=old
    assert len(doc['cars'])==11
    for row in doc['cars']:
        code=row['code']
        if args.cars and code not in args.cars:continue
        prior=report['cars'].get(code)
        if prior and prior['blend']==digest(args.folder/(code+'.blend')):continue
        print('Inspecting',code,flush=True)
        report['cars'][code]=solve(args.folder,row)
        write(args.output,report)
    if not args.cars:assert len(report['cars'])==11


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('folder',type=Path)
    cli.add_argument('output',type=Path)
    cli.add_argument('--cars',nargs='+')
    args=cli.parse_args(sys.argv[sys.argv.index('--')+1:])
    main(args)
