"""Inspect specular exposure on the mounted Track bodywork, without recolouring it.

Side-photo cameras remain registered on the two hubs. The masks are independent
of all photographs and lighting. Reject the studio ground and self-occluded
parts, then remove one or two pixels at boundaries. These are screen samples,
not paint measurements. Only the lamp powers can be exported from the fit.
"""
from hashlib import sha256
import numpy as np
from scipy.ndimage import binary_erosion
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from track_projection import side_lens
from grid import GRID
from ray_tree import read_block
from profile_meter import STUDIES

SURFACES=('noseTip','shoulder','endplate','flank','cover','finPlate')


def panel_masks(car, raw):
    """Registered body regions at the original resolution, including self-occlusion."""
    item=STUDIES[car.id]
    w,h=item['frame']
    base,cset=read_block(raw,0)
    mobile,facets=read_block(raw,GRID.index(car)+1)
    vertices=np.vstack((base,mobile))
    f=np.vstack((cset,facets.astype('i')+len(base))).astype('i')
    xyz=vertices[:,:3].astype(float)*.125
    g,m=divmod(vertices[:,6],32)
    xyz[np.isin(g,(8,9)),0]+=3390-car.wheelbase
    f=f[m[f[:,0]]!=16]
    scene=EmbreeScene()
    surface=TriangleMesh(scene,xyz.astype('f'),f)
    uv,anchor,back,k=side_lens(car,item)
    y,x=np.mgrid[:h,:w]
    xy=np.column_stack((x.ravel(),y.ravel()))+.5
    eye=(xy-anchor)@(uv/k**2)+back*5100.
    direction=np.broadcast_to(-back,eye.shape).astype('f')
    hit=scene.run(eye.astype('f'),direction)
    valid=hit>=0
    index=f[hit,0]
    group,paint=g[index],m[index]
    # Use ray/triangle intersections. Skewed triangles near the inlet
    # and long fence segments would otherwise inherit a remote corner.
    u,v,w0=xyz[f[hit[valid]]].transpose(1,0,2)
    n=np.cross(v-u,w0-u)
    t=np.einsum('ij,ij->i',n,eye[valid]-u)/(n@back)
    p=np.zeros_like(eye)
    p[valid]=eye[valid]-t[:,None]*back
    xx,height,lateral=p.T
    front=xx-car.front
    def inset(segment,pixels=2):
        return binary_erosion((valid & segment).reshape(h,w),iterations=pixels)
    result=dict(
        noseTip=inset((paint==1)&(front< -844.),1),
        shoulder=inset((paint==1)&(front>=-844.)&(front< -185.)),
        endplate=inset((group==1)&(lateral< -628.)),
        flank=inset(np.isin(group,(3,4))&(height>231.)&(height<589.)&(xx>-520.)&(xx<1170.)),
        cover=inset((group==5)&(height>570.)&(height<851.)&(xx>79.)),
        finPlate=inset((group==2)&(height>404.)&(lateral< -371.)))
    if tuple(result)!=SURFACES or any(np.count_nonzero(mask)<200 for mask in result.values()):
        raise ValueError('Insufficient visible bodywork on '+car.id)
    return result


def measure(masks,photo,frame):
    """Same camera and fixed masks for all probes before and after lighting."""
    from profile_colour import observation
    a=np.array([observation(photo[v]) for v in masks.values()])
    b=np.array([observation(frame[v]) for v in masks.values()])
    return dict(order=list(masks),pixels=[int(v.sum()) for v in masks.values()],
                reference=a.round(3).tolist(),observed=b.round(3).tolist(),
                **quality(b-a))


def quality(delta):
    if delta.shape!=(len(SURFACES),9):
        raise ValueError('Incorrect number of bodywork statistics')
    return dict(luma=round(float(abs(delta[:,:4]).mean()),3),
                rgb=round(float(abs(delta[:,4:7]).mean()),3),
                highlights=round(float(abs(delta[:2,2:4]).mean()),3))


def report(raw,car,source,png):
    from profile_colour import regions_of
    case=STUDIES[car.id]
    row=measure(panel_masks(car,raw),regions_of(source,case,True),regions_of(png,case))
    return dict(mesh=sha256(raw).hexdigest(),**row)
