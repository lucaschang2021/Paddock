"""Dimensional and clearance checks for the Track forebody, units mm.

This is a fitted exterior model. RV envelopes use an estimated installation,
never certify regulation compliance. Keep the signed-off data and the new
measurements separate. Use e.g. python forebody_checks.py <report.json>.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import os

os.environ.setdefault('ATELIER_SERIES','track')
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
import numpy as np
from assembly import shared as common
from compact_faces import display_faces
from contacts import points
from geometry import sample
from grid import GRID
from sculpt import part_mesh
from track_body import race_parts
from track_bridge_check import NOSE,LEG,SHOE,embed
from track_links_check import ray_hits
from track_mould import spline,basis,refine
from track_nose_check import section_curve,stroke,section_report,tessellated,photo,nose_faces,depths,STATIONS
from track_nose_volume import nose_frame,halfplanes,XC,GROUND
from track_root_check import REFERENCE,survey,join_check,verify_seats,shoulder
from track_wheels import mount
from white_kinematics import Rig
from white_motion_check import pairings
from forebody_mould import use
from forebody_lower import FORELEG,EXTENSION
from forebody_sight import measure,measure_glb

def placed(car,state):
    with use(state):
        return mount(race_parts(car))

def skin(ps):
    return next(p for p in ps if p.name==NOSE)



def envelope(normals,half,lo,hi,upper_r,lower_r,roof,belly):
    """Circular crown and keel, with common tangent at the corner arcs."""
    z,y=np.abs(normals[:,0]),normals[:,1]
    h=np.empty((len(half),len(y)))
    for sign,level,fillet,radius in ((1.,hi,upper_r,roof),(-1.,lo,lower_r,belly)):
        use=y*sign>=0
        l,zr=np.abs(y[use]),z[use]
        span=half-fillet
        zeta=span/(radius-fillet)
        vert=(radius-fillet)*np.sqrt(1.-zeta*zeta)
        off=(level*sign-radius)[:,None]
        h[:,use]=np.where(zr<zeta[:,None],np.broadcast_to(radius,level.shape)[:,None]+off*l,
                           fillet+span[:,None]*zr+(off+vert[:,None])*l)
    return h


def spline_at(net,x,knots=None):
    k=spline(len(net)) if knots is None else knots
    arr=np.linspace(k[0],k[-1],1024)
    v=net[:,0,0]
    xx=basis(k,arr)[0]@v
    t=np.interp(x,xx,arr)
    for _ in range(4):
        w,r=basis(k,t)
        t-=((w@v)-x)/(r@v)
    a=(basis(k,t)[0]@net.reshape(len(net),-1)).reshape(-1,32,3)
    assert abs(a[:,0,0]-x).max()<.0001
    return a

def gauge(c,part,dk=1.5):
    net,knots=refine(part.data[0],part.seams)
    xa=nose_frame(c)
    x=np.unique(np.r_[np.linspace(xa,XC-875.,round((XC-875.-xa)/dk)+1),min(-1652.,c.front-5),-1652.,c.front, -1152.])
    for seam,width,_ in part.seams:
        x=np.unique(np.r_[x,np.linspace(seam-.61*width,seam+.61*width,79)])
    x=x[(x>=xa)&(x<=XC-875.)]
    bands=spline_at(net,x,knots)
    q,k=section_curve(bands[:,:,1:])
    low,high=q[:,:,0].min(axis=1),q[:,:,0].max(axis=1)
    width=q[:,:,1].max(axis=1)
    xref=XC+np.array([-2030,-1330,-875])
    hmin=np.interp(x,xref[::2],[300.,415.])
    wmin=np.interp(x,xref,[134.,190.,245.])
    wmax=np.interp(x,[c.front-1300.,XC-1830.,XC-1015.,XC-400.],[150.,200.,265.,400.])
    floor=np.interp(x,[c.front-1000.,XC-1830.,XC-875.],[125.,225.,195.])+GROUND
    ceiling=np.minimum(645.,np.sqrt(5500.**2-(x-XC+1000.)**2)-4853.)+GROUND
    n=halfplanes(128)[0]
    u=(high+low-hmin)*.5
    R=np.interp(x,xref[::2],[400.,2500.])
    need=envelope(n,wmin,u,u+hmin,50.,50.,R,2500.)
    # Limit peak memory on machines that are baking textures concurrently.
    offer=np.vstack([(chunk[:,:,::-1]@n.T).max(axis=1) for chunk in np.array_split(q,12)])
    short=(offer-need).min(1)
    radius=1./k.max(1)
    core=dict(H=high-low-hmin,W=width-wmin,Full=short,ground=low-floor,roof=ceiling-high,width=wmax-width,radius=radius,negative=k.min(1)*1000.)
    return {k:round(float(v.min()),3)for k,v in core.items()},{k:int(x[v.argmin()])for k,v in core.items()}


def changed_indices(ps,qs):
    def equal(a,b):
        assert (a.name,a.kind,a.group,a.material,a.lining,a.seams)==(b.name,b.kind,b.group,b.material,b.lining,b.seams),a.name
        return all((np.array_equal(x,y) if not isinstance(x,np.ndarray) else np.allclose(x,y,rtol=0.,atol=1.e-8)) for x,y in zip(a.data,b.data,strict=True))
    return [i for i,(a,b) in enumerate(zip(ps,qs,strict=True)) if not equal(a,b)]


def mesh_verify(piece,closed=False):
    v,f=part_mesh(piece)
    assert np.all(np.isfinite(v)) and f.max()<len(v)
    def score(q,g):
        x=q[g,:3]
        a=np.cross(x[:,1]-x[:,0],x[:,2]-x[:,0])
        dot=(a*q[g,3:6].mean(axis=1)).sum(axis=1)
        assert np.all(dot>0.),(piece.name,'winding',int(np.sum(dot<=0.)),dot.min())
        return float(np.linalg.norm(a,axis=1).min()*.5)
    raw=score(v,f)
    if closed:
        import trimesh
        m=trimesh.Trimesh(vertices=v[:,:3],faces=f)
        assert m.is_volume and m.is_watertight and m.is_winding_consistent,piece.name
    source=v.astype('f')
    packed=np.rint(np.column_stack((source[:,:3]*8,source[:,3:6]*32767,source[:,6]))).astype('<i2')
    kept=display_faces(packed,f,source)
    q=packed.astype('d')/[8.,8.,8.,32767.,32767.,32767.,1.]
    mobile=score(q,kept)
    return dict(name=piece.name,rawArea=raw,mobileArea=mobile,faces=len(f),mobileFaces=len(kept))


def validate_solid(car,p):
    from step import build,check
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    from assembly import offset
    s=build(p,offset(car,p.group))
    vol=check(s)
    si=BOPAlgo_CheckerSI()
    si.AddArgument(s)
    si.SetLevelOfCheck(5)
    si.SetRunParallel(False)
    si.SetNonDestructive(True)
    si.Perform()
    assert not si.HasErrors(),(p.name,'solver error')
    n=si.DS().Interferences().Extent()
    assert not n,(p.name,'self-intersections',n)
    return round(float(vol),4)


def sample_layers(ps):
    rows=[]
    for p in ps:
        if p.name not in (NOSE,LEG,SHOE,'Main plane','First flap','Trim flap',
                           'Central flap housing','Flap actuator'):continue
        v,f=part_mesh(p)
        if p.name=='Flap actuator' and abs(v[:,2].mean())>150.:continue
        source=v.astype('f')
        q=np.rint(np.column_stack((source[:,:3]*8,source[:,3:6]*32767,source[:,6]))).astype('<i2')
        g=display_faces(q,f,source)
        rows.append((p,(v[:,:3],f),(q[:,:3].astype(float)/8.,g)))
    return rows

def bridges(c,ps):
    rows=sample_layers(ps)
    result={}
    for i,version in enumerate(('mesh','compact'),1):
        guides=embed(rows,i,'First flap' if c.id in ('mercedes','aston_martin') else 'Main plane')
        travel=stroke(c,rows,i) if any(p.name=='Central flap housing' for p,*_ in rows) else []
        shell,a,b=next(row for row in rows if row[0].name==NOSE)
        v,f=[a,b][i-1]
        norms=part_mesh(shell)[0][:,3:6]
        dim=sample(shell)[0].shape
        faces=nose_faces(c,(v,f),norms,(dim[0]+len(shell.lining))*dim[1])
        limits=tessellated(c,shell,v)
        result[version]=dict(pylons=guides,actuator=travel,faces=faces,limits=limits)
    return result


def travel(c,parts,stops=25):
    subset=[p for p in parts if p.group in (1,2) or p.name==NOSE]
    v,f,ids=points(c,subset)
    v=v[:,:3].copy()
    shell=[v[np.unique(f[ids==i])] for i in range(len(subset))]
    stats=[(p.name,p.group,len(q),q.min(0),q.max(0))for p,q in zip(subset,shell)]
    rig=Rig(c,subset,stats)
    tags=np.array(rig.group)[ids]
    reference=pairings(v,f,ids,tags)
    contacts=[]
    for i,t in enumerate(np.linspace(0.,1.,stops)):
        u=t*t*(3.-2.*t)
        a,b=rig.forward*u,rig.aft*u
        current=rig.apply(v,f,ids,a,b)
        pairs=pairings(current,f,ids,tags) if i else reference
        if pairs-reference:
            raise ValueError((c.code,i,[(subset[r].name,subset[k].name) for r,k in pairs-reference]))
        contacts.append(sorted([list(e) for e in pairs]))
    return dict(stops=[float(rig.forward),float(rig.aft)],poses=len(contacts),
                newContacts=0,contactCounts=[len(q)for q in contacts],
                contactTrace=sha256(json.dumps(contacts,sort_keys=True).encode()).hexdigest())


def static_pairs(c,parts,changed):
    """Two-sided surface intersection test at build position, before and after."""
    full=parts+common()
    mesh=[]
    for p in full:
        V,F=points(c,[p])[:2]
        mesh.append((np.ascontiguousarray(V[:,:3]),F))
    bounds=np.array([(v.min(0),v.max(0)) for v,f in mesh])
    pairs=set()
    def crosses(a,b):
        (v,f),(x,g)=mesh[a],mesh[b]
        ia=np.all(x[g].max(1)>=bounds[a,0],axis=-1)&np.all(x[g].min(1)<=bounds[a,1],axis=-1)
        if not np.any(ia):return False
        tri=v[f]
        ok=np.all(tri.max(1)>=bounds[b,0],axis=1)&np.all(tri.min(1)<=bounds[b,1],axis=1)
        if not np.any(ok):return False
        p,q=v[f[ok][:,[0,1,1,2,2,0]].reshape(-1,2)].transpose(1,0,2)
        d,_=ray_hits(x,g[ia],p,q-p)
        return bool(np.any(d<1.))
    tried=set()
    for i in changed:
        overlap=np.all(bounds[:,1]>=bounds[i,0],axis=1)&np.all(bounds[:,0]<=bounds[i,1],axis=1)
        for j in np.flatnonzero(overlap):
            key=tuple(sorted((int(i),int(j))))
            if i==j or key in tried:continue
            tried.add(key)
            if crosses(i,j) or crosses(j,i):pairs.add(key)
    return set(' / '.join(str(i)+' '+full[i].name for i in key)for key in pairs),len(tried)


def attachment(c,original,ps):
    from track_nose_check import ROOT_COVERS
    def valid(p):
        return (p.name==NOSE or p.name in ROOT_COVERS or
               (p.name in ('Upper wishbone','Pull rod','Push rod') and
                p.data[0][0,:,0].mean()<0. and abs(p.data[0][0,:,2].mean())>120.))
    parts=[p for p in ps if valid(p)]
    assert len(parts)==9
    # Use the exact shift along the original shaft. The last ring
    # at the upright and all running gear remain in the same place.
    for a,b in zip(original,ps,strict=True):
        if valid(b) and b.name in ('Upper wishbone','Pull rod','Push rod'):
            u,v=a.data[0],b.data[0]
            assert np.allclose(u[-1],v[-1],rtol=0.,atol=1.e-9)
            run=(FORELEG if b.name=='Upper wishbone' else EXTENSION)[c.id]
            assert abs(abs((u[0]-v[0])[:,2].mean())-run)<1.e-7
    return shoulder([(v[:,:3],f)for v,f in map(part_mesh,parts)],[p.name for p in parts],
                    extension=max(FORELEG[c.id],EXTENSION[c.id]))


def contour(c,p):
    ref=REFERENCE['cars'][c.code.replace(' ','-')]
    top=survey(c,p,ref)
    net=skin(p)
    post=next(m for m in p if m.name=='Halo post')
    mount=next(m for m in p if m.name=='Nose camera')
    body=sample(net)[0]
    axis=body[:,body.shape[1]//4]
    axis=axis[np.argmin(axis[:,0]):]
    foot=sample(post)[0]
    leading=foot[np.arange(len(foot)),np.argmin(foot[:,:,0],axis=1)]
    def rise(grid):
        return grid[...,1]-np.interp(grid[...,0],axis[:,0],axis[:,1])
    at=rise(leading)
    first=next(i for i,h in enumerate(at) if h>24.)
    assert np.min(np.diff(at[:first+1]))>0.
    seek=np.interp([3.,18.],at[:first+1],leading[:first+1,0])
    blade_angle=float(np.degrees(np.arctan((seek[1]-seek[0])/15.)))
    cap=sample(mount)[0]
    top['legDeg']=round(blade_angle,3)
    top['plinthMM']=round(float(rise(cap).max()),3)
    top['plinthLeadMM']=round(float(seek[0]-cap[:,:,0].min()),3)
    top['stationsMM']=list(STATIONS)
    top['noseMM']=depths(net.data[0]).round(3).tolist()
    return top


def verify(c,*,sweep=True,solid=True,pairs=False,glbs=None):
    from track_root_check import SECTIONS
    original=placed(c,'detail')
    ps=placed(c,'volume')
    changed=changed_indices(original,ps)
    shells=skin(original),skin(ps)
    assert all(ps[i].group in (0,1,6,7,8,9) for i in changed)
    rear=shells[0].data[0][:,0,0]>=-532.
    assert np.array_equal(shells[0].data[0][rear],shells[1].data[0][rear])
    upper=[next(p for p in case if p.name=='Halo') for case in (original,ps)]
    from forebody_correction import calibrated
    bar,hoop=(u.data[0] for u in upper)
    if c.id=='mercedes' and calibrated():
        # Only the central nine ring heights can change. No squeezing
        # or movement of either aft arm or mount is permissible.
        expected=bar.copy()
        expected[5:14,:,1]-=np.array([3,7,13,18,18,18,13,7,3])[:,None]
        assert np.array_equal(hoop,expected)
    else:assert np.array_equal(bar,hoop)
    sections=section_report(c,shells[1])
    margins,limits=gauge(c,shells[1])
    assert min(margins[k] for k in ('Full','ground','roof','width','negative'))>0.,margins
    assert margins['radius']>45.
    assert sections['radius950']>=20. and sections['radiusXA']>=45.
    assert sections['minimumCurvaturePerM']>0. and sections['flankAngleDeg']<.0001
    assembly=bridges(c,ps)
    for label,test in assembly.items():
        assert test['faces']['zero']==test['faces']['reversed']==0
        assert test['faces']['minAreaMM2']>0.
    for test in (sections,assembly['mesh']['limits'],assembly['compact']['limits']):
        assert min(test[k] for k in ('reach','clearanceFront','minimumCover','side','keel','crown'))>.25,(c.id,test)
    seat=verify_seats(c,original,ps)
    sleeves=attachment(c,original,ps)
    old,new=[contour(c,state)for state in (original,ps)]
    assert new['plinthLeadMM']<old['plinthLeadMM']
    assert new['depth'][5]>old['depth'][5]
    camera=photo(c,*shells)
    sight=measure(c,ps)
    if glbs:
        model=glbs/(c.code.replace(' ','-')+'.glb')
        target=measure_glb(c,model)
        for name in ('misses','blocked','intrusionPx'):
            assert sight[name]==target[name],(c.code,name)
    assert sight['newLeaksPx']==sight['newBlocksPx']==0,(c.code,sight)
    report=dict(model=c.code,team=c.id,stationXF=SECTIONS,prior=old,now=new,
                assembly=assembly,sleeves=sleeves,seating=seat,activeParts=join_check(c,ps),
                camera=camera,dimensions=sections,limits=margins,controllingX=limits,sight=sight)
    if pairs:
        a,n=static_pairs(c,original,changed)
        b,m=static_pairs(c,ps,changed)
        report['contact']=dict(oldCount=len(a),count=len(b),tested=[n,m],added=sorted(b-a),released=sorted(a-b))
    if sweep:
        report['sweep']=travel(c,ps)
    details=[]
    for i in changed:
        piece=ps[i]
        status=mesh_verify(piece,closed=True)
        status.update(index=i,group=piece.group)
        if solid:status['volumeMM3']=validate_solid(c,piece)
        details.append(status)
    report['parts']=details
    return report


def number(v):
    if isinstance(v,np.ndarray):return v.tolist()
    if isinstance(v,np.generic):return v.item()
    raise TypeError(type(v))


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--preview',action='store_true',help='omit OCP and wing motion')
    p.add_argument('--contacts',action='store_true')
    p.add_argument('--glb',type=Path)
    p.add_argument('--only',nargs='+')
    args=p.parse_args()
    records={}
    for c in GRID:
        code=c.code.replace(' ','-')
        if args.only and code not in args.only:continue
        m=verify(c,sweep=not args.preview,solid=not args.preview,pairs=args.contacts,glbs=args.glb)
        print(code,len(m['parts']),round(m['now']['depth'][5],2),
              m['sight']['missPx'],m['sight']['blockedPx'],flush=True)
        records[code]=m
    assert len(records)==len(args.only or GRID)
    args.output.write_text(json.dumps(records,ensure_ascii=False,indent=1,default=number,allow_nan=False),encoding='utf8')
