"""Deliver the actual trimmed Halo subassembly to Blender through a binary pipe.

Two cut stations show part of the survival cell and the socket-bearing
shoulders. The exchange STEP remains untouched and contains the full parts.
"""
from argparse import ArgumentParser
import io
import json
from pathlib import Path
import sys
import numpy as np
from forebody_step_join import (CARS,shared,specific,changes,cockpit_layers,
                                identity,labels,digest,read,save)
from forebody_arch import SHELL,BODY,LENS,RAIL,LEG,HOOD,FIN,mass
from forebody_mount import PAD,RING,STUD
from forebody_clevis import broad
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.IMeshTools import IMeshTools_Parameters
from OCP.BRepLib import BRepLib_ToolTriangulatedShape
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.TopAbs import TopAbs_FACE,TopAbs_REVERSED,TopAbs_SOLID
from step import check,shapes

WALL='Cockpit shoulder rail'
RAISED='AMR26 raised shoulder'
PIECES=(SHELL,BODY,LENS,RAIL,LEG,HOOD,FIN,PAD,RING,STUD,WALL)
# Keep the cross-section of the real exterior, not a scale replica.
WINDOWS={SHELL:((-1215.,-382.,501.),(-463.,382.,970.)),
         WALL:((-43.,-443.,501.),(391.,443.,970.))}


def trim_wall(s,tag):
    if tag not in WINDOWS:return s
    low,high=WINDOWS[tag]
    box=BRepPrimAPI_MakeBox(gp_Pnt(*low),gp_Pnt(*high)).Shape()
    op=BRepAlgoAPI_Common(s,box)
    assert op.IsDone(),tag
    result,=shapes(op.Shape(),TopAbs_SOLID)
    check(result)
    assert .001<mass(result)/mass(s)<1.
    return result


def nodes(s,tag,settings):
    quality=BRepMesh_IncrementalMesh(s,settings)
    if not quality.IsDone():raise ValueError('Tessellation failed')
    xyz=[];tri=[];norm=[];cuts=[]
    total=0
    for raw in shapes(s,TopAbs_FACE):
        face=TopoDS.Face(raw)
        loc=TopLoc_Location()
        tess=BRep_Tool.Triangulation_s(face,loc)
        assert tess and tess.NbTriangles()
        BRepLib_ToolTriangulatedShape.ComputeNormals_s(face,tess)
        assert tess.HasNormals()
        tr=loc.Transformation()
        ids=range(1,1+tess.NbNodes())
        vs=np.array([tess.Node(i).Transformed(tr).Coord()for i in ids])
        ns=np.array([tess.Normal(i).Transformed(tr).Coord()for i in ids])
        fs=np.array([tess.Triangle(i+1).Get()for i in range(tess.NbTriangles())],dtype='i')-1
        if face.Orientation()==TopAbs_REVERSED:fs=fs[:,::-1]
        a,b,c=vs[fs].transpose(1,0,2)
        test=np.cross(b-a,c-a)
        if np.sum(test*ns[fs].mean(axis=1))<0:ns*=-1.
        # A plane introduced by the display window gets its own neutral
        # material. Genuine planar CAD end faces retain their base finish.
        plane=bool(tag in WINDOWS and np.min(np.max(np.abs(vs[:,None,:]-np.array(WINDOWS[tag])),axis=0))<1.e-6)
        xyz.append(vs);tri.append(fs+total);norm.append(ns)
        cuts.append(np.full(len(fs),plane,dtype=np.uint8))
        total+=len(vs)
    return np.vstack(xyz),np.vstack(tri),np.vstack(norm),np.concatenate(cuts)


def weld(data,obj):
    xyz,tri,normal,cuts=data
    for eps in (1.e-6,1.e-5,.0001):
        _,ids,inv=np.unique(np.rint(xyz/eps).astype('int64'),axis=0,return_inverse=True,return_index=True)
        v=xyz[ids]
        f=inv.reshape(-1)[tri]
        mask=(f[:,0]!=f[:,1])&(f[:,0]!=f[:,2])&(f[:,1]!=f[:,2])
        f=f[mask]
        edges=f[:,[0,1,1,2,2,0]].reshape(-1,2)
        keys=edges[:,0]*len(v)+edges[:,1]
        rev=edges[:,1]*len(v)+edges[:,0]
        if len(np.unique(keys))==len(keys) and np.array_equal(np.sort(keys),np.sort(rev)):break
    else:raise ValueError(('open',len(v),len(f)))
    a,b,c=(v-v[0])[f].transpose(1,0,2)
    area=np.cross(b-a,c-a)
    vol=float(np.einsum('ij,ij->',a,np.cross(b,c))/6.)
    exact=mass(obj)
    ratio=abs(vol/exact-1.)
    assert vol>0 and ratio<.016,(vol,exact)
    ns=normal[tri[mask]]
    dot=(area*ns.mean(axis=1)).sum(axis=1)
    # Local folds at microscopic intersection curves are resolved in the
    # normal layer. Keep all vertices on the STEP surface.
    fallback=dot<0
    bad_area=float(np.linalg.norm(area[fallback],axis=1).sum()*.5)
    assert bad_area<.00001*np.linalg.norm(area,axis=1).sum(),bad_area
    ns[fallback]*=-1
    assert np.allclose(np.linalg.norm(ns,axis=2),1.,atol=.000001)
    origin=v.mean(axis=0)
    arrays=((v-origin).astype('f'),f.astype('i'),np.rint(32767*ns).astype('int16'),cuts[mask])
    note=dict(exact=exact,mesh=vol,error=ratio,triangles=len(f),vertices=len(v),weld=eps,
              fallbackCount=int(fallback.sum()),fallbackMM2=bad_area,origin=origin.tolist(),
              bounds=np.round(broad(obj),4).tolist(),section=int(cuts[mask].sum()))
    return note,arrays

def tessellate(shape,tag):
    from OCP.BRepTools import BRepTools
    wide=tag in (SHELL,WALL,RAIL,PAD,FIN)
    rates=[(.092,.245,.14,.35),(.061,.18,.09,.31),(.042,.15,.07,.22)] if wide else [
           (.038,.19,.06,.28),(.025,.16,.04,.22),(.016,.125,.03,.18)]
    if tag in (RING,STUD,LENS,BODY):
        rates=[(.013,.11,.023,.19),(.008,.09,.015,.16),(.006,.08,.012,.14)]
    for key,(deflect,angle,inside,inner)in enumerate(rates):
        opt=IMeshTools_Parameters()
        opt.Angle=angle;opt.AngleInterior=inner
        opt.Deflection=deflect;opt.DeflectionInterior=inside
        opt.MinSize=.015
        BRepTools.Clean_s(shape)
        try:note,pack=weld(nodes(shape,tag,opt),shape)
        except (AssertionError,ValueError):
            if key+1==len(rates):raise
        else:
            if note['error']>.0032 and key+1<len(rates):continue
            note['deflection']=deflect
            return note,pack


def model(root,code,verbose=False):
    car=CARS[code]
    parts=shared()+specific(car)
    index=list(identity(parts))
    src=labels(root/(code+'.step'),car)
    files,swaps,targets,extra=changes(root,code,parts)
    layer=cockpit_layers(root,code,parts,files,swaps,targets)
    table=[]
    store={}
    wall=RAISED if code=='AMR26'else WALL
    station=tuple(wall if tag==WALL else tag for tag in PIECES)
    for i,p in enumerate(parts):
        if p.name not in station:continue
        tool=WALL if p.name==wall else p.name
        s=swaps[i] if i in swaps else src[index[i]]
        if verbose:print(code,i,p.name,flush=True)
        solid=trim_wall(s,tool)
        note,pack=tessellate(solid,tool)
        if verbose:print('Mesh',note['triangles'],round(note['error']*100,4),note['fallbackCount'],flush=True)
        side=0 if tool not in (PAD,STUD,RING,FIN,WALL) else int(np.sign(broad(solid)[:,1].mean()))
        note.update(id=i,name=p.name,title=index[i][1],side=side,group=index[i][0])
        if tool in WINDOWS:assert note['section']>0
        if tool in (RAIL,LEG,HOOD,BODY,FIN,RING,STUD,PAD,WALL):assert i in swaps,(p.name,i)
        for suffix,q in zip('vfnc',pack,strict=True):store[str(i)+suffix]=q
        table.append(note)
    for tag in station:
        count=sum(q['name']==tag for q in table)
        if tag==FIN:assert count in (0,2)
        else:assert count==(2 if tag in (STUD,RING,PAD,wall)else 1),(code,tag,count)
    record=dict(code=code,source=files,method=digest(Path(__file__)),layers=layer,parts=table,
                team=car.team,triangles=sum(q['triangles']for q in table))
    return record,store


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('code',choices=CARS)
    ap.add_argument('--inspect',action='store_true')
    a=ap.parse_args()
    assert __debug__
    note,pack=model(a.folder,a.code,a.inspect)
    if a.inspect:print('Ready',a.code,len(note['parts']),note['triangles'])
    else:
        buf=io.BytesIO()
        np.savez(buf,meta=np.frombuffer(json.dumps(note,allow_nan=False).encode(),dtype=np.uint8),**pack)
        sys.stdout.buffer.write(buf.getvalue())
