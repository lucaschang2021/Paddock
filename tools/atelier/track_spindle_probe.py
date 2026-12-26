"""Read a real 18 degree rim displacement in the profile projects.

Run with regular Python; --blender supplies the Blender 5.2 executable.
The outer fairing, rim and rubber are removed from this diagnostic only.
Coordinates come from the evaluated scene, including its hook modifiers.
Triangulated poses travel over stdout and never land in a scratch folder.
"""
import os
os.environ['ATELIER_SERIES']='track'
from argparse import ArgumentParser
from base64 import b64encode,b64decode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import math
import subprocess
import sys

import numpy as np

HERE=Path(__file__).resolve()
sys.path.insert(0,str(HERE.parent))
from grid import GRID


def corner(scene,car,degrees):
    import bpy
    from track_shutter import fixed_mask,coords,ownership,world
    group=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle')).children[8]
    spin=next(o for o in group.objects if o.name.startswith('Spindle •'))
    # Match the actual turn, even if the old curve has eased in/out.
    lo,hi=2.,3.
    for _ in range(17):
        t=(lo+hi)*.5
        scene.frame_set(2,subframe=t-2.)
        if -math.degrees(spin.rotation_euler.y)<degrees:lo=t
        else:hi=t
    scene.frame_set(2,subframe=(lo+hi-4.)*.5 if degrees else 0.)
    angle=-math.degrees(spin.rotation_euler.y)
    if abs(angle-degrees)>.002:raise ValueError((car.id,angle))
    graph=bpy.context.evaluated_depsgraph_get()
    table=ownership(car.id)
    exposed=ownership(car.id,expose=True)
    xyz=[]
    normals=[]
    faces=[]
    colours=[]
    residual=[]
    total=0
    for piece in group.objects:
        if piece.type!='MESH':continue
        key=piece.material_slots[0].material.name.replace('Sakhir • ','').split('.')[0]
        fixed=fixed_mask(table,8,piece)
        if fixed is None and key!='Brake disc':continue
        ob=piece.evaluated_get(graph)
        v=world(coords(ob.data),ob.matrix_world)
        if fixed is not None:
            mat={'Twill carbon':0,'Anodised alloy':6,'Machined alloy':7,
                 'Inner lining':8,'Caliper':25}[key]
            q=table[8,mat][0]
            residual.extend(np.linalg.norm((q-v)[fixed],axis=1)*1000)
        # Use the evaluated mesh's own normals and winding.
        n=np.empty((len(ob.data.vertices),3),dtype='f')
        ob.data.vertices.foreach_get('normal',n.ravel())
        n=n@np.asarray(ob.matrix_world)[:3,:3].T
        f=np.empty(len(ob.data.loops),dtype='i')
        ob.data.loops.foreach_get('vertex_index',f)
        f=f.reshape(-1,3)
        if fixed is not None:
            f=f[exposed[8,mat][1][f[:,0]]]
        # CAD coordinates are in mm. The wheel centre is always x=0.
        p=v[:,[0,2,1]]*[1000.,1000.,-1000.]
        p[:,0]-=car.front
        xyz.append(p.astype('f'))
        normals.append((n[:,[0,2,1]]*[1.,1.,-1.]).astype('f'))
        colours.append(np.full(len(f),{'Twill carbon':1,'Brake disc':3,'Caliper':0,
             'Inner lining':2,'Anodised alloy':4,'Machined alloy':5}[key],dtype='B'))
        faces.append(f+total)
        total+=len(p)
    e=np.array(residual)
    if e.size!=7675:raise ValueError(('front fixed vertices',e.size))
    return dict(xyz=np.vstack(xyz),n=np.vstack(normals),f=np.vstack(faces),
                tone=np.concatenate(colours),maxMM=e.max(),moved=int((e>.005).sum()),
                angle=angle,turn=int(degrees))


def extract(track,codes,turns):
    import bpy
    for c in GRID:
        code=c.code.replace(' ','-')
        if code not in codes:continue
        path=track/'Profiles'/(code+'.blend')
        data=json.loads(path.with_suffix('.json').read_bytes())
        if sha256(path.read_bytes()).hexdigest()!=data['blend']:raise ValueError(code)
        bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
        scene=bpy.context.scene
        if scene['Atelier view']!='profile' or scene['Atelier team']!=c.id:raise ValueError(code)
        for degrees in turns:
            pose=corner(scene,c,degrees)
            buf=BytesIO()
            np.savez(buf,**pose,code=code,digest=data['blend'])
            print('\nCORNER>'+b64encode(buf.getvalue()).decode(),flush=True)


def produce(args):
    import white_audit as audit
    from PIL import Image
    audit.PLATES['bearing']=((.434,.238,-1.),(60.,362.,-793.),639.,1.384)
    audit.PALETTE=np.array([[225,221,213],[71,78,86],[38,40,43],[134,141,148],
                            [144,149,150],[226,173,97]],dtype='f')
    w=args.width
    h=round(w/1.384)
    order=[c.code.replace(' ','-') for c in GRID]
    if args.cars:order=[k for k in order if k in args.cars]
    turns=[0,18] if args.centre else [18]
    sheet=Image.new('RGB',(w*len(turns),h*len(order)))
    cmd=[str(args.blender),'--background','--factory-startup','--disable-autoexec',
         '--python-exit-code','1','-t','4','--python',str(HERE),'--',str(args.track),
         ','.join(order),','.join(map(str,turns))]
    records={}
    with subprocess.Popen(cmd,stdout=subprocess.PIPE) as proc:
        for line in proc.stdout:
            if not line.startswith(b'CORNER>'):
                if line.strip():print(line.decode(errors='replace').strip()[:200],flush=True)
                continue
            with np.load(BytesIO(b64decode(line[7:])),allow_pickle=False) as data:
                scene=audit.EmbreeScene()
                v,n,f,tone=(data[k] for k in ('xyz','n','f','tone'))
                geom=audit.TriangleMesh(scene,v,f)
                img=audit.draw((scene,geom,v,n,f,tone),'bearing',w,16,False)['clay']
                code=str(data['code'])
                deg=int(data['turn'])
                sheet.paste(img,(w*turns.index(deg),h*order.index(code)))
                report={k:data[k].item() for k in ('maxMM','moved','angle','digest')}
                if (args.verify or not deg) and report['moved']:raise ValueError((code,report))
                records.setdefault(code,{})[deg]=report
                print(code,deg,report['moved'],round(report['maxMM'],4),flush=True)
        if proc.wait():raise RuntimeError('Blender cannot read profile rig')
    if list(records)!=order or not all(list(r)==turns for r in records.values()):
        raise ValueError('Profile grid is incomplete')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    sheet.save(args.output,lossless=True)
    args.output.with_suffix('.json').write_text(json.dumps(records,indent=1)+'\n',encoding='utf8')


if __name__=='__main__':
    if 'bpy' in sys.modules:
        root,slots,turns=sys.argv[sys.argv.index('--')+1:]
        extract(Path(root),slots.split(','),list(map(int,turns.split(','))))
    else:
        opt=ArgumentParser(description=__doc__)
        opt.add_argument('track',type=Path)
        opt.add_argument('output',type=Path)
        opt.add_argument('--blender',required=True,type=Path)
        opt.add_argument('--width',type=int,default=724)
        opt.add_argument('--cars',nargs='+')
        opt.add_argument('--centre',action='store_true')
        opt.add_argument('--verify',action='store_true')
        produce(opt.parse_args())
