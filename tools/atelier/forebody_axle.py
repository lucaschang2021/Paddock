"""Reduced draw meshes of a fully installed pushrod kit.
Keep the machined STEP solids separate. All sizes in the analytic CAD grid, mm.
"""
from dataclasses import replace
import numpy as np
import manifold3d as m
from vtkmodules.vtkFiltersCore import vtkQuadricDecimation
from vtkmodules.vtkCommonDataModel import vtkPolyData,vtkCellArray
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.util.numpy_support import numpy_to_vtk,numpy_to_vtkIdTypeArray,vtk_to_numpy
from geometry import Assembly,unit
from sculpt import part_mesh
from forebody_rear import candidate,axis,keep


def raw(v,f):
    points=np.ascontiguousarray(v,dtype='d')
    inds=np.ascontiguousarray(f,dtype='uint64')
    mesh=m.Mesh64(points,inds)
    mesh=mesh.merge(.00001)
    shape=m.Manifold(mesh)
    if shape.is_empty():raise ValueError(('Empty',shape.status(),len(v),len(f)))
    return shape


def prism(points,vec,mat):
    a=np.vstack([points,np.asarray(points)+vec])
    body=m.Manifold.hull_points(a)
    mesh=body.calculate_normals(24.).to_mesh64()
    v=mesh.vert_properties
    return np.column_stack((v,np.full(len(v),mat))),mesh.tri_verts


def nut(a,b,r,mat=7):
    u=unit(b-a)
    x=unit(np.cross(u,np.array([0.,1.,0.])))
    y=np.cross(x,u)
    t=np.arange(6)[:,None]*np.pi/3.
    points=a+r*(np.cos(t)*x+np.sin(t)*y)
    flat=[v+.062*(p-v)for i,v in enumerate(points)for p in (points[i-1],points[(i+1)%6])]
    return prism(flat,b-a,mat)


def cylinder(a,b,r,n=24):
    kit=Assembly()
    kit.rod('Cutter',0,a,b,r,n=n)
    return part_mesh(kit.pieces[0])


def recess(q,n,u,v):
    h=14.65
    t=np.linspace(-np.pi/2.,np.pi/2.,17)[:,None]
    points=q-8.05*n
    arc=points+h*(np.cos(t)*u+np.sin(t)*v)
    contour=np.vstack([points-u*68.-v*h,arc,points-u*68.+v*h])
    return prism(contour,n*16.1,6)


def wall(sign):
    cut=Assembly()
    cut.loft('Wall cutter',0,[(sign*z,272.,387.,40.,1661.)for z in (469.,528.)],.40,32,axis=2,steps=2)
    return part_mesh(cut.pieces[0])


def hole(a,tools,material,tag):
    # Subtracted wall normals face the cut, including the counterbore.
    s=raw(*a)
    for v0,f0 in tools:
        v=v0.copy()
        v[:,3:6]*=-1.
        v[:,6]=material
        cutter=raw(v,f0)
        s=s-cutter
        assert not s.is_empty(),(tag,s.status())
    parts=s.decompose()
    if len(parts)>1:
        parts.sort(key=lambda x:x.volume(),reverse=True)
        assert sum(q.volume()for q in parts[1:])<60.,(tag,[k.volume()for k in parts])
        s=parts[0]
    mesh=s.to_mesh64()
    v=np.array(mesh.vert_properties,dtype='d')
    v[:,3:6]=unit(v[:,3:6])
    v[:,6]=np.rint(v[:,6])
    f=mesh.tri_verts.astype('i')
    assert np.ptp(v[f,6],axis=1).max()==0,(tag,'tags')
    return v,f


def compact(src,target):
    """Limit just the three shaped castings, leaving the bore and shell separate."""
    mesh=src.to_mesh64()
    points=vtkPoints()
    points.SetData(numpy_to_vtk(np.ascontiguousarray(mesh.vert_properties[:,:3]),deep=1))
    triangles=mesh.tri_verts.astype('int64')
    cells=vtkCellArray()
    cells.SetData(3,numpy_to_vtkIdTypeArray(triangles.flatten(),deep=1))
    data=vtkPolyData()
    data.SetPoints(points)
    data.SetPolys(cells)
    solver=vtkQuadricDecimation()
    solver.VolumePreservationOn()
    solver.SetInputData(data)
    solver.SetTargetReduction(max(0.,1.-target/len(triangles)))
    solver.Update()
    out=solver.GetOutput()
    xyz=vtk_to_numpy(out.GetPoints().GetData()).astype('d')
    faces=vtk_to_numpy(out.GetPolys().GetConnectivityArray()).astype('uint64').reshape(-1,3)
    return m.Manifold(m.Mesh64(xyz,faces))



def retess(mesh,count,tag):
    a,b=mesh
    src=raw(a[:,:3],b)
    # Resample a cut casting only. Preserve the closed external shell.
    out=compact(src,count)
    if out.is_empty():raise ValueError(('casting',tag))
    result=out.calculate_normals(40.).to_mesh64()
    v,f=result.vert_properties,result.tri_verts
    return np.column_stack((v,np.full(len(v),tag))),f.astype('i')


def inflate(source,margin):
    v,f=source
    p=v.copy()
    # Share the miter displacement across the caps and their side walls.
    ids=np.unique(np.rint(v[:,:3]*1.e5),axis=0,return_inverse=True)[1].reshape(-1)
    move=np.zeros((int(ids.max())+1,3))
    np.add.at(move,ids,v[:,3:6])
    p[:,:3]+=unit(move)[ids]*margin
    return p,f


def land(source,direction,rear,front):
    v,f=source
    p=v.copy()
    along=p[:,:3]@direction
    alpha=(along-along.min())/np.ptp(along)
    p[:,:3]+=(rear*(1.-alpha)-alpha*front)[:,None]*direction
    return p,f


def mill(p,q,s,count,phase):
    u=unit(q-p)
    anchor=np.array([1491.,417.,78.*s])
    def turn(a,b,r):
        v,idx=cylinder(a,b,r,count)
        if phase:
            axis=unit(b-a)
            sine=np.sin(2*np.pi*phase/count)
            cosine=np.cos(2*np.pi*phase/count)
            def rot(x):
                return x*cosine+np.cross(axis,x)*sine+(x@axis)[:,None]*axis*(1.-cosine)
            v[:,:3]=a+rot(v[:,:3]-a)
            v[:,3:6]=rot(v[:,3:6])
        return v,idx
    return [turn(anchor+unit(anchor-p)*15.,p+unit(p-anchor)*23.,23.2),
            turn(p-u*19.,p+u*330.,24.)]


def rebalance(v,f):
    # Swap the common diagonal of adjacent new triangles if it removes
    # a sliver on both coordinate grids. Keep UV/normal/material splits.
    f=f.copy()
    p=v[:,:3]
    packed=np.rint(p.astype('f')*8).astype('d')/8.
    n=v[:,3:6]
    def orient(pts,f):
        a,b,c=pts[f].transpose(1,0,2)
        normal=np.cross(b-a,c-a)
        cos=np.einsum('ij,ij->i',normal,unit(n[f].sum(1)))
        return cos,np.linalg.norm(normal,axis=1)
    for step in range(4):
        a,b=orient(packed,f)
        todo=np.flatnonzero((a<=0)&(b>1.e-10))
        if not len(todo):break
        changed=False
        for i in todo:
            if orient(packed,f[[i]])[0][0]>0.:continue
            old=f[i]
            choices=[]
            for t in range(3):
                x,y,z=np.roll(old,t)
                adj=np.flatnonzero(np.any(f==x,axis=1)&np.any(f==y,axis=1))
                if len(adj)!=2:continue
                j=next(j for j in adj if i!=j)
                w,=[u for u in f[j]if u not in (x,y)]
                if w==z or np.any(np.any(f==w,axis=1)&np.any(f==z,axis=1)):continue
                faces=np.array([[x,w,z],[w,y,z]])
                scores=[]
                for points in (p,packed):
                    cos,mag=orient(points,faces)
                    if cos.min()<1.e-8 or np.min(cos/mag)<.90:break
                    scores.append(cos.min())
                if len(scores)<2:continue
                # A diagonal change over a twisted patch must not change
                # the signed volume appreciably.
                a,b,c,d=p[[x,y,z,w]]
                prism=abs(np.dot(np.cross(b-a,c-a),d-a))/6.
                if prism>.001:continue
                choices.append((min(scores),j,faces))
            if choices:
                _,j,new=max(choices,key=lambda v:v[0])
                f[[i,j]]=new
                changed=True
        if not changed:break
    return v,f


def axle(car,parts):
    key=car.code.replace(' ','-')
    def target(sign,label,box):
        sel=[]
        for j,p in enumerate(parts):
            if p.name!=label:continue
            v,f=part_mesh(p)
            x,y,z=v[:,:3].mean(axis=0)
            if x>0. and z*sign>0. and box(x,y):sel.append((j,(v,f)))
        if len(sel)!=1:raise ValueError((key,sign,label,len(sel)))
        return sel[0]
    links=keep(parts)
    changes={}
    cuts={}
    for s in (-1,1):
        p,q=axis(car,s)
        u=unit(q-p)
        n=unit(np.array([abs(u[2]),0.,-s*u[0]]))
        v=np.cross(n,u)
        kit=candidate(car,s)
        def fine(piece,density):
            a,b,t=piece.data
            return replace(piece,data=(a,b*density,t*density))
        kit[0]=fine(kit[0],3)
        kit[6]=fine(kit[6],2)
        if key=='VF-26':
            kit[5]=replace(kit[5],data=(*kit[5].data[:-1],28))
        beds=[part_mesh(piece) for piece in kit]
        _,pivot=target(s,'Gearbox pickup',lambda x,y:x<1650.)
        _,upright=target(s,'Upright',lambda x,y:True)
        slot,_=target(s,'Brake duct fence',lambda x,y:y<370.)
        # Keep the small adjustment lands and the nested annuli distinct
        # after the display grid is rounded to 1/8 mm. These are rendering
        # allowances only. The STEP fit retains the exact mating contacts.
        def crown(item,axis,scale):
            v,f=part_mesh(item)
            xyz=v[:,:3]-v[:,:3].mean(0)
            radial=xyz-(xyz@axis)[:,None]*axis
            v[:,:3]+=(scale-1.)*radial
            return v,f
        for k,amount in ((2,1.006),(4,1.006),(5,1.019)):
            beds[k]=crown(kit[k],u,amount)
        beds[9]=crown(kit[9],n,12.728/12.5)
        beds[10]=crown(kit[10],n,8.225/8.1)
        beds[0]=hole(beds[0],[inflate(beds[1],.31),inflate(pivot,.28)],0,'seat')
        beds[2]=land(beds[2],u,.159,.078)
        beds[3]=nut(q-u*43.922,q-u*37.078,13.035)
        beds[4]=land(beds[4],u,.078,.159)
        beds[7]=land(beds[7],n,.152,.152)
        beds[5]=hole(beds[5],[cylinder(q-n*7.3,q+n*7.3,12.89 if key=='VF-26' else 12.891)],6,'end')
        beds[6]=hole(beds[6],[recess(q,n,u,v),cylinder(q-n*40.,q+n*40.,6.22,20),inflate(upright,.29)],6,'fork')
        beds[8]=hole(beds[8],[nut(q+n*25.25,q+n*29.,4.05)],6,'cap')
        beds[9]=hole(beds[9],[cylinder(q-n*20.,q+n*20.,8.385)],6,'eye')
        beds[10]=hole(beds[10],[cylinder(q-n*20.,q+n*20.,5.96,20)],7,'ring')
        beds[11]=nut(q-n*28.,q-n*24.,8.6)
        guard=part_mesh(fine(parts[slot],3))
        changes[slot]=(12,parts[slot],retess(hole(guard,[wall(s)],0,'guard'),355,0))
        limits={'MCL40':176,'A526':174,'VCARB-03':184,'R26':178,'MAC-26':168}
        beds[0]=retess(beds[0],limits.get(key,188),0)
        beds[6]=retess(beds[6],760,6)
        for k,(piece,mesh)in enumerate(zip(kit,beds,strict=True)):
            index=links[s][k]if k<6 else len(parts)+k-6+6*int(s>0)
            changes[index]=(k,piece,mesh)
        # Rotate only the polygonal sampling of the cutter. Same bore
        # centreline and diameter. Avoid folding subpixel triangles on pack.
        phase={'SF-26':.25,'RB22':.25,'A526':.25,'VF-26':0.,'R26':.5}.get(key,0.)
        mills=mill(p,q,s,32,phase)
        for j,part in enumerate(parts):
            if part.name=='Engine cowling' or (part.group==(3 if s<0 else 4)and
                ((key=='MCL40' and part.name=='Cockpit shoulder rail')or
                 (key=='AMR26'and part.name=='AMR26 raised shoulder'))):
                knife=mill(p,q,s,30,0. if s<0 else 1.) if part.name=='AMR26 raised shoulder' else mills
                cuts.setdefault(j,[]).extend(knife)
    for j,tools in cuts.items():
        part=parts[j]
        changes[j]=(13,part,hole(part_mesh(part),tools,part.group*32+8,part.name))
    return {j:(role,item,rebalance(*mesh)) for j,(role,item,mesh) in changes.items()}
