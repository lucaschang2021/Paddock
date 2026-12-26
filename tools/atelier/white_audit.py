"""Reproducible parallel-projection industrial clay, striped reflection and wire tests.

No photograph is baked into a diagnostic. World units are mm with Y up.
Use the unquantised assembly that also feeds the STEP and Blender builds.
Surface samples, exposure, occlusion sequence and crop are locked per view.
"""
import os
os.environ['ATELIER_SERIES']='track'
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from argparse import ArgumentParser
import math

import numpy as np
from PIL import Image,ImageDraw,ImageFont
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from assembly import specific,shared,offset
from grid import GRID
from sculpt import part_mesh
from geometry import unit
from track_clay import shadow

# View axis, centre, field width (mm), aspect. Positive Y up in the model.
PLATES={
    'side':((0,0,-1),(-252,527,0),5770,4.04),
    'front':((-1,0,0),(0,544,0),2210,1.62),
    'top':((0,1,0),(-252,0,0),5770,2.56),
    'fore45':((-1,.394,-1),(-257,407,0),5190,2.03),
    'rear45':((1,.434,-1),(-218,469,0),5080,2.05),
    'nose':((-.855,.371,-.934),(-2473,274,-124),1260,1.78),
    'link':((-.64,.455,-.858),(-1570,348,-427),1180,1.69),
    'inlet':((-.622,.267,-.985),(-304,424,-359),1640,1.77),
    'cockpit':((-.671,.715,-.776),(-275,649,-58),1470,1.81),
    'cowl':((.359,.493,-1),(757,681,-154),1890,1.84),
    'hinge':((.774,.318,-1.),(2057,682,-89),1475,1.8),
    'exit':((1,-.137,-.351),(1714,261,0),1640,1.82),
    'edge':((.212,-.117,-1.),(661,183,-575),1820,1.83),
    'hub':((-.244,.094,-1.),(-1645,354,-896),777,1.336),
    'joint':((-.18,.985,-.51),(-1808,493,-21),905,1.78),
    'caliper':((.413,.237,-1.),(-1566,364,-776),546,1.56),
    'roll':((-.989,.401,-.534),(204,974,-8),628,1.82),
    'beacon':((1,.114,-.244),(2166,346,-26),686,1.58),
    'waist':((.239,.26,-1.),(528,442,-523),1710,1.82),
    'drive':((.625,.973,-.341),(2066,823,-32),1120,1.69),
}
OVERVIEWS=tuple(PLATES)[:5]
CUT={'Slick','Tyre sidewall rib','Rim barrel','Rim bright lip','Rim seat','Rim well',
     'Bead register','Pressure sensor','Rim rib','Rim shoulder','Magnesium web','Aero disc',
     'Disc mounting washer','Disc fastener','Fastener hex'}
PALETTE=np.array([[238,238,234],[65,69,75],[35,37,41],[157,157,154]],'f')


def finish(p):
    name=p.name.lower()
    if 'slick' in name or 'tyre' in name and 'board' not in name:return 2
    if p.material in (6,7,24,25) or any(k in name for k in (
            'screw','locknut','retainer','bolt','pivot ring','caliper','clamp','clevis','bezel','washer')):
        return 3
    if p.group>=8 or p.group in (6,7) or p.material in (0,8,11,17,19,23) or any(
            k in name for k in ('endplate','wishbone','separator','linkage','exhaust','bracket',
                                'actuator','underplane','pylon','duct','leading edge vane','hinge')):
        return 1
    return 0


def assembly(car, *, parts=None):
    if parts is None:
        parts=shared()+specific(car)
    xyz,norm,colors,index,ids=[],[],[],[],[]
    total=0
    stats=[]
    digest=sha256()
    for i,p in enumerate(parts):
        v,f=part_mesh(p)
        q=v[:,:3].astype('f')
        q[:,0]+=offset(car,p.group)
        xyz.append(q)
        n=v[:,3:6].astype('f')
        norm.append(n)
        index.append(f.astype('i')+total)
        ids.append(np.full(len(f),i,'i'))
        total+=len(q)
        materials=np.full(len(f),finish(p),'B')
        materials[np.isin(v[f[:,0],6]%32,[4,8])]=1
        colors.append(materials)
        for item in (q,n,index[-1],materials):
            digest.update(item.tobytes())
        a,b,c=q[f].transpose(1,0,2)
        cross=np.cross(b-a,c-a)
        area=np.linalg.norm(cross,axis=1)
        cosine=(cross*n[f].mean(1)).sum(1)
        stats.append((p.name,p.group,len(f),q.min(0),q.max(0),
                      int((area<1.e-7).sum()),int((cosine<-.15*area).sum())))
    return (parts,np.concatenate(xyz),np.concatenate(norm),np.concatenate(index),
            np.concatenate(colors),np.concatenate(ids),stats,digest.hexdigest())


def geo_record(car,m):
    parts,v,n,f,paint,ids,st,g=m
    lo,hi=v.min(0),v.max(0)
    def bounds(filter_func):
        rows=[s for s,p in zip(st,parts) if filter_func(p)]
        if not rows:return []
        return np.round([np.min([s[3] for s in rows],axis=0),
                         np.max([s[4] for s in rows],axis=0)],4).astype(float).tolist()
    def nonzero(idx):
        d=Counter()
        for row in st:d[row[0]]+=row[idx]
        return {k:v for k,v in d.most_common() if v}
    tyre=[bounds(lambda p:p.name=='Slick' and p.group==k) for k in range(8,12)]
    counts=Counter(p.name for p in parts)
    return dict(team=car.id,code=car.code,meshHash=g,parts=len(parts),faces=len(f),
                minMM=lo.tolist(),maxMM=hi.tolist(),widthMM=float(hi[2]-lo[2]),
                widthPart=st[max(range(len(st)),key=lambda i:st[i][4][2])][0],
                wheelbaseMM=car.wheelbase,tyreBoundsMM=tyre,
                floorMM=bounds(lambda p:p.name=='Carbon floor'),
                wingMM=bounds(lambda p:p.group==1),
                byName=counts,nearZeroArea=nonzero(5),opposedNormals=nonzero(6),
                finite=bool(np.isfinite(v).all() and np.isfinite(n).all()))


def make_scene(m,cut):
    parts,v,n,f,paint,ids,_,_=m
    if cut:
        keep=np.array([p.group!=8 or (cut==2 and ('aliper' in p.name or p.name.startswith(('Brake hose','Bleed','Piston ','Titanium cross')))) or p.name in ('Brake caliper','Upright','Brake shroud',
                      'Rotor cooling vane','Rotor outboard face','Rotor inboard face','Drum vane flange',
                      'Front drum vane','Front drum step','Drum vane bridge') for p in parts])[ids]
        f,paint=f[keep],paint[keep]
    scene=EmbreeScene()
    holder=TriangleMesh(scene,v,f)
    return scene,holder,v,n,f,paint


def camera(view,w):
    axis,focus,span,asp=PLATES[view]
    b=unit(np.asarray(axis,'f'))
    u=unit(np.cross([0,1,0],b)) if view!='top' else np.array([-1.,0.,0.])
    down=unit(np.cross(u,b))
    return np.asarray(focus,'f'),u.astype('f'),down.astype('f'),b,round(w/asp),span/w


def draw(m,view,w,samples,full):
    scene,holder,v,n,f,colors=m
    target,u,down,b,h,step=camera(view,w)
    sun=unit(b*.73-.64*u-1.4*down)
    rng=np.random.default_rng(20261220)
    keys=('clay','zebra','wire') if full else ('clay',)
    out={k:np.empty((h,w,3),'uint8') for k in keys}
    for y0 in range(0,h,76):
        y1=min(h,y0+76)
        y,x=np.mgrid[y0:y1,:w].reshape(2,-1)
        rays=(target+((x+.5-w/2)*step)[:,None]*u+((y+.5-h/2)*step)[:,None]*down+b*6200.).astype('f')
        hit=scene.run(rays,np.broadcast_to(-b,rays.shape).copy(),output=1)
        ix=hit['primID']
        mask=ix>=0
        rows=np.empty_like(rays)
        rows[:]=[198,201,205]
        rows-=((y/h-.5)*14.)[:,None]
        if mask.any():
            j=ix[mask]
            tri=f[j]
            a,d=hit['u'][mask,None],hit['v'][mask,None]
            bary=np.concatenate((1.-a-d,a,d),axis=1)
            normal=unit(np.einsum('ij,ijk->ik',bary,n[tri]))
            eye=(normal*b).sum(1)
            normal[eye<0]*=-1.
            pp=rays[mask]-hit['tfar'][mask,None]*b
            tone=shadow(scene,pp,normal,sun,b,samples,rng)
            base=PALETTE[colors[j]]
            grazing=(1.-np.abs(eye))**3
            rows[mask]=base*(.95*np.sqrt(np.maximum(tone,0.))+.084)[:,None]+13.*grazing[:,None]
        out['clay'][y0:y1]=np.clip(rows,0,255).astype('uint8').reshape(y1-y0,w,3)
        if not full:continue
        rows[:]=[73,77,82]
        if mask.any():
            # Reflection vector, not object-space stripes. Bent bands
            # reveal even gentle normal discontinuities at a section join.
            r=2.*np.abs(eye)[:,None]*normal-b
            band=(r*(.971*u-.239*down)).sum(1)
            zebra=np.clip(.5+np.sin(35.*band+1.7)*4.1,0.,1.)
            rows[mask]=[16,20,24]+(zebra*(.68+.32*tone))[:,None]*[234,232,228]
        out['zebra'][y0:y1]=np.clip(rows,0,255).astype('uint8').reshape(y1-y0,w,3)
        rows[:]=[27,32,38]
        if mask.any():
            # Barycentric distance to each real projected triangle edge.
            q=v[tri]
            edges=np.roll(q,-1,axis=1)-np.roll(q,1,axis=1)
            edge=np.sqrt((edges@u)**2+(edges@down)**2)
            proj=np.abs((np.cross(edges[:,1],edges[:,2])*b).sum(1))
            dist=np.min(bary*proj[:,None]/np.maximum(1.e-6,edge),axis=1)/step
            density=np.clip((.59-dist)*1.7,0,1)
            rows[mask]=[34,43,53]+(tone*.176+density*.74)[:,None]*[166,195,208]
        out['wire'][y0:y1]=np.clip(rows,0,255).astype('uint8').reshape(y1-y0,w,3)
    return {k:Image.fromarray(img) for k,img in out.items()}


def deliver(dest,code,view,plates,before):
    for style,img in plates.items():
        name=f'{code}-{view}-{style}.webp'
        path=dest/name
        img.save(path,quality=95,method=3)
        if before and style!='wire':
            with Image.open(before/name) as old:
                if old.size!=img.size:raise ValueError('Unmatched comparison frame')
                cmp=Image.new('RGB',(old.width*2+5,old.height+34),(27,30,34))
                d=ImageDraw.Draw(cmp)
                font=ImageFont.truetype('segoeuib.ttf',16)
                for i,panel in enumerate((old,img)):
                    x=i*(old.width+5)
                    label=('BEFORE','AFTER')[i]
                    d.text((x+14,6),f'{label}    /    {code}    {view.upper()}    {style.upper()}',font=font,fill='#f2f2ee')
                    cmp.paste(panel,(x,34))
                cmp.save(dest.parent/'compare'/name,quality=92,method=2)


def run():
    cli=ArgumentParser()
    cli.add_argument('root',type=Path)
    cli.add_argument('stage',choices=['before','after'])
    cli.add_argument('--cars',nargs='+')
    cli.add_argument('--views',nargs='+',choices=list(PLATES))
    cli.add_argument('--width',type=int,default=1400)
    cli.add_argument('--samples',type=int,default=8)
    cli.add_argument('--metrics',action='store_true')
    cli.add_argument('--resume',action='store_true')
    args=cli.parse_args()
    dest=args.root/args.stage
    before=args.root/'before' if args.stage=='after' else None
    for c in GRID:
        code=c.code.replace(' ','-')
        if args.cars and code not in args.cars:continue
        m=assembly(c)
        data=geo_record(c,m)
        report=dest/(code+'.json')
        old=json.loads(report.read_bytes()) if report.exists() else {}
        if not before and old and old['meshHash']!=m[-1]:
            raise ValueError('Frozen assembly hash differs for '+code)
        data['views']=old.get('views',{})
        print(code,data['parts'],round(data['widthMM'],4),'mm',data['widthPart'],
              'opposed',sum(data['opposedNormals'].values()),flush=True)
        report.write_text(json.dumps(data,indent=2)+'\n')
        if args.metrics:continue
        base=make_scene(m,False)
        for view in (args.views or PLATES):
            w=round(args.width*1.24) if view in ('top','side') else args.width
            want=view not in OVERVIEWS or view=='fore45'
            settings=dict(width=w,samples=args.samples,pose=PLATES[view],modes=3 if want else 1)
            identity=sha256(json.dumps(settings,sort_keys=True).encode()).hexdigest()
            key=dict(cameraAndLight=identity,geometry=m[-1])
            if before:
                b=json.loads((before/(code+'.json')).read_bytes())['views'][view]
                if b['cameraAndLight']!=identity:raise ValueError('Change of lens, light or crop')
            paths=[dest/f'{code}-{view}-{k}.webp' for k in (('clay','wire','zebra') if want else ('clay',))]
            if args.resume and data['views'].get(view)==key and all(p.is_file() for p in paths):continue
            result=draw(make_scene(m,2 if view=='caliper' else 1) if view in ('link','caliper') else base,view,w,args.samples,want)
            deliver(dest,code,view,result,before)
            data['views'][view]=key
            report.write_text(json.dumps(data,indent=2)+'\n')
            print(code,view,flush=True)
        del base,m


if __name__=='__main__':
    run()
