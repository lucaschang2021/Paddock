"""Unpainted engineering proofs of the rendered CAD surfaces.

Trace the display tessellation at its true size. No albedo, branding, textures,
normal maps, backplates or post-production. Oblique plates use the optional
steering pose. Plan, underside, nose and rear views are orthographic, with
straight wheels. Millimetres, +Y upwards, -X forward.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import math
import os
os.environ['ATELIER_SERIES']='track'
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
import numpy as np
from PIL import Image
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from assembly import shared,specific,offset
from geometry import unit
from grid import GRID
from sculpt import part_mesh
from track_projection import side_lens,lens,steered

HERE=Path(__file__).parent
SIDE={a['id']:a for a in json.loads((HERE/'bahrain.json').read_text(encoding='utf8'))['studies']}
ANGLE={a['id']:a for a in json.loads((HERE/'oblique.json').read_text(encoding='utf8'))}
# Screen right, camera back, frame in mm, aspect ratio and point of interest.
PLATES={
    'plan':((-1,0,0),(0,1,0),5770,2.63,(-231,0,0)),
    'under':((-1,0,0),(0,-1,0),5770,2.63,(-231,0,0)),
    'front':((0,0,1),(-1,0,0),2190,1.68,(0,545,0)),
    'rear':((0,0,-1),(1,0,0),2190,1.68,(0,545,0)),
    'intake':((-.722,0,.692),(-.692,.128,-.722),1780,1.71,(-130,425,-405)),
    'floor':((-1,0,0),(0,.9,-.42),3780,1.82,(420,99,0)),
    'sole':((-1,0,0),(0,-1,-.16),3630,1.85,(420,105,0)),
    'plank':((-.913,0,.408),(-.408,-.65,-.913),586,1.76,(-1064,19,0)),
    'heel':((-.817,0,-.576),(.576,.44,-.817),855,1.65,(1215,126,-617)),
    'deck':((-.934,0,.356),(.356,.52,-.934),2820,1.94,(-90,395,-260)),
    'outlet':((0,0,-1),(1,.061,0),989,1.79,(1734,488,0)),
    'cowling':((-.744,0,-.668),(.668,.336,-.744),2480,1.96,(895,566,0)),
    'diffuser':((-.4,0,-.916),(.916,-.395,-.4),1980,1.78,(1590,254,0)),
    'suspension':((-.88,0,-.475),(-.475,.296,-.88),2410,1.8,(-1735,373,-58)),
    'frame':((-.882,0,-.472),(-.472,.465,-.882),5660,2.11,(-240,404,0))
}


def camera(c,view,width):
    if view=='survey':
        case=json.loads((HERE/'support_views.json').read_text(encoding='utf8'))
        row=next(g for g in case if g['id']==c.id)
        origin,frame,back,d,k,at=lens(row['lens'])
        f=width/row['frame'][0]
        return origin,frame,back,d,k*f,at*f,round(row['frame'][1]*f)
    if view=='side':
        item=SIDE[c.id]
        right_down,origin,back,k=side_lens(c,item)
        f=width/1200
        return np.zeros(3),right_down/k,back,0.,k*f,origin*f,round(item['frame'][1]*f)
    if view=='angle':
        origin,frame,back,d,k,at=lens(ANGLE[c.id]['lens'])
        f=width/768
        return origin,frame,back,d,k*f,at*f,round(width*9/16)
    right,back,span,aspect,target=PLATES[view]
    right,back=unit(np.array(right,float)),unit(np.array(back,float))
    down=unit(np.cross(right,back))
    h=round(width/aspect)
    return np.array(target),np.stack([np.cross(back,down),down]),back,0.,width/span,np.array([width,h])*.5,h


def model(c,parts,turn=False,bare=False):
    verts,faces,norms=[],[],[]
    count=0
    for p,(v,t) in parts:
        if bare=='floor' and p.group!=7:continue
        if bare=='shell' and p.group not in (3,4,5):continue
        if bare and p.group>=8:continue
        pos=v[:,:3].copy()
        pos[:,0]+=offset(c,p.group)
        n=v[:,3:6]
        if turn and p.group in (8,9):
            pivot,r,_=steered(c,-1 if p.group==8 else 1)
            pos=(pos-pivot)@r.T+pivot
            n=n@r.T
        verts.append(pos)
        faces.append(t+count)
        norms.append(n)
        count+=len(pos)
    v=np.concatenate(verts).astype('f')
    n=np.concatenate(norms).astype('f')
    t=np.concatenate(faces).astype('i')
    scene=EmbreeScene()
    obj=TriangleMesh(scene,v,t)
    return scene,t,n,v,obj


def shadow(scene,points,n,key,view,samples,rng):
    # Cosine-weighted hemispheres, short and long contact occlusion.
    axis=np.zeros_like(n)
    axis[:,1]=1
    axis[np.abs(n[:,1])>.92]=(1,0,0)
    tan=unit(np.cross(n,axis))
    bit=np.cross(n,tan)
    start=(points+n*.24).astype('f')
    ao=np.zeros(len(n),'f')
    direct=ao.copy()
    rotation=rng.random((len(n),1),dtype=np.float32)*math.tau
    half=max(3,samples//3)
    for i in range(samples):
        r=math.sqrt((i+.5)/samples)
        phi=rotation+i*2.39996323
        disc=tan*np.cos(phi)+bit*np.sin(phi)
        d=n*math.sqrt(1-r*r)+r*disc
        distance=scene.run(start,d.astype('f'),query='DISTANCE')
        ao+=.52*np.clip(1-distance/86,0,1)+.48*np.clip(1-distance/595,0,1)
        if i<half:
            l=unit(key+disc*(.59*r))
            dist=scene.run(start,l.astype('f'),query='DISTANCE')
            direct+=np.maximum(0.,np.sum(n*l,axis=1))*(dist>3800.)
    openness=np.maximum(0.,1.-ao/samples)
    edge=1.-np.clip(np.sum(n*view,axis=1),0,1)
    spec=np.maximum(0.,np.sum(n*unit(key+view),axis=1))**32
    return .011+(.263+.081*edge+.16*spec)*openness**1.7+.472*direct/half


def trace(c,view,m,width,samples):
    scene,t,n,_,_=m
    target,frame,back,d,k,origin,h=camera(c,view,width)
    rng=np.random.default_rng(2145)
    key=unit((back*.55-.51*frame[0]-.99*frame[1]).astype('f'))
    result=np.empty((h,width,3),'uint8')
    # Independent scan strips limit working memory even for large exports.
    rows=max(1,162000//width)
    for y0 in range(0,h,rows):
        y1=min(h,y0+rows)
        y,x=np.mgrid[y0:y1,:width]
        uv=(np.column_stack((x.ravel(),y.ravel()))+.5-origin)@(frame/k)
        if d:
            rays=np.broadcast_to(target+d*back,uv.shape).astype('f')
            dirs=unit(uv-d*back).astype('f')
        else:
            rays=(target+uv+back*5500).astype('f')
            dirs=np.broadcast_to(-back,uv.shape).astype('f')
        hit=scene.run(rays,dirs,output=1)
        mask=hit['primID']!=-1
        rgb=np.empty((len(mask),3),'uint8')
        rgb[:]=(224,228,231)
        if mask.any():
            tri=t[hit['primID'][mask]]
            a,b=hit['u'][mask,None],hit['v'][mask,None]
            normal=unit(n[tri[:,0]]*(1.-a-b)+n[tri[:,1]]*a+n[tri[:,2]]*b)
            eye=-dirs[mask]
            normal[np.sum(normal*eye,axis=1)<0]*=-1
            points=rays[mask]-eye*hit['tfar'][mask,None]
            tone=shadow(scene,points,normal,key,eye,samples,rng)
            rgb[mask]=np.clip(tone[:,None]**.464*[247.,245.,241.],0,255).astype('uint8')
        result[y0:y1]=rgb.reshape(y1-y0,width,3)
    return Image.fromarray(result)


def sha(path):
    with path.open('rb') as stream:
        digest=sha256()
        for block in iter(lambda:stream.read(1048576),b''):
            digest.update(block)
        return digest.hexdigest()


def binding(c,parts,view,args,step):
    """Hash the actual installed surfaces and camera, not just a revision name."""
    at=sha256()
    for part,(vertices,triangles) in parts:
        at.update(bytes([part.group]))
        at.update(part.name.encode())
        for array in (vertices,triangles):
            at.update(np.ascontiguousarray(array).tobytes())
    for field in camera(c,view,args.width):
        at.update(np.asarray(field,dtype='<f8').tobytes())
    return dict(code=c.code,view=view,geometryAndLens=at.hexdigest(),width=args.width,
                samples=args.samples,step=step,renderer=sha(Path(__file__)),
                projection=sha(HERE/'track_projection.py'))


def main():
    parser=ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--cars',nargs='+')
    parser.add_argument('--views',nargs='+',default=['side','angle','under','frame'],
                        choices=['side','angle','survey',*PLATES])
    parser.add_argument('--width',type=int,default=1600)
    parser.add_argument('--samples',type=int,default=16)
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--bind',type=Path,help='Track root. Bind each finished plate to its STEP and lens')
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    report=None
    records={}
    if args.bind:
        report=args.bind/'Checks/Clay.json'
        report.parent.mkdir(parents=True,exist_ok=True)
        if report.is_file():
            records=json.loads(report.read_bytes())
    common=[(p,part_mesh(p)) for p in shared()]
    for c in GRID:
        name=c.code.replace(' ','-')
        if args.cars and c.id not in args.cars and name not in args.cars:continue
        parts=common+[(p,part_mesh(p)) for p in specific(c)]
        step=sha(args.bind/'STEP'/(name+'.step')) if args.bind else None
        last=None
        scene=None
        for view in args.views:
            file=args.output/(name+'-'+view+'.png')
            key=binding(c,parts,view,args,step) if report else None
            if args.resume and file.is_file():
                if not report:continue
                previous=records.get(file.name,{})
                if previous.get('source')==key and previous.get('image')==sha(file):
                    continue
            mask='floor' if view in ('floor','sole','plank','heel') else view in ('frame','suspension','intake','diffuser')
            if view in ('outlet','cowling'):mask='shell'
            mode=view=='angle',mask
            if last!=mode:
                scene=None
                scene=model(c,parts,*mode)
                last=mode
            image=trace(c,view,scene,args.width,args.samples)
            image.save(file,compress_level=5)
            if report:
                with Image.open(file) as check:check.verify()
                records[file.name]=dict(source=key,image=sha(file),size=list(image.size))
                pending=report.with_suffix('.tmp')
                pending.write_text(json.dumps(records,sort_keys=True,separators=(',',':'))+'\n',encoding='utf8')
                pending.replace(report)
            print('Clay',name,view,image.size,flush=True)


if __name__=='__main__':
    main()
