"""R26 independent checks on a rear three-quarter exposure and side elevation.

Reproject the same remounted paint UVs on both physical surfaces. Ray/triangle depth
and barycentric weights are perspective correct. Only wheel measurements enter
the rear camera, independently of the flank design. No source imagery embedded.
"""
from hashlib import sha256
import argparse
import json
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.optimize import least_squares

from grid import GRID
from oblique import calibration_axles,extents
from track_glb_check import decode
from track_projection import lens,project
from track_r26_kit import data as kit_positions,transfer


PHOTO='gp-audi-6.webp'
LINK=('https://media.formula1.com/image/upload/t_16by9South/c_fit,w_3200,h_1800/'
      'q_auto/v1740000001/trackside-images/2026/Formula_1_Testing_in_Bahrain___Day_3/2262603158.webp')
PHOTO_ID='7ddd6170ac4ad5f697504dd3b1eabae7591aa6bdd02914225e424b909fe00e52'
CAR=next(c for c in GRID if c.id=='audi')
ROWS=np.array([1198,1232,1273,1286,1298,1308,1332,1350,1370,1399,1429,1455,1474])
SCALE=768/3200


def solve(seed):
    hulls=calibration_axles(CAR)
    hubs=np.array([[CAR.front,353.,-930.],[1745.,355.,-932.]])
    # Original wheel readings taken on a 1010 px crop of the rear photograph.
    shift=np.array([242.,841.])
    def absolute(x):
        return (np.asarray(x)*2706/1010+np.tile(shift,len(x)//2))*SCALE
    seen=np.array([absolute([901.5,188.]),absolute([361.,223.])])
    model=np.array([absolute([810,114,954,263]),absolute([246,141,429,306]),
                    absolute([34,137,np.nan,288])])
    def errors(t):
        delta=extents(t,hulls)[[0,2,3]]-model
        return delta[np.isfinite(delta)],(project(t,hubs)-seen).ravel()
    def objective(t):
        tyre,axle=errors(t)
        prior=np.r_[t[:3]-seed[:3],np.log(t[3]/seed[3])]
        return np.r_[tyre/(1.57*1.2),axle/(.653*1.2),prior/[2.5,2.35,1.62,.292]]
    pose=least_squares(objective,np.r_[seed,.138,387.,323.],loss='soft_l1',f_scale=2.1,
                       bounds=([102,-16,-40,4,.01,-500,-500],[174,45,40,265,1.,1200,1000]))
    if not pose.success:raise ValueError('Rear pose')
    tyre,axle=errors(pose.x)
    return pose.x,[round(float(np.mean(abs(e))),4) for e in (tyre,axle)]


def charts(file):
    data,raw=decode(file.read_bytes())
    def array(idx):
        a=data['accessors'][idx]
        dtype={5125:np.uint32,5123:np.uint16,5126:np.float32}[a['componentType']]
        components={'VEC3':3,'VEC2':2,'SCALAR':1}[a['type']]
        return np.frombuffer(raw[a['bufferView']],dtype=dtype,count=a['count']*components).reshape(-1,components)
    slot=next(i for i,s in enumerate(data['materials']) if s['name']=='Livery.circuit')
    idx=data['materials'][slot]['pbrMetallicRoughness']['baseColorTexture']['index']
    img=data['images'][data['textures'][idx]['source']]
    with Image.open(BytesIO(raw[img['bufferView']])) as im:
        pixels=np.asarray(im.convert('RGB'))
    table=kit_positions(CAR,-1)[0]
    batches=[]
    for group in (3,5):
        primitive=next(p for p in data['meshes'][group]['primitives'] if p['material']==slot)
        a=primitive['attributes']
        front=array(a['POSITION'])
        f=array(primitive['indices']).reshape(-1,3)
        uv=array(a['TEXCOORD_0'])
        v=front[:,[0,2,1]].copy()
        n=array(a['NORMAL'])[:,[0,2,1]].copy()
        v[:,1]*=-1
        n[:,1]*=-1
        updated=v.copy()
        if group==3:
            updated_uv=transfer(v,uv)
            def areas(points):
                tri=points[f].astype(float)
                return np.linalg.det(tri[:,1:]-tri[:,:1])
            original,rebased=areas(uv),areas(updated_uv)
            mask=np.abs(original)>1.e-10
            assert np.all(original*rebased>=0) and min(rebased[mask]/original[mask])>.55
            uv=updated_uv
            for i,row in enumerate(v):
                poses=table.get(row.tobytes())
                if not poses:continue
                score,j=max((n[i]@u,j) for j,(u,_) in enumerate(poses))
                if score>.999:updated[i]=poses[j][1][:3]
        def mm(arr):return (arr[:,[0,2,1]]*[1000,1000,-1000])[f]
        batches.append((mm(v),mm(updated),uv[f]))
    return [np.concatenate(arr) for arr in zip(*batches)],pixels


def red_ink(rgb):
    # Oblique highlights can disappear into red. Apply exactly the same
    # threshold in the raw atlas and in the captured sRGB reference.
    return rgb[...,0].astype(float)>rgb[...,1]*1.6+36.


def scan(camera,pt,uv,pixels):
    ctr,_,back,d,_,_=lens(camera)
    xy=project(camera,pt.reshape(-1,3)).reshape(-1,3,2)/SCALE
    depth=d-(pt-ctr)@back
    bounds=np.column_stack((xy.min(1),xy.max(1)))
    start,end=1480,1751
    along=(bounds[:,0]<end)&(bounds[:,2]>start)
    found=[]
    for y in ROWS:
        drop=along&(bounds[:,1]<=y)&(bounds[:,3]>y)
        a,b,c=xy[drop].transpose(1,0,2)
        inv=np.array([a-c,b-c]).transpose(1,2,0)
        ok=abs(np.linalg.det(inv))>1e-9
        x=np.arange(start,end,.5)
        p=np.column_stack([x,np.full_like(x,y)])
        bc=np.einsum('ijk,imk->imj',np.linalg.inv(inv[ok]),p-c[ok,None])
        bc=np.concatenate([bc,1-bc.sum(2,keepdims=True)],2)
        weights=bc/depth[drop][ok,None,:]
        z=weights.sum(2)
        keep=(bc>=-1e-7).all(2)
        j=(keep*z).argmax(0)
        k=np.arange(len(x))
        w=weights[j,k]/z[j,k,None]
        st=np.sum(uv[drop][ok][j]*w[:,:,None],axis=1).clip(0,1)
        u,v=np.rint(st*(np.array(pixels.shape[1::-1])-1)).astype(int).T
        red=red_ink(pixels[v,u,:3])&keep.any(0)
        if not np.any(red):raise ValueError(f'No red ink at {y}')
        found.append(x[red].max())
    return np.array(found)


def result(root,ref):
    image=ref/PHOTO
    assert sha256(image.read_bytes()).hexdigest()==PHOTO_ID
    with Image.open(image) as im:
        assert im.size==(3200,1800)
        rows=np.asarray(im.convert('RGB'))[ROWS,1520:1751]
        observed=np.array([1520+np.flatnonzero(r)[-1] for r in red_ink(rows)])
    kit=root/'Checks/R26-Bahrain.json'
    glb=root/'GLB/R26.glb'
    assert sha256(glb.read_bytes()).hexdigest()==json.loads(kit.read_bytes())['modelGLB']
    parts,pixels=charts(glb)
    case=[]
    for seed in ([134.,5.,1.,31.],[131.,5.,1.,31.],[137.,5.,1.,31.],
                 [134.,3.,1.,31.],[134.,7.,1.,31.],[134.,5.,1.,23.],[134.,5.,1.,41.]):
        camera,fit=solve(np.array(seed))
        before,after=[scan(camera,pt,parts[2],pixels) for pt in parts[:2]]
        error=np.abs(np.column_stack([before,after])-observed[:,None])*SCALE
        assert max(fit)<2.5
        case.append(dict(seed=seed,camera=camera.round(8).tolist(),fit=fit,
                         before=before.tolist(),after=after.tolist(),
                         mae768=error.mean(0).round(4).tolist(),
                         topMAE=error[:4].mean(0).round(4).tolist(),
                         sideMAE=error[4:].mean(0).round(4).tolist()))
    profile=ref/'test-2.jpg'
    side=json.loads((Path(__file__).resolve().parents[2]/'assets_ref/index.json').read_bytes())['teams']['audi']['profile']
    assert sha256(profile.read_bytes()).hexdigest()==side['sha256']
    with Image.open(profile) as im:
        lines=np.asarray(im.convert('RGB'))[[1165,1180,1190,1195],390:489]
        xx=np.array([390+np.flatnonzero(r)[-1] for r in red_ink(lines)])
    # Long-lens side estimate. Neither camber nor perspective is removed.
    hub=[190.5,858.4]
    station=1745.-(xx-hub[0])*CAR.wheelbase/(hub[1]-hub[0])
    return dict(check=sha256(Path(__file__).read_bytes()).hexdigest(),
                side=dict(profile=side['sha256'],hubs=hub,split=xx.tolist(),approxX=station.round(1).tolist()),
                source=LINK,photo=PHOTO_ID,kit=sha256(kit.read_bytes()).hexdigest(),
                rows=ROWS.tolist(),pixels=observed.tolist(),poses=case)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('track',type=Path)
    ap.add_argument('reference',type=Path)
    ap.add_argument('--write',action='store_true')
    args=ap.parse_args()
    r=result(args.track,args.reference)
    proof=args.track/'Checks/R26-Rear.json'
    if args.write:
        temp=proof.with_suffix('.pending')
        temp.write_text(json.dumps(r,separators=(',',':'),allow_nan=False)+'\n',encoding='utf8')
        temp.replace(proof)
    else:assert json.loads(proof.read_bytes())==r
    print('R26',r['side']['approxX'],r['poses'][0]['mae768'],[p['sideMAE'] for p in r['poses']])
