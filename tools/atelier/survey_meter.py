"""Calibrate an auxiliary real camera using car-specific surface visibility.

The optional local fit needs a registered support photograph. Save only
illumination ratios in track_daylight. No images, lookup textures, or masks
from photographs are needed by any production render.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion,distance_transform_edt,gaussian_filter
from scipy.optimize import least_squares

from grid import GRID
from profile_solver import display,LUMA
from track_glb_check import decode
from track_projection import lens

HERE=Path(__file__).resolve().parent
BANDS=('paint','wings','tyres','structure','road')
LEVELS=np.array([.12,.42,.69,.88,.97])
WEIGHTS=np.outer([1.26,.76,.94,.76,.47],[.48,.98,1.06,.84,.39])


def masks(car,blob,w,h):
    row=next(r for r in json.loads((HERE/'support_views.json').read_bytes()) if r['id']==car.id)
    target,frame,back,d,k,origin=lens(row['lens'])
    scale=w/row['frame'][0]
    if abs(h-scale*row['frame'][1])>1:raise ValueError('Support view aspect')
    doc,views=decode(blob)
    def data(index):
        a=doc['accessors'][index]
        dtype={5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
        return np.frombuffer(views[a['bufferView']],dtype=dtype).reshape(-1,3)
    vertices=[]
    faces=[]
    labels=[]
    index=0
    if any(set(n)-{'name','mesh'} for n in doc['nodes']):raise ValueError('Bake transforms first')
    for mesh in doc['meshes']:
        for prim in mesh['primitives']:
            v=data(prim['attributes']['POSITION'])*1000.
            f=data(prim['indices']).astype('i')
            group=prim['material']
            if group==4:key=1 if 'wing' in mesh['name'].lower() else 0
            elif group in (1,15):key=2
            else:key=3
            vertices.append(v)
            faces.append(f+index)
            labels.extend([key]*len(f))
            index+=len(v)
    scene=EmbreeScene()
    geom=TriangleMesh(scene,np.concatenate(vertices),np.concatenate(faces))
    y,x=np.mgrid[:h,:w]
    uv=(np.column_stack((x.ravel(),y.ravel()))+.5-origin*scale)@(frame/(k*scale))
    dirs=uv-d*back
    dirs/=np.linalg.norm(dirs,axis=1,keepdims=True)
    src=np.broadcast_to(target+d*back,dirs.shape).astype('f')
    prim=scene.run(src,dirs.astype('f'))
    hit=np.where(prim>=0,np.asarray(labels,dtype='i1')[prim],4).reshape(h,w)
    del geom
    # Mask the crossing cars, pit lane signs and most of the smoke in the
    # reference. Keep only samples that are reasonably far from boundaries.
    allow=np.ones_like(hit,dtype=bool)
    if car.id=='mclaren':allow&=(x>w*.46)|(y<h*.38)
    if car.id=='mercedes':allow&=(x<w*.558)|(y<h*.28)|(y>h*.68)
    table={}
    for code,name in enumerate(BANDS):
        mask=hit==code
        if code==4:
            mask&=(distance_transform_edt(mask)>w*.064)&(y>h*.34)
        else:
            core=binary_erosion(mask,iterations=2 if code in (0,2) else 1)
            if (core&allow).sum()>550:mask=core
        table[name]=np.flatnonzero(allow&mask)
        if len(table[name])<80:raise ValueError((car.code,name,'insufficient samples'))
    return table


def levels(file,size,bands):
    with Image.open(file) as im:
        value=(np.asarray(im.convert('RGB').resize(size,Image.Resampling.LANCZOS))@LUMA).ravel()
    return np.array([np.quantile(value[ids],LEVELS) for ids in bands.values()])


def error(row,reference):
    diff=abs(row-reference)
    return dict(median=float(np.round(np.median(diff[:4]),2)),
                weighted=float(np.round(np.average(diff,weights=WEIGHTS),2)),
                perBand=dict(zip(BANDS,np.round(diff.mean(axis=1),2).tolist())))


def fit(frame,car,photo,model):
    import OpenEXR
    info=json.loads(frame.with_suffix('.json').read_bytes())
    if info['code']!=car.code.replace(' ','-') or info['view']!='survey':
        raise ValueError('Wrong chassis or camera')
    blob=model.read_bytes()
    if sha256(blob).hexdigest()!=info['model']:raise ValueError('Changed car')
    if info['look']!='AgX - Medium High Contrast':raise ValueError('Display transform')
    w,h=info['width'],info['height']
    patches=masks(car,blob,w,h)
    wanted=levels(photo,(w,h),patches)
    rng=np.random.default_rng(3612)
    selected=[rng.choice(ix,4500,replace=False) if len(ix)>4500 else ix for ix in patches.values()]
    index=np.concatenate(selected)
    cuts=np.cumsum([0]+list(map(len,selected)))
    groups=info['groups']
    if set(groups)-{'Test day','Open sky','Pit roof'}:raise ValueError(groups)
    with OpenEXR.File(str(frame)) as exr:
        channels={n:ch for i in range(len(exr.parts)) for n,ch in exr.channels(i).items()}
        def linear(tag):
            key=next(k for k in channels if k==tag or k.endswith('.'+tag))
            data=channels[key].pixels[:,:,:3]
            if data.shape!=(h,w,3):raise ValueError(key)
            rgb=gaussian_filter(np.maximum(data,0.),(.72,.72,0))
            return rgb.reshape(-1,3)[index].astype(float)*2.**info['ev']
        direct=linear('Combined_'+groups['Test day']['id'])
        world=linear('Combined_World')
        fill=sum(linear('Combined_'+g['id']) for name,g in groups.items() if name!='Test day')
        sources=np.stack([direct,world,fill],axis=2)
        emissive=np.maximum(0.,linear('Combined')-sources.sum(axis=2))
    def evaluate(q):
        gain=np.exp2(q)
        rgb=gain[0]*(sources@gain[1:]+emissive)
        value,deriv=display(rgb)
        slope=np.column_stack(((rgb*deriv).sum(axis=1),
                               np.einsum('ij,ijk->ik',deriv,sources)*gain[1:]*gain[0]))*np.log(2.)
        vals=[]
        jac=[]
        for a,b in zip(cuts,cuts[1:]):
            rank=np.argsort(value[a:b])+a
            delta=max(1,round(.012*(b-a)))
            ids=np.clip(np.rint(LEVELS*(b-a-1)).astype(int)[:,None]+
                        np.arange(-delta,delta+1),0,b-a-1)
            vals.append(value[rank[ids]].mean(axis=1))
            jac.append(slope[rank[ids]].mean(axis=1))
        return np.array(vals),np.array(jac)
    penalty=np.array([3.2,9.,7.8,6.6])
    def residual(q):
        values,_=evaluate(q)
        return np.r_[((values-wanted)*WEIGHTS).ravel(),penalty*q]
    def jacobian(q):
        _,jac=evaluate(q)
        return np.vstack(((jac*WEIGHTS[:,:,None]).reshape(-1,4),np.diag(penalty)))
    result=least_squares(residual,np.array([1.48,0.,0.,0.]),jac=jacobian,loss='soft_l1',f_scale=14.,
                         max_nfev=43,bounds=([-1.05,-1.65,-1.26,-1.8],[2.85,1.06,1.65,2.18]))
    q=result.x
    base,_=evaluate(np.zeros(4))
    trial,_=evaluate(q)
    return dict(code=info['code'],model=info['model'],lights=info['samples'],team=car.id,
                camera=[round(float(q[0]),4),*np.round(np.exp2(q[1:]),4).tolist()],
                origin=error(base,wanted),proposal=error(trial,wanted),
                target=np.round(wanted,1).tolist(),computed=np.round(trial,1).tolist())


if __name__=='__main__':
    p=ArgumentParser()
    p.add_argument('frame',type=Path)
    p.add_argument('photo',type=Path)
    p.add_argument('model',type=Path)
    p.add_argument('result',type=Path)
    args=p.parse_args()
    c=next(c for c in GRID if c.code.replace(' ','-')==args.model.stem)
    result=fit(args.frame,c,args.photo,args.model)
    args.result.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(result['team'],result['origin']['weighted'],result['proposal']['weighted'],result['camera'])
