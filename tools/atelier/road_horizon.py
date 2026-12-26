"""Locate the overhead bounce from the primary lens and actual GLB normals.

No render input comes from a photograph. Reproject the steered assembly, find
the exposed upper nose and follow its reflected rays past the cockpit. An
optional overhead emitter models the luminous opening between buildings.
"""
from hashlib import sha256
import json
from pathlib import Path

from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import numpy as np
from scipy.ndimage import binary_erosion

from grid import GRID
from track_glb_check import decode
from track_projection import lens,steered

def sample(car,blob,size=(768,432)):
    w,h=size
    assert w*9==h*16
    case=next(r for r in json.loads(Path(__file__).with_name('oblique.json').read_bytes())
              if r['id']==car.id)
    target,frame,back,d,k,origin=lens(case['lens'])
    doc,views=decode(blob)
    assert doc['asset']['extras']['code']==car.code
    def data(index):
        a=doc['accessors'][index]
        dtype={5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
        return np.frombuffer(views[a['bufferView']],dtype=dtype).reshape(-1,3)

    pos=[];normals=[];faces=[];labels=[];index=0
    for m,mesh in enumerate(doc['meshes']):
        for prim in mesh['primitives']:
            xyz=data(prim['attributes']['POSITION'])*1000.
            nrm=data(prim['attributes']['NORMAL'])
            face=data(prim['indices']).astype('i')
            mat=prim['material']
            if m in (8,9):
                pivot,rot,_=steered(car,-1 if m==8 else 1)
                xyz=(xyz-pivot)@rot.T+pivot
                nrm=nrm@rot.T
            if m==0 and mat==4:
                key=np.where(xyz[face,0].mean(axis=1)<car.front+495.,1,4)
            else:
                group=2 if m==1 else 3 if m>=8 and mat in (1,15) else 4 if mat==4 else 5
                key=np.full(len(face),group)
                if m==2 and mat==4:
                    centre=xyz[face].mean(axis=1)
                    key[(np.abs(centre[:,2])<483.) & (centre[:,1]>672.)]=6
            pos.append(xyz.astype('f'));normals.append(nrm.astype('f'));faces.append(face+index)
            labels.append(key);index+=len(xyz)
    vertices,facets,labels=np.vstack(pos),np.vstack(faces),np.concatenate(labels)
    normals=np.vstack(normals)
    scene=EmbreeScene()
    geom=TriangleMesh(scene,vertices,facets)
    ys,xs=np.mgrid[:h,:w]
    uv=((np.column_stack((xs.ravel(),ys.ravel()))+.5)*768./w-origin)@frame/k
    directions=uv-d*back
    directions/=np.linalg.norm(directions,axis=1,keepdims=True)
    eye=target+d*back
    start=np.broadcast_to(eye,directions.shape).astype('f')
    hit=scene.run(start,directions.astype('f'))
    mask=np.where(hit>=0,labels[hit],0).reshape(h,w)
    rear=(mask==6)
    mask[rear]=4
    patches={}
    for i,name in enumerate(('nose','plane','tread','paint','structure'),1):
        inside=binary_erosion(mask==i,iterations=2 if i in (3,4) else 1)
        if inside.sum()<180:inside=mask==i
        patches[name]=np.flatnonzero(inside)
    inside=binary_erosion(rear,iterations=1)
    if inside.sum()<130:inside=rear
    patches['rearLettering']=np.flatnonzero(inside)
    # Compute barycentric interpolation of imported split normals. The
    # view ray does not include specular microfacets, rain or motion blur.
    ids=patches['nose']
    tri=facets[hit[ids]]
    a,b,c=vertices[tri].astype(float).transpose(1,0,2)
    N=np.cross(b-a,c-a)
    ray=directions[ids]
    dot=lambda x,y:np.sum(x*y,axis=-1)
    t=dot(a-eye,N)/dot(ray,N)
    p=eye+ray*t[:,None]
    x=dot(np.cross(b-p,c-p),N)/dot(N,N)
    y=dot(np.cross(c-p,a-p),N)/dot(N,N)
    bary=np.stack((x,y,1-x-y),axis=1)
    n=np.einsum('ij,ijk->ik',bary,normals[tri])
    n/=np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1.e-9)
    r=ray-2*dot(n,ray)[:,None]*n
    other=scene.run((p+n*.15).astype('f'),r.astype('f'))
    good=(other<0)&(r[:,1]>.13)&(n[:,1]>.67)&(dot(n,ray)<-.035)&(bary.min(axis=1)>-.001)
    v=r[good];g=p[good]*.001
    if len(v)<40:raise ValueError((car.id,len(v)))
    # Heaviest spherical cap of radius 15 degrees, then a robust central direction.
    candidates=v[::max(1,len(v)//96)]
    axis=candidates[np.sum(candidates@v.T>np.cos(np.deg2rad(15)),axis=1).argmax()]
    keep=v@axis>np.cos(np.deg2rad(18))
    axis=np.median(v[keep],axis=0);axis/=np.linalg.norm(axis)
    centre=np.median(g[keep],axis=0)
    def xyz(x):return np.round(x[[0,2,1]]*[1,-1,1],4).tolist()
    return patches,dict(code=car.code.replace(' ','-'),model=sha256(blob).hexdigest(),
                        samples=len(ids),open=int(good.sum()),group=int(keep.sum()),
                        target=xyz(centre),axis=xyz(axis))


LEVELS=np.array([.10,.50,.90,.98])
WEIGHT=np.outer([1.04,1.18,.82,.42,.21,1.02,.63,.69,.98,.69],
                [.5,.89,.79,.46,.69,.72,.66])
WEIGHT=np.column_stack((WEIGHT,[.12,.89,.33,.04,.02,1.32,.32,.08,.88,.1]))


# Vertical offset of the additional *photometry* sample in the source
# photograph. Median rear datum residual in the fixed wheel-fitted lens,
# in 960 px coordinates. Never used in rendering or geometry scoring.
REAR_SHIFT={'mercedes':-27,'ferrari':-15,'mclaren':-7,
            'redbull':-16,'aston_martin':-31,'alpine':-24,'williams':-22,
            'rb':-10,'haas':-14,'audi':-11,'cadillac':-13}
REAR_WEIGHT=np.array([.29,.95,.84,.23,.57,.6,.62,.41])


def reference_regions(car,size,table):
    w,h=size
    sample=table['rearLettering']+int(round(w/960.*REAR_SHIFT[car.id]))*w
    sample=sample[(sample>=0)&(sample<w*h)]
    if len(sample)<32:raise ValueError('Undersampled rear wing')
    return dict(table,rearLettering=sample)


def regions(car,blob,size):
    from road_meter import BANDS,BOXES,FRAME
    w,h=size
    patches,frame=sample(car,blob,size)
    pixels=np.arange(w*h).reshape(h,w)
    rectangles={}
    for name,boxes in zip(BANDS,BOXES[car.id],strict=True):
        pieces=[]
        for bounds in boxes:
            x,y,u,v=np.rint(np.array(bounds)*w/FRAME[0]).astype(int)
            pieces.append(pixels[y:v,x:u].ravel())
        rectangles['mark-'+name]=np.concatenate(pieces)
    table={**rectangles,**patches}
    if len(table)!=len(WEIGHT)+1 or any(len(v)<32 for v in table.values()):
        raise ValueError('Undersampled areas')
    return table,frame


def chroma_samples(a):
    # Ignore the most extreme 4% (edge ringing and occasional light pixels).
    order=np.argsort(np.ptp(a,axis=1),kind='stable')
    return order[int(len(a)*.65):int(len(a)*.96)]


def observe(image,size,table):
    from PIL import Image
    from profile_colour import LUMA
    with Image.open(image) as f:
        a=np.asarray(f.convert('RGB').resize(size,Image.Resampling.LANCZOS),float).reshape(-1,3)
    rows=[]
    for ids in table.values():
        pixels=a[ids]
        rich=chroma_samples(pixels)
        rows.append(np.r_[np.quantile(pixels@LUMA,LEVELS),pixels.mean(axis=0),
                          np.ptp(pixels[rich],axis=1).mean()])
    return np.array(rows)


def compare(delta):
    key=np.mean(abs(delta[:3,:4]))
    rgb=np.mean(abs(delta[:3,4:7]))
    surfaces=np.mean(abs(delta[5:10,:]))
    return dict(rear=round(float(abs(delta[10,:]).mean()),3),
                combined=round(float(np.average(abs(delta[:10]),weights=WEIGHT)),3),
                chroma=round(float(abs(delta[[1,5,8],7]).mean()),3),
                surface=round(float(surfaces),3),markers=round(float(key),3),rgb=round(float(rgb),3))


def neutral_response(path):
    """Blender's local sRGB Neutral display transform and dRGB/dRadiance.

    Keep the installed OCIO table in place. Use the lg2 allocation followed
    by tetrahedral interpolation and the output sRGB transfer function.
    Only the offline lamp solver needs the table. Blender handles the render.
    """
    if path is None:raise ValueError('Specify the local pbrNeutral.cube')
    lines=Path(path).read_text(encoding='utf8').splitlines()
    at=next(i for i,q in enumerate(lines) if q.startswith('LUT_3D_SIZE'))
    n=int(lines[at].split()[1])
    if n!=57 or 'PBR Neutral sRGB' not in lines[0]:
        raise ValueError('Expected the Blender 5.2 sRGB Neutral transform')
    tab=np.loadtxt(lines[at+1:]).reshape(n,n,n,3).transpose(2,1,0,3)
    eye=np.eye(3,dtype='i')
    scale=(n-1)/19.
    def response(rgb):
        linear=np.clip(rgb,2.**-9,2.**10)
        pos=(np.log2(linear)+9.)*scale
        lo=np.minimum(pos.astype('i'),n-2)
        delta=pos-lo
        order=np.argsort(-delta,axis=1)
        u,v,w=order.T
        row=np.arange(len(rgb))
        a=tab[tuple(lo.T)]
        b=tab[tuple((lo+eye[u]).T)]
        c=tab[tuple((lo+1-eye[w]).T)]
        d=tab[tuple((lo+1).T)]
        deriv=np.empty((len(rgb),3,3))
        deriv[row,:,u]=b-a
        deriv[row,:,v]=c-b
        deriv[row,:,w]=d-c
        col=np.maximum(a+np.einsum('nij,nj->ni',deriv,delta),1.e-12)
        code=np.where(col<=.0031308,12.92*col,1.055*col**(1./2.4)-.055)
        slope=np.where(col<=.0031308,12.92,1.055/2.4*col**(1./2.4-1.))
        gain=np.where(linear==rgb,scale/(linear*np.log(2.)),0.)
        return 255.*code,255.*deriv*gain[:,None,:]*slope[:,:,None]
    return response


def solve(path,photo,model,original,cube=None):
    import OpenEXR
    from scipy.ndimage import gaussian_filter
    from scipy.optimize import least_squares
    from profile_colour import transfer,LUMA

    info=json.loads(path.with_suffix('.json').read_bytes())
    car=next(c for c in GRID if c.code.replace(' ','-')==model.stem)
    code=info['code']
    view=info.get('viewTransform','AgX')
    looks={'AgX':'AgX - Medium High Contrast','Khronos PBR Neutral':'None'}
    if view=='Khronos PBR Neutral':transfer=neutral_response(cube)
    if info['view']!='angle' or code!=model.stem or info['look']!=looks[view]:
        raise ValueError('Wrong lens')
    w,h=size=info['width'],info['height']
    blob=model.read_bytes()
    table,axis=regions(car,blob,size)
    if axis['model']!=info['model']:raise ValueError('Vehicle changed')
    row=json.loads(original.with_suffix('.json').read_bytes())
    if row.get('view','AgX')!=view:raise ValueError('Inconsistent camera transform')
    if row['glb']!=axis['model'] or row['png']!=sha256(original.read_bytes()).hexdigest():
        raise ValueError('Current exposure mismatch')
    truth=observe(photo,size,reference_regions(car,size,table))
    # Small exposed wings and wet spray have low discrimination. The
    # independent wing reading is excluded from the original aggregate.
    confidence=.20 if car.id in ('mclaren','haas') else .52 if car.id=='alpine' else 1.
    weights=np.vstack([WEIGHT,confidence*REAR_WEIGHT])
    measured=observe(original,size,table)
    # Use the original Cycles integration to remove the finite-sample bias
    # from the noisier basis. Only differences in the fit use this correction.
    rng=np.random.default_rng(712)
    patch=[rng.choice(a,2048,replace=False) if len(a)>2048 else a for a in table.values()]
    index=np.concatenate(patch)
    cuts=np.cumsum([0]+list(map(len,patch)))
    names=list(info['groups'])+['World']
    channels=[g['id'] for g in info['groups'].values()]+['World']
    with OpenEXR.File(str(path)) as exr:
        passes={k:p for i in range(len(exr.parts)) for k,p in exr.channels(i).items()}
        def linear(tag):
            key=next(k for k in passes if k==tag or k.endswith('.'+tag))
            rgb=passes[key].pixels[:,:,:3]
            assert rgb.shape==(h,w,3)
            a=gaussian_filter(np.maximum(rgb,0.),(.72,.72,0))
            return a.reshape(-1,3)[index].astype(float)*2.**info['ev']
        light=np.stack([linear('Combined_'+k) for k in channels],axis=2)
        fixed=np.maximum(0.,linear('Combined')-light.sum(axis=2))
    # A change in colour temperature acts on all incident paths from the
    # same source. World, rainfall, tail lamps and electric signs keep their
    # measured colour. No per-object modifiers, image-space masks or LUT fit.
    bases=[]
    limits=[]
    damp=[]
    def tint(members,vector,bounds,penalty):
        pick=np.array([k in members for k in names],dtype=float)
        if pick.any():
            bases.append(np.outer(vector,pick))
            limits.append(bounds)
            damp.append(penalty)
    tint({'Late sun','Intermittent sun'},(1.,.06,-1.05),(-.19,.31),15.)
    tint({'Concrete return','Pit wall return','Grandstand bounce'},
         (.91,.08,-.95),(-.35,.43),12.)
    tint({'Overcast','Canopy opening','Pit opening','Paddock fill'},
         (-.94,.03,1.),(-.27,.45),12.)
    tint({'Canopy edge','Long skyline','Upper shoulder','Near rail','Far rail'},
         (1.,.04,-.86),(-.34,.34),13.)
    tint({'Overcast','Canopy opening','Grandstand bounce','Concrete return'},
         (-.42,1.,-.35),(-.16,.21),20.)
    basis=np.stack(bases,axis=2)
    added=np.array([s.startswith('Canopy ') or s in ('Near rail','Far rail') for s in names])
    n=len(names)
    m=n+len(bases)
    start=np.r_[np.where(added,0.,1.),np.zeros(len(bases))]
    lo=np.r_[np.where(added,0.,.18),np.array(limits)[:,0]]
    for i,key in enumerate(names):
        if key in ('Long skyline','Upper shoulder'):lo[i]=.0005
    hi=np.r_[np.where(added,3.1,2.85),np.array(limits)[:,1]]
    regular=np.r_[np.where(added,4.25,8.5),damp]
    # Lambertian bounce and glossy rays are linear in each RGB emitter.
    # Differentiate the film response only after adding every contribution.
    def gain(q):
        return np.exp2(basis@q[n:])
    def sample_at(q):
        P=gain(q)
        colour=light*P
        spectral=colour*q[:n]
        rgb,tangent=transfer(np.sum(spectral,axis=-1)+fixed)
        t=np.einsum('nck,ckj->ncj',spectral,basis,optimize=True)*np.log(2.)
        slope=tangent@np.concatenate([colour,t],axis=2)
        luma=rgb@LUMA
        d_luma=np.einsum('ijk,j->ik',slope,LUMA)
        result=[];jac=[]
        for a,b in zip(cuts,cuts[1:]):
            rank=np.argsort(luma[a:b])+a
            radius=max(1,round(.016*(b-a)))
            ids=rank[np.clip(np.rint(LEVELS*(b-a-1)).astype(int)[:,None]+
                             np.arange(-radius,radius+1),0,b-a-1)]
            rich=chroma_samples(rgb[a:b])+a
            take=rgb[rich]
            top,low=take.argmax(axis=1),take.argmin(axis=1)
            span=np.ptp(take,axis=1).mean()
            d_span=(slope[rich,top]-slope[rich,low]).mean(axis=0)
            result.append(np.r_[luma[ids].mean(axis=1),rgb[a:b].mean(axis=0),span])
            jac.append(np.vstack((d_luma[ids].mean(axis=1),slope[a:b].mean(axis=0),d_span)))
        return np.array(result),np.array(jac)
    baseline,_=sample_at(start)
    difference=measured-truth
    last=[None,None]
    def cached(q):
        if not np.array_equal(last[0],q):
            last[:]=[q.copy(),sample_at(q)]
        return last[1]
    def residual(q):
        obs,_=cached(q)
        return np.r_[((difference+obs-baseline)*weights).ravel(),regular*(q-start)]
    def jacobian(q):
        _,jac=cached(q)
        return np.vstack(((jac*weights[:,:,None]).reshape(-1,m),np.diag(regular)))
    guess=np.r_[np.where(added,.17,1.),np.zeros(len(bases))]
    # A bright reflection of the long strip can clip the entire dark
    # rear plane. Approach its response from below the clipping threshold.
    if 'Long skyline' in names:guess[names.index('Long skyline')]=.002
    best=least_squares(residual,guess,jac=jacobian,bounds=(lo,hi),
                       method='trf',loss='soft_l1',f_scale=12.,max_nfev=36)
    gains=np.round(best.x,5)
    proposal=difference+cached(gains)[0]-baseline
    filters={k:v.round(5).tolist() for k,v in zip(names,gain(gains).T)
             if not np.allclose(v,1.,atol=1.e-5)}
    settings=dict(view=view,target=axis['target'],axis=axis['axis'],power=dict(zip(names,gains[:n].tolist())),
                  filters=filters)
    return dict(code=code,team=car.id,model=info['model'],lights=info['samples'],
                photo=sha256(photo.read_bytes()).hexdigest(),baseline=row['png'],
                correction=settings,regions=list(table),target=np.round(truth,3).tolist(),
                observed=np.round(measured,3).tolist(),start=compare(difference),expected=compare(proposal))


if __name__=='__main__':
    from argparse import ArgumentParser
    p=ArgumentParser()
    for name in ('frame','photo','model','original','out'):p.add_argument(name,type=Path)
    p.add_argument('--neutral-lut',type=Path)
    args=p.parse_args()
    result=solve(args.frame,args.photo,args.model,args.original,args.neutral_lut)
    args.out.write_text(json.dumps(result,indent=1,allow_nan=False)+'\n',encoding='utf8')
    print(result['team'],result['start'],result['expected'],result['correction']['power'])
