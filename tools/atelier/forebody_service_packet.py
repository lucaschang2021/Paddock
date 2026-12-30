"""Send actual reopened service solids to Blender, including both machined rails.

The exchange is an in-memory pipe. Neither the tessellations nor the UV
fields require another asset on disk. Keep the former Halo pockets intact.
"""
from pathlib import Path
import io
import json
import sys
import numpy as np
from forebody_vcarb_panel_fit import CODE, KIT, LABEL, verify, digest, read
from forebody_rear_package import CARS, reimport
from forebody_joint_mesh import nodes, weld, IMeshTools_Parameters
from OCP.BRepTools import BRepTools
import forebody_cad_print as film


def finish(solid, housing):
    # The aperture, head and inner six flats are distinct surfaces. Use
    # a smaller chord on the hardware (down to 2.52 mm across corners).
    rates = ((.038,.19,.06,.28),(.025,.16,.04,.22),(.016,.125,.03,.18)) if housing else (
        (.005,.089,.012,.136),(.003,.072,.009,.12),(.002,.05,.005,.088))
    for j,(deflection,angle,inside,inner) in enumerate(rates):
        opt=IMeshTools_Parameters()
        opt.Angle=angle
        opt.AngleInterior=inner
        opt.Deflection=deflection
        opt.DeflectionInterior=inside
        opt.MinSize=.009 if housing else .0008
        BRepTools.Clean_s(solid)
        try:
            row,arrays=weld(nodes(solid,'Service access',opt),solid)
            assert row['section']==0 and row['error']<(.00085 if housing else .00155),row
            assert row['fallbackMM2']<.002,row
        except (AssertionError, ValueError):
            if j+1==len(rates):
                raise
        else:
            row['deflection']=deflection
            return row,arrays


def bead(solid):
    # Trim-free swept B-spline. Evaluate the *reopened* STEP surface
    # directly. Around and along have very different curvature scales.
    from OCP.BRep import BRep_Tool
    from OCP.Geom import Geom_BSplineSurface
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Pnt, gp_Vec
    from step import shapes
    faces=[BRep_Tool.Surface_s(TopoDS.Face(f)) for f in shapes(solid,TopAbs_FACE)]
    side,=[s for s in faces if isinstance(s,Geom_BSplineSurface)]
    assert len(faces)==3 and side.IsUClosed() and not side.IsVClosed()
    a,b,c,d=side.Bounds()
    n,m=88,180
    p,du,dv=gp_Pnt(),gp_Vec(),gp_Vec()
    xy,normal=[],[]
    for y in np.linspace(c,d,m+1):
        for x in np.linspace(a,b,n,endpoint=False):
            side.D1(x,y,p,du,dv)
            xy.append(p.Coord())
            normal.append(du.Crossed(dv).Normalized().Coord())
    q=np.asarray(xy)
    g=np.asarray(normal)
    ids=np.arange((m+1)*n,dtype='i').reshape(-1,n)
    i=ids[:-1].ravel()
    j=np.roll(ids[:-1],-1,axis=1).ravel()
    f=np.concatenate([np.stack(t,axis=1) for t in ((i,j,j+n),(i,j+n,i+n))])
    if np.dot(g[0],q[0]-q[:n].mean(0))<0:
        g*=-1.
        f=f[:,::-1]
    # Use independent normal fans for the planar caps. Weld coincident
    # corners and check every half-edge and signed volume just as for OCC.
    for sign,ring in ((-1,ids[0]),(1,ids[-1])):
        rim=q[ring]
        h=np.cross(rim[1]-rim[0],rim[n//2]-rim[0])
        h/=np.linalg.norm(h)
        assert np.max(abs((rim-rim[0])@h))<.000001
        ix=np.arange(n)+len(q)
        end=np.stack((np.full(n-2,ix[0]),ix[1:-1],ix[2:]),axis=1)
        if sign*np.dot(h,q[-n:].mean(0)-q[:n].mean(0))<0:
            h*=-1.
            end=end[:,::-1]
        q=np.vstack((q,rim))
        f=np.vstack((f,end))
        g=np.vstack((g,np.tile(h,(n,1))))
    row,data=weld((q,f,g,np.zeros(len(f),dtype='u1')),solid)
    assert row['error']<.00155 and row['fallbackCount']==0
    row['rings']=[n,m]
    return row,data


def packet(root):
    source=root/'Checks'/(LABEL+'.json')
    doc=read(source)
    verify(root,doc)
    shapes=reimport(root/doc['file'],CARS[CODE],doc['items'],**KIT)
    from forebody_socket_fit import POCKET
    from forebody_arch import mass
    from forebody_rear_package import volume
    # Reopen the socketed parent as well. The studio records the
    # 1e-7 integral. Machine stock removal uses matched 1e-8 integrals
    # on both sides of the cut, on the complete, untessellated solids.
    prior=read(root/'Checks'/(CODE+'-Sockets.json'))
    parent=reimport(root/prior['file'],CARS[CODE],prior['items'],**POCKET)
    model=film.model(CODE)
    parts,fields=[],{}
    for item in doc['items']:
        solid=shapes[item['local']]
        row,(v,f,n,_)=(bead(solid) if item['part']=='Shoulder service bead' else
                       finish(solid,item['replace']))
        assert abs(row['exact']/item['volume']-1.)<.0000021
        row.update({k:item[k] for k in ('id','local','part','material','group','replace')})
        key=str(row['id'])
        if item['replace']:
            start=1807-683+4*(item['group']-3)
            row['removed']=sum(s['removed'] for s in doc['seats'] if start<=s['local']<=start+1)
            before=parent[item['local']]
            row.update(beforeStudio=mass(before),stock=volume(before),machined=volume(solid))
            assert abs(row['stock']-row['machined']-row['removed'])<.06,row
            fields[key+'paint']=film.print_map(root,CODE,item,model,solid,row,f)
        for t,x in zip('vfn',(v,f,n),strict=True):
            fields[key+t]=x
        parts.append(row)
    recipe={p.name:digest(p) for p in (Path(__file__),Path(film.__file__),
            Path(__file__).with_name('forebody_joint_mesh.py'))}
    return dict(code=CODE,source=doc['sha256'],checks=digest(source),authors=recipe,jobs=parts),fields


if __name__=='__main__':
    assert __debug__
    record,mesh=packet(Path(sys.argv[1]).resolve())
    if sys.argv[2:]==['--inspect']:
        for r in record['jobs']:
            print(r['id'],r['part'],r['triangles'],round(r['error'],7),r['fallbackCount'],r.get('map'))
    else:
        assert len(sys.argv)==2
        buf=io.BytesIO()
        np.savez(buf,manifest=np.frombuffer(json.dumps(record,allow_nan=False).encode(),dtype='u1'),**mesh)
        sys.stdout.buffer.write(buf.getvalue())
