"""Map the original printed shoulder charts to the exact CAD face parameters.

The periodic direction in the AP214 surface starts one pole after the
opened glTF chart. A single lookup by distance cannot distinguish two
coincident vertices at that join. Retain independent corner values on
both sides of the join. None of the assembled surface points is moved.
"""
import os,json
from pathlib import Path
import numpy as np
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.BRep import BRep_Tool
from OCP.Geom import Geom_BSplineSurface
from forebody_step_join import CARS,shapes,shared,specific,read
from geometry import sample,section_parameters

def original(root,code,g):
    base=(root/(code+'.glb')).open('rb')
    base.seek(12)
    count=int.from_bytes(base.read(4),'little')
    assert base.read(4)==b'JSON'
    doc=json.loads(base.read(count))
    offset=base.tell()+8
    group=doc['meshes'][g]
    prim,=[d for d in group['primitives']if doc['materials'][d['material']]['name']=='Livery.circuit']
    def read(k,n):
        a=doc['accessors'][k]
        view=doc['bufferViews'][a['bufferView']]
        assert view['buffer']==0
        dtype=np.dtype({5126:'<f4',5123:'<u2',5125:'<u4'}[a['componentType']])
        base.seek(offset+view.get('byteOffset',0))
        data=base.read(view['byteLength'])
        return np.ndarray((a['count'],n),dtype,buffer=data,offset=a.get('byteOffset',0),
                   strides=(view.get('byteStride',n*dtype.itemsize),dtype.itemsize)).copy()
    a=prim['attributes']
    with base:
        return read(a['POSITION'],3),read(a['TEXCOORD_0'],2),read(prim['indices'],1).reshape(-1,3)

def atlas(root,code,item,model):
    reg=read(Path(os.environ['ATELIER_WORK_ROOT'])/'latest'/'checks'/(code+'-Register.json'))
    group=item['group']
    part=next(x for x in reg['panels']if x['group']==group and x['type']=='paint')
    span,=[x for x in part['spans']if x['id']==item['id']]
    p,map_,f=original(root,code,group)
    assert (len(p),len(f))==(part['verts'],part['faces'])
    shell=f[span['start']:span['end']]
    start=int(shell.min())
    s=model[item['id']]
    assert s.name==item['part'] and s.group==group and not s.seams
    poles,step,around=s.data
    q=sample(s)[0]
    count,ring=q.shape[:2]
    first=s.lining[-1][0]*step if s.lining else 0
    m=count-first
    cols=ring+1
    side=m*cols
    actual=p[start:start+side].reshape(m,cols,3)*1.e3
    assert np.abs(actual[:,:-1]-q[first:]).max()<.0003,(code,item['id'],q.shape,np.abs(actual[:,:-1]-q[first:]).max())
    assert np.allclose(actual[:,0],actual[:,-1],atol=.00015)
    grid=map_[start:start+side].reshape(m,cols,2).astype(float)
    grid[:,:,1]=1-grid[:,:,1]
    assert np.max(np.abs(grid+grid[0,0]-grid[0:1]-grid[:,:1]))<.000001
    # The first column may be packed vertically. Interpolate the two
    # vector directions separately to retain a rotated atlas panel.
    u=section_parameters(poles.shape[1],around,s.section_samples)
    u=np.r_[u,poles.shape[1]].astype(float)
    z=np.arange(first,count,dtype=float)/step
    assert abs(z[-1]-(len(poles)-3))<1.e-8
    return grid,u,z,poles,q

def wrap(uv,w):
    """Per face branch cut. Never interpolate between opposite chart ends."""
    u=(uv+1.)%w
    crossing=np.ptp(u,axis=1)>.5*w
    ribs=u[crossing]
    if len(ribs):
        ribs[ribs<w*.5]+=w
        ribs[ribs.mean(1)>w]-=w
        u[crossing]=np.clip(ribs,0.,w)
    return u,int(crossing.sum())

def print_map(root,code,item,model,body,meta,faces,shape_piece=None):
    grid,u,z,poles,sampled=atlas(root,code,item,model)
    if shape_piece:
        # The survey grille has the same station indices and atlas.
        # Its raised intermediate cross-sections differ from the GP part.
        other=sample(shape_piece)[0]
        assert other.shape==sampled.shape
        sampled=other
    xyz=[];raw=[];charts=[];offset=0;wrapped=0;verified=0
    for shape in shapes(body,TopAbs_FACE):
        facet=TopoDS.Face(shape)
        loc=TopLoc_Location()
        mesh=BRep_Tool.Triangulation_s(facet,loc)
        tr=loc.Transformation()
        idx=range(1,mesh.NbNodes()+1)
        pts=np.array([mesh.Node(k).Transformed(tr).Coord()for k in idx])
        f=np.array([mesh.Triangle(k+1).Get()for k in range(mesh.NbTriangles())],dtype='i')-1
        if facet.Orientation()==TopAbs_REVERSED:f=f[:,::-1]
        surface=BRep_Tool.Surface_s(facet)
        colour=np.full((len(f),3,2),-1.,dtype='f')
        if isinstance(surface,Geom_BSplineSurface) and (surface.NbUPoles(),surface.NbVPoles())==poles.shape[1::-1]:
            assert surface.IsUClosed() and mesh.HasUVNodes()
            for j,k in ((0,0),(len(sampled)//2,len(u)//2),(len(sampled)-1,1)):
                station=float(j)/(len(sampled)-1)*(len(poles)-3)
                world=surface.Value(float((u[k]-1)%u[-1]),station).Coord()
                local=sampled[j,k][[0,2,1]]*[1,-1,1]
                assert np.linalg.norm(world-local)<.0001,(code,j,np.subtract(world,local))
            param=np.array([mesh.UVNode(k).Coord()for k in idx])[f]
            dx,jumps=wrap(param[:,:,0],u[-1])
            wrapped+=jumps
            for axis in range(2):
                colour[:,:,axis]=(np.interp(dx,u,grid[0,:,axis])+
                                   np.interp(param[:,:,1],z,grid[:,0,axis])-grid[0,0,axis])
            assert (colour>=0).all()and (colour<=1.).all()
            verified+=len(f)
        xyz.append(pts)
        raw.append(f+offset)
        charts.append(colour)
        offset+=len(pts)
    # Reproduce the weld mask. The underlying mesh constructor controls
    # winding, object origin, tiny-degeneracy removal and the final order.
    inv=np.unique(np.rint(np.vstack(xyz)/meta['weld']).astype('int64'),axis=0,return_inverse=True)[1]
    f=inv.ravel()[np.vstack(raw)]
    ok=(f[:,0]!=f[:,1])&(f[:,0]!=f[:,2])&(f[:,1]!=f[:,2])
    assert np.array_equal(f[ok],faces)
    colours=np.vstack(charts)[ok]
    chosen=colours[:,0,0]>=0
    assert verified and np.any(chosen)
    span=float(np.ptp(colours[chosen],axis=1).max())
    assert span<.088,(code,item['id'],span)
    meta['map']=dict(shell=int(chosen.sum()),join=wrapped,span=span,grid=list(grid.shape[:2]))
    return colours

def model(code):
    return shared()+specific(CARS[code])
