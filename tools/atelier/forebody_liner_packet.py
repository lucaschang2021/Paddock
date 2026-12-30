"""Deliver six already-cut cockpit parts from each installed STEP file.

Use the actual exposed cubic sections and analytic normals, including the
insides of the small machined seats. Register *just* the old triangles on
the independent Track panel. None of the parent scenes need to be saved.
"""
from pathlib import Path
from collections import defaultdict
from hashlib import sha256
import io,sys,json
import numpy as np
from assembly import shared,specific
from forebody_inlay import CARS,CUTS,reimport,read,digest,sources,NAMES
import forebody_inlay
from forebody_cad_print import original
from forebody_panels import category
from geometry import sample
import glb

def panels(root,car,code,jobs):
    doc=read(root/'Checks'/(code+'-Display.json'))
    omit={e['type']:e['omit']for e in doc['cuts']if e['group']==0}
    atlas=iter(glb.panels(car))
    targets={q['id']for q in jobs}
    counts=defaultdict(lambda:[0,0])
    maps=defaultdict(list)
    for i,p in enumerate(shared()+specific(car)):
        m=1
        if p.material in glb.PAINTED or p.name=='Slick'or any(k in glb.PAINTED for _,k in p.lining):
            m+=2*int(bool(sample(p)[2]))+len(p.lining)
        if p.name in NAMES:assert i in targets
        for _ in range(m):
            row=next(atlas)
            if p.group!=0:continue
            kind=category(row)
            tally=counts[kind]
            if i in targets:
                assert p.name in NAMES
                f=np.ascontiguousarray(row.v[:,[0,2,1]],dtype='f')
                f[:,1]*=-1.
                if not maps[kind] or maps[kind][-1][0]!=i:
                    maps[kind].append((i,tally[1],[]))
                maps[kind][-1][2].append(f[row.f])
            tally[0]+=len(row.v)
            tally[1]+=len(row.f)
    assert next(atlas,None)is None
    output=[]
    encounters=[]
    for kind,segments in maps.items():
        spans=[];cuts=omit.get(kind,[])
        for i,start,rows in segments:
            encounters.append(i)
            q=np.vstack(rows)
            bounds=np.array([q.min((0,1)),q.max((0,1))])*1000.
            stop=start+len(q)
            assert all(a>=stop or b<=start for a,b,_ in cuts)
            off=sum(b-a for a,b,_ in cuts if b<=start)
            spans.append(dict(id=i,start=start,end=stop,installed=[start-off,stop-off],
                         bounds=np.round(bounds,4).tolist(),surface=sha256(q).hexdigest()))
        n,m=counts[kind]
        # The original cockpit locator reserves numeric group zero for
        # the isolated carbon camera mounts. Use the ordinary panel path.
        output.append(dict(group='Tub',type=kind if kind=='paint'else int(kind),verts=n,faces=m,spans=spans))
    assert sorted(encounters)==sorted(targets)
    return output


def separate_faces(shape,cloud,limit):
    """Recover a thin return when two distinct faces share straight chords.

    No topology on the STEP solid is changed. Both ends of each chord are
    physical trim points. Evaluate its interior in the UV domain of each
    support surface independently instead of welding both skins into one.
    """
    from collections import Counter
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopLoc import TopLoc_Location
    from OCP.BRep import BRep_Tool
    from OCP.TopoDS import TopoDS
    from OCP.Poly import Poly_Triangle
    from OCP.gp import gp_Pnt2d
    from forebody_cad_print import shapes
    pts,tri,*_=cloud
    inv=np.unique(np.rint(pts/1.e-6).astype('int64'),axis=0,return_inverse=True)[1].reshape(-1)
    f=inv[tri]
    f=f[(f[:,0]!=f[:,1])&(f[:,0]!=f[:,2])&(f[:,1]!=f[:,2])]
    half=f[:,[0,1,1,2,2,0]].reshape(-1,2)
    keys=half[:,0]*len(inv)+half[:,1]
    opposite=half[:,1]*len(inv)+half[:,0]
    if not np.array_equal(np.sort(keys),np.sort(opposite)):raise ValueError('Unpaired boundary')
    ids,counts=np.unique(keys,return_counts=True)
    dup=ids[counts==2]
    if not len(dup) or counts.max()!=2:raise ValueError('Unrecognised chord')
    pair={tuple(sorted(divmod(int(i),len(inv))))for i in dup}
    off=0
    parts=[]
    probes={}
    peak=0.
    assert len(pair)<=32
    for raw in shapes(shape,TopAbs_FACE):
        face=TopoDS.Face(raw)
        loc=TopLoc_Location()
        t=BRep_Tool.Triangulation_s(face,loc)
        inv_face=inv[off:off+t.NbNodes()]
        off+=t.NbNodes()
        found={}
        for u,v in sorted(pair):
            for i in np.flatnonzero(inv_face==u)+1:
                for j in np.flatnonzero(inv_face==v)+1:
                    found[tuple(sorted((int(i),int(j))))]=(u,v)
        if not found:continue
        assert t.HasUVNodes()and loc.IsIdentity()
        geom=BRep_Tool.Surface_s(face)
        tris=[t.Triangle(k+1).Get()for k in range(t.NbTriangles())]
        seen=Counter(tuple(sorted((i,j)))for a,b,c in tris for i,j in ((a,b),(b,c),(c,a)))
        split={}
        for edge,key in found.items():
            if not seen[edge]:continue
            if seen[edge]!=2:raise ValueError('Boundary edges cannot be split independently')
            i,j=edge
            uv=.5*(np.array(t.UVNode(i).Coord())+np.array(t.UVNode(j).Coord()))
            mid=.5*(np.array(t.Node(i).Coord())+np.array(t.Node(j).Coord()))
            real=geom.Value(*uv)
            q=np.array(real.Coord())
            peak=max(peak,float(np.linalg.norm(q-mid)))
            probes.setdefault(key,[]).append(q)
            split[edge]=(real,gp_Pnt2d(*uv))
        if split:parts.append((t,split,tris))
    assert off==len(pts)
    if set(probes)!=pair or any(len(v)!=2 for v in probes.values()):raise ValueError('Not a pair of skins')
    gaps=[float(np.linalg.norm(a-b))for a,b in probes.values()]
    if min(gaps)<.0001 or peak>limit:raise ValueError(('Chord resolution',min(gaps),peak))
    for t,split,tris in parts:
        n=t.NbNodes()
        t.RemoveNormals()
        t.ResizeNodes(n+len(split),True)
        extra={}
        for i,k in enumerate(sorted(split),n+1):
            extra[k]=i
            pos,uv=split[k]
            t.SetNode(i,pos)
            t.SetUVNode(i,uv)
        faces=[]
        for tri in tris:
            a,b,c=tri
            edges=[(a,b,c),(b,c,a),(c,a,b)]
            div=[extra.get(tuple(sorted((u,v))))for u,v,_ in edges]
            count=sum(bool(s)for s in div)
            if count==0:
                faces.append(tri)
            elif count==1:
                j=next(k for k,t0 in enumerate(div)if t0)
                u,v,w=edges[j];s=div[j]
                faces.extend(((u,s,w),(s,v,w)))
            elif count==2:
                j=div.index(None)
                u,v,w=edges[j]
                left,right=div[(j+1)%3],div[(j+2)%3]
                faces.extend(((left,w,right),(u,v,left),(u,left,right)))
            else:
                r,s,l=div
                faces.extend(((a,r,l),(r,b,s),(l,s,c),(r,s,l)))
        assert len(faces)==len(tris)+2*len(split)
        t.ResizeTriangles(len(faces),True)
        for k,tri in enumerate(faces,1):t.SetTriangle(k,Poly_Triangle(*tri))
        t.UpdateCachedMinMax()
    return dict(chords=len(pair),nodes=2*len(pair),gapMM=[min(gaps),max(gaps)],peakMM=peak)


def surface(shape,tag,thin=False):
    from OCP.BRepTools import BRepTools
    from OCP.IMeshTools import IMeshTools_Parameters
    from forebody_joint_mesh import nodes,weld
    from forebody_rear_package import volume
    for error,angle in ((.112,.41),(.094,.32),(.073,.255),(.042,.15)):
        spec=IMeshTools_Parameters()
        spec.Angle=angle
        spec.AngleInterior=angle*1.32
        spec.Deflection=error
        spec.DeflectionInterior=error*1.34
        spec.MinSize=.024
        BRepTools.Clean_s(shape)
        try:
            cloud=nodes(shape,tag,spec)
            if thin:
                count=len(cloud[0])
                note=separate_faces(shape,cloud,error)
                cloud=nodes(shape,tag,spec)
                assert len(cloud[0])==count+note['nodes']
            r,pack=weld(cloud,shape)
            if thin:
                assert not r['fallbackCount']
                r['separation']=note
            extrema(shape,r,cloud)
        except (AssertionError,ValueError):
            if error==.042:raise
            continue
        # Match the tighter integration precision of the assembly receipt.
        r['exact']=volume(shape)
        r['error']=abs(r['mesh']/r['exact']-1.)
        r['deflection']=error
        if r['error']<.0034:return r,pack,cloud
    raise RuntimeError((tag,r['error']))


def extrema(shape,r,cloud):
    # OCCT's analytic box can *miss* a trimmed minimum between islands
    # of a periodic face. Certify any such extremum on its parent surface
    # using the native parameter, not a relaxed placement tolerance.
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopLoc import TopLoc_Location
    from OCP.BRep import BRep_Tool
    from OCP.TopoDS import TopoDS
    from forebody_cad_print import shapes
    pts,tri,*_=cloud
    actual=np.stack((pts.min(0),pts.max(0)))
    kernel=np.array(r['bounds'])
    outside=(actual-kernel)*np.array([[-1.],[1.]])
    # The opposite case also occurs. An extremum on the *uncut* pad
    # can lie outside the fitted part. Recheck via an independent mesh
    # of the trimmed faces at one third of the chordal tolerance.
    if outside.min()<-.18:
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        dup=BRepBuilderAPI_Copy(shape,False,False).Shape()
        test=BRepMesh_IncrementalMesh(dup,.034,False,.198,False)
        assert test.IsDone()
        # BRepBndLib sometimes falls back to the support surface even
        # when a triangulation is available. Read the actual nodes.
        pts2=[]
        for raw in shapes(dup,TopAbs_FACE):
            mesh=BRep_Tool.Triangulation_s(TopoDS.Face(raw),TopLoc_Location())
            pts2.extend(mesh.Node(j+1).Coord()for j in range(mesh.NbNodes()))
        comparison=np.stack((np.min(pts2,0),np.max(pts2,0)))
        diff=np.max(np.abs(comparison-actual))
        if diff>.17:raise ValueError(('unresolved extremum',diff))
        r.update(checkBox=comparison.round(6).tolist(),boxDrift=float(diff))
    flags=np.argwhere(outside>.002)
    refs={}
    for end,axis in flags:
        k=int((np.argmax if end else np.argmin)(pts[:,axis]))
        refs[k]=(int(end),int(axis))
    proofs=[];base=0
    for raw in shapes(shape,TopAbs_FACE):
        if not refs:break
        face=TopoDS.Face(raw)
        mesh=BRep_Tool.Triangulation_s(face,TopLoc_Location())
        for idx in list(refs):
            if idx>=base+mesh.NbNodes():continue
            param=mesh.UVNode(idx-base+1)
            q=np.asarray(BRep_Tool.Surface_s(face).Value(*param.Coord()).Coord())
            dev=float(np.linalg.norm(q-pts[idx]))
            assert dev<.012,(idx,q,dev)
            end,axis=refs.pop(idx)
            proofs.append(dict(point=q.tolist(),node=idx,end=end,axis=axis,distance=dev))
        base+=mesh.NbNodes()
    assert not refs
    r.update(analytic=r['bounds'],bounds=np.round(actual,6).tolist(),witness=proofs)


def paper(model,atlas,span,shape,r,faces,cloud):
    """Original chart over the retained skin. Caps and pocket walls
    inherit only their local island, as in the shoulder assemblies."""
    from OCP.TopAbs import TopAbs_FACE,TopAbs_REVERSED
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    from OCP.BRep import BRep_Tool
    from OCP.Geom import Geom_BSplineSurface
    from forebody_cad_print import wrap,shapes
    from geometry import section_parameters
    p,uv,f=atlas
    k=span['id']
    obj=model[k]
    assert obj.kind=='skin'and not obj.lining
    poles,step,around=obj.data
    sampled=sample(obj)[0]
    n,m=sampled.shape[:2]
    start=int(f[span['start']:span['end']].min())
    ids=slice(start,start+(m+1)*n)
    base=p[ids].reshape(n,m+1,3)*1000.
    assert abs(base[:,:-1]-sampled).max()<.0003,(k,abs(base[:,:-1]-sampled).max())
    grid=uv[ids].reshape(n,m+1,2).astype('d')
    grid[:,:,1]=1-grid[:,:,1]
    assert np.max(abs(grid+grid[:1,:1]-grid[:1]-grid[:,:1]))<1.e-6
    u=np.r_[section_parameters(poles.shape[1],around,obj.section_samples),poles.shape[1]]
    v=np.arange(n)/step
    limit=len(poles)-3
    if obj.seams:
        # The cheek has an actual recessed joint. Copy the refined
        # non-uniform V grid, including the two shoulders of the rebate.
        from track_mould import refine,parameters
        poles,knots=refine(poles,obj.seams,obj.seam_axis)
        v=parameters(tuple(knots),step,tuple(poles[:,:,obj.seam_axis].mean(axis=1)))
    assert len(u)==m+1 and len(v)==n and abs(v[-1]-limit)<1.e-7
    colours=[];jumps=0
    for raw in shapes(shape,TopAbs_FACE):
        facet=TopoDS.Face(raw)
        geom=BRep_Tool.Surface_s(facet)
        tri=BRep_Tool.Triangulation_s(facet,TopLoc_Location())
        count=tri.NbTriangles()
        xy=np.full((count,3,2),-1.,dtype='f')
        if isinstance(geom,Geom_BSplineSurface)and (geom.NbUPoles(),geom.NbVPoles())==poles.shape[1::-1]:
            assert geom.IsUClosed() and tri.HasUVNodes()
            for j,l in ((0,0),(n//2,m//2),(n-1,1)):
                pt=geom.Value(float((u[l]-1)%u[-1]),v[j]).Coord()
                assert np.linalg.norm(sampled[j,l,[0,2,1]]*[1,-1,1]-pt)<.0001
            tri_ids=np.array([tri.Triangle(i+1).Get()for i in range(count)],dtype='i')-1
            if facet.Orientation()==TopAbs_REVERSED:tri_ids=tri_ids[:,::-1]
            channels=np.array([tri.UVNode(i+1).Coord()for i in range(tri.NbNodes())])[tri_ids]
            row,rolled=wrap(channels[:,:,0],u[-1])
            jumps+=rolled
            for j in range(2):
                xy[:,:,j]=np.interp(row,u,grid[0,:,j])+np.interp(channels[:,:,1],v,grid[:,0,j])-grid[0,0,j]
        colours.append(xy)
    pts,tri,*_=cloud
    inv=np.unique(np.rint(pts/r['weld']).astype('int64'),axis=0,return_inverse=True)[1]
    ft=inv.ravel()[tri]
    used=(ft[:,0]!=ft[:,1])&(ft[:,1]!=ft[:,2])&(ft[:,2]!=ft[:,0])
    assert np.array_equal(ft[used],faces)
    answer=np.vstack(colours)[used]
    good=answer[:,0,0]>=0
    q=answer[good]
    assert len(q)>0 and q.min()>=0 and q.max()<=1
    stretch=float(np.ptp(q,axis=1).max())
    assert stretch<.088,stretch
    r['map']=dict(shell=int(good.sum()),join=jumps,span=stretch)
    return answer


def packet(root,code):
    car=CARS[code]
    note=root/'Checks'/(code+'-Inlay.json')
    doc=read(note)
    path=root/doc['file']
    assert doc['sha256']==digest(path)and doc['code']==code
    assert doc['source']==sources(root,code)and doc['pairs']==24 and doc['maxIntersection']<=.001
    assert forebody_inlay.signed(doc)
    selected=[q for q in doc['items']if q['part']in NAMES]
    assert len(selected)==6 and all(q['group']==0 for q in selected)
    bodies=reimport(path,car,doc['items'],**CUTS)
    include=panels(root,car,code,selected)
    jobs=[];pack={}
    material=original(root,code,0)
    model=shared()+specific(car)
    faces={r['id']:r for q in include if q['type']=='paint'for r in q['spans']}
    for q in selected:
        k=q['id']
        shape=bodies[q['local']]
        r,(v,f,n,_),cloud=surface(shape,q['part'],code=='R26'and k in (694,695))
        if k in faces:pack[str(k)+'uv']=paper(model,material,faces[k],shape,r,f,cloud)
        assert abs(r['exact']/q['volume']-1)<.0000021 and not r['section'],(code,k,r)
        r.update(id=k,part=q['part'],group=0,title=q['title'],source='Inlay')
        jobs.append(r)
        for col,a in zip('vfn',(v,f,n),strict=True):pack[str(k)+col]=a
    report=dict(code=code,source=doc['sha256'],checks=digest(note),
                script=digest(Path(__file__)),jobs=jobs,panels=include,shift=-car.front*.001)
    pack['manifest']=np.frombuffer(json.dumps(report,allow_nan=False).encode(),dtype='u1')
    return report,pack


if __name__=='__main__':
    root=Path(sys.argv[1])
    for key in sys.argv[2:]:
        if key not in CARS:continue
        record,archive=packet(root,key)
        if '--inspect'in sys.argv:
            print(key,[(p['type'],p['verts'],p['faces'])for p in record['panels']],
                  sum(q['triangles']for q in record['jobs']),
                  sum(q['fallbackCount']for q in record['jobs']),
                  max(q['error']for q in record['jobs']),flush=True)
        else:
            assert len(sys.argv)==3
            out=io.BytesIO()
            np.savez(out,**archive)
            sys.stdout.buffer.write(out.getvalue())
