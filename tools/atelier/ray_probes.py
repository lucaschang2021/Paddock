"""Independent, scene-scale reflection probes for the packed triangle trees."""
from argparse import ArgumentParser
import math
from pathlib import Path

from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import numpy as np

from closeups import closeup, paint_camera, orbit_distance
from grid import GRID
from ray_tree import read_block,ASSETS

W,H=128,80
DISTANCE=1.65


def unit(vector):
    return vector/np.maximum(1.e-8,np.linalg.norm(vector,axis=-1,keepdims=True))


def probes(scene,vertices,faces,lighting,view,lens):
    c=np.array(lens['centre'],'f')
    a,b=lens['yaw'],lens['pitch']
    off=np.array([math.sin(a)*math.cos(b),math.sin(b),math.cos(a)*math.cos(b)],'f')
    right=np.array([math.cos(a),0.,-math.sin(a)],'f')
    up=np.cross(off,right)
    y,x=np.indices((H,W),dtype='f')
    u,v=(x+.5-W/2)*lens['span']/W,(H/2-.5-y)*lens['span']/W
    target=c+u.reshape(-1,1)*right+v.reshape(-1,1)*up
    start=np.broadcast_to(c+off*orbit_distance(view),target.shape).copy()
    if view==4:
        start=target+off*orbit_distance(view)
    rays=unit(target-start)
    data=scene.run(start,rays,output=1)
    valid=data['primID']>=0
    i=data['primID'][valid]
    origin=np.zeros_like(start)
    direction=np.zeros_like(start)
    direction[:]=(0.,1.,0.)
    origin[:,1]=2.
    u,v=data['u'][valid],data['v'][valid]
    weights=np.stack([1.-u-v,u,v],axis=1)
    normals=vertices[faces[i],3:6].astype('f')
    normal=unit(np.sum(normals*weights[:,:,None],axis=1))
    front=np.sum(normal*rays[valid],axis=1)
    normal[front>0.]*=-1
    direction[valid]=rays[valid]+2.*np.abs(front[:,None])*normal
    origin[valid]=start[valid]+rays[valid]*data['tfar'][valid,None]+normal*.00115
    bias=.00075
    second=scene.run(origin+bias*direction,direction,output=1)
    usable=(second['primID']>=0)&(second['tfar']+bias<DISTANCE)
    result=np.zeros((len(rays),16),'f')
    result[:,:3]=origin
    result[:,3]=np.where(usable,second['tfar']+bias,DISTANCE)
    result[:,4:7]=direction
    result[:,7]=np.where(valid,-1.,-2.)
    result[usable,7]=vertices[faces[second['primID'][usable],0],6]
    # Independently interpolate normal, occlusion and all four baked
    # channels from the original triangle, before compression for the GPU.
    hits=faces[second['primID'][usable]]
    u,v=second['u'][usable],second['v'][usable]
    b=np.stack([1.-u-v,u,v],axis=1)[:,:,None]
    result[usable,8:11]=unit((b*vertices[hits,3:6]).sum(axis=1))
    result[usable,11]=(b[:,:,0]*vertices[hits,7]).sum(axis=1)/32767.
    result[usable,12:16]=(b*lighting[hits]).sum(axis=1)
    return result


def generate(index,raw,car,lighting):
    v0,f0=read_block(raw,0)
    v1,f1=read_block(raw,index+1)
    v=np.vstack([v0,v1])
    f=np.vstack([f0.astype('i'),f1.astype('i')+len(v0)])
    f=f[v[f[:,0],6]%32!=16]
    p=v[:,:3].astype('f')/8000.
    p[np.isin(v[:,6]//32,[8,9]),0]+=(3390-car.wheelbase)*.001
    scene=EmbreeScene()
    mesh=TriangleMesh(scene,p,f)
    views={0:dict(yaw=-.733,pitch=.318,span=5.96/1.015,centre=[-.268,.408,0]),
           4:dict(yaw=0.,pitch=math.pi/2,span=2.37,centre=[.44,.51,0]),
           5:dict(yaw=-math.pi/2,pitch=-.00285,span=5.96/2.67,centre=[-1.62,.468,0]),
           11:closeup(car.id),12:paint_camera()}
    energy=(lighting.astype('f')/255.)**2*np.array([6.,6.,6.,4.],'f')
    samples=np.vstack([probes(scene,v,f,energy,view,lens) for view,lens in views.items()])
    assert mesh is not None
    return samples


def write(root,bahrain=False,vents=False,*,intake=None):
    root.mkdir(exist_ok=True,parents=True)
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    if sum(map(bool,(bahrain,vents,intake)))>1:
        raise ValueError('One alternate assembly at a time')
    fitted=bool(bahrain or vents or intake)
    if fitted:
        from track_fit import extract
        slot={'RB22':3,'VF-26':8}[intake] if intake else 4 if vents else 9
        name='Atelier' if bahrain else GRID[slot].code
        fit=(ASSETS/(name+'.fit')).read_bytes()
        raw=extract(fit,'mesh',raw,slot)
        light=extract(fit,'light',(ASSETS/'Atelier.light').read_bytes(),slot)
        test=[GRID[slot]]
        irradiance=np.frombuffer(light,dtype='u1',offset=48).reshape(-1,4)
    else:
        test=GRID
        irradiance=np.fromfile(ASSETS/'Atelier.light','u1',offset=48).reshape(-1,4)
    offset=0
    counts=np.frombuffer(raw,dtype='<u4',count=4*(len(test)+1),offset=16).reshape(-1,4)[:,1]
    for i,car in enumerate(test):
        end=offset+int(counts[0]+counts[i+1])
        result=generate(i,raw,car,irradiance[offset:end])
        offset=end
        (root/(car.id+('-fit' if fitted else '')+'.bin')).write_bytes(result.astype('<f4').tobytes())
        print(car.id,result.shape,(result[:,7]>=0.).sum(),flush=True)


if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('folder',type=Path)
    kits=parser.add_mutually_exclusive_group()
    kits.add_argument('--bahrain',action='store_true')
    kits.add_argument('--vents',action='store_true')
    kits.add_argument('--redbull',dest='intake',action='store_const',const='RB22')
    kits.add_argument('--haas',dest='intake',action='store_const',const='VF-26')
    args=parser.parse_args()
    write(args.folder,args.bahrain,args.vents,intake=args.intake)
