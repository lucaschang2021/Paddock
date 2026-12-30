"""Separate B-spline wall inserts for the ten photographed roll-hoop passages.

Use the mounted mesh as an occluder. Keep all exterior controls and preserve
two derivatives at both ends of the substituted lining. The side crops have
limited resolution. This study never replaces the measured source library.
"""
from pathlib import Path
import argparse
from hashlib import sha256
import copy
import io
import json
import os
import sys

os.environ.setdefault('ATELIER_SERIES','track')
import numpy as np
from registration import GRID,parts
from track_intake_check import REFERENCES
from track_projection import side_lens
from scipy.ndimage import label,binary_fill_holes
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
from track_intake import WAIST,_bridge,PROFILES
from geometry import Assembly,periodic
from sculpt import part_mesh
from forebody_joint_plate import sha,get as load

# Cropped from the actual backgrounds, relative to REFERENCES. Clockwise in
# the photographic plane. The expected sampling uncertainty is 1-2 px.
TARGET = {
    'W17':[(.3, 2.8), (1.5, 1.4), (10.8, .1), (10.9, 7.6), (10.4, 9.7), (9.3, 10.9), (1, 12.9), (.4, 11.9)],
    'SF-26':[(.7, 12), (1.7, 8.5), (5, 4.9), (10.3, 1.5), (13.7, .4), (15.6, 1.1), (17, 4.1), (17.8, 18.5), (5.4, 18.6), (2.3, 16.6)],
    'MCL40':[(.3, 3.6), (1.1, 1.6), (3.5, .3), (8.7, .2), (7.5, 7.1), (4.5, 7.2), (1.9, 6.1)],
    'RB22':[(.5, 6.6), (.5, 2.4), (1.2, .6), (8.7, .4), (8.6, 2.3), (7.8, 3.7), (4, 7.6), (1.4, 7.9)],
    'AMR26':[(.6, 4), (2.9, 1.1), (4.4, .5), (5, 8.1), (4.3, 11.5), (3, 11.4), (1.3, 9.3)],
    'A526':[(.2, 13.4), (.6, 3.7), (1.3, 1.2), (2.5, .1), (5, .3), (6.3, 2), (6.9, 12.6), (6.5, 13.1)],
    'FW48':[(0, 6.9), (1.2, 3.1), (3.8, 1.2), (7.4, .3), (11.5, .2), (11.6, 4.3), (9.9, 6.8), (7.9, 7.6), (.2, 7.8)],
    'VF-26':[(.3, 6.7), (.7, 1.9), (1.8, .5), (9.8, .3), (11.5, 1.7), (13.5, 4.3), (13.9, 6.9)],
    'R26':[(.3, .4), (7.9, .5), (7.7, 2.2), (6.3, 4.9), (4.2, 6.6), (.5, 6.8)],
    'MAC-26':[(.1, 6.6), (3.4, 1.7), (4.6, .4), (5.6, .2), (5.9, 8.3), (1.4, 9.7), (.5, 9)],
}


def bridge(c):
    a=Assembly();a.group=5
    _bridge(a, c, np.asarray(WAIST[c.id], float), PROFILES[c.id].intake[1], c.cooling[1])
    return a.pieces[0]

def keys(v):
    x, y, z=np.rint(v[:, :3]*8).astype(np.int64).T
    return ((x+32768)<<32)+((y+32768)<<16)+z+32768


def camera(c, study):
    code=c.code.replace(' ', '-')
    a=load(study/'WheelTrace.json')['cars'][code]
    b=load(study/'WheelCamera.json')['cars'][code]
    for edge in ('front', 'rear'):
        a[edge]=b['probes'][edge]['fitted']
    return side_lens(c, a), a

def mapseat(c, study, v, t, draw=8):
    (u, o, back, k), a=camera(c, study)
    l, r, x, y, front, area=REFERENCES.get(c.id, (501, 76, 509, 92, 532, 0))
    xx, yy, xe, ye=l-15, r-15, x+18, y+15;s=draw
    img=(v@u.T+o)[t]
    active=((img.max(1)>=[xx, yy]) & (img.min(1)<=[xe, ye])).all(1)
    yy0, xx0=np.mgrid[yy*s:ye*s, xx*s:xe*s]
    pix=(np.stack((xx0, yy0), -1)+.5)/s
    start=((pix.reshape(-1, 2)-o)@u/k**2+back*4000.).astype('f', order='C')
    rays=np.broadcast_to(-back, start.shape).copy().astype('f', order='C')
    scene=EmbreeScene()
    mesh=TriangleMesh(scene, np.ascontiguousarray(v, dtype='f'), np.ascontiguousarray(t[active], dtype='i'))
    hit=scene.run(start, rays, output=1)['primID']
    solid=(hit>=0).reshape(xx0.shape)
    islands, n=label(binary_fill_holes(solid)&~solid)
    out=[]
    for i in range(1, n+1):
        mask=islands==i
        clear=pix[mask]
        if len(clear)<s*s:continue
        box=np.r_[clear.min(0)-.5/s, clear.max(0)+.5/s]
        delta=box-np.array([l, r, x, y])
        out.append((mask, dict(box=box.tolist(), delta=delta.tolist(), area=len(clear)/s**2, ratio=len(clear)/s**2/max(area, 1))))
    return out, pix


def solve(c, original, uv, o):
    code=c.code.replace(' ', '-')
    data=original.data[0].copy()
    ref=np.array(REFERENCES[c.id][:2])+np.array(TARGET[code])
    theta=np.arange(64)*(2*np.pi/64)
    axes=np.stack([np.cos(theta), np.sin(theta)], axis=1)
    w=periodic(17, 4)[0][:25]
    b=periodic(16, 5)[0]
    gain=np.array([0, 0, .59, 1, .59, 0, 0]+[0]*10, float)
    if code in ('AMR26', 'VF-26'):
        gain[2:5]=[0, 1, 0]
    base=(w@data.reshape(17, -1)).reshape(len(w), 16, 3)
    points=(b@base)@uv.T+o
    target=(ref@axes.T).max(0)
    def surface(pts):
        return np.min(np.max(pts@axes.T, 1), 0)
    start=surface(points)
    shift= (start-target)@axes*2/len(axes)
    # Limit common motion. The upper register of the A526 cannot move with
    # the entire difference between wheel registrations.
    mag=np.linalg.norm(shift)
    retain=np.clip(mag-.88, 0., None)*shift/max(mag, .01)
    goal=target+axes@retain
    influence=(w@gain)[:, None, None]
    split=np.roll(np.eye(16), 1, axis=0)-np.eye(16)
    diff=split@split
    delta=np.zeros((16, 2))
    for j in range(12):
        projected=points+influence*(b@delta@uv[:, :2].T)[None]
        support=projected@axes.T
        axial=support.max(1).argmin(0)
        sides=support[axial, :, np.arange(len(axes))].argmax(1)
        values=support[axial, sides, np.arange(len(axes))]
        jac=np.einsum('ni,nj->nij', b[sides]*influence[axial, 0, 0, None], axes@uv[:, :2]).reshape(len(axes), -1)
        A=np.vstack([jac, .125*np.kron(diff, np.eye(2)), .063*np.eye(32)])
        rhs=np.r_[goal-values+jac@delta.ravel(), np.zeros(64)]
        step=np.linalg.lstsq(A, rhs, rcond=None)[0].reshape(16, 2)
        delta+=.53*(step-delta)
        delta/=np.maximum(1, np.linalg.norm(delta, axis=1, keepdims=True)/(2.9 if code in ("AMR26", "VF-26") else 4.8))
    updated=copy.deepcopy(original)
    updated.data[0][:, :, :2]+=delta[None]*gain[:, None, None]
    return updated, delta, ref

def check_grid(p,f,verts,g):
    tri=p[f]
    lo,hi=tri.min((0,1))-.12,tri.max((0,1))+.12
    other=verts[g]
    zone=((other.max(1)>=lo)&(other.min(1)<=hi)).all(1)
    def trace(fixed,fc,moving,idx):
        if not len(idx) or not len(fc):return 0
        scene=EmbreeScene()
        mesh=TriangleMesh(scene,np.ascontiguousarray(fixed,dtype='f'),np.ascontiguousarray(fc,dtype='i'))
        edges=np.unique(np.sort(np.stack((idx,np.roll(idx,-1,axis=1)),axis=2).reshape(-1,2),axis=1),axis=0)
        a=moving[edges[:,0]]
        d=moving[edges[:,1]]-a
        r=scene.run(np.ascontiguousarray(a,dtype='f'),np.ascontiguousarray(d,dtype='f'),output=1)
        return int(((r['primID']>=0)&(r['tfar']<=1.00001)).sum())
    return trace(verts,g[zone],p,f)+trace(p,f,verts,g[zone])


def polygon(target, grid):
    field = np.zeros(grid.shape[:2], bool)
    x, y = grid[:,:,0], grid[:,:,1]
    for a,b in zip(target, np.roll(target,-1,axis=0)):
        if a[1] != b[1]:
            field ^= ((a[1]>y)!=(b[1]>y)) & (x<a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1]))
    return field


def outward(poles):
    # Analytic cross-product field on both sides of each loop. A reversal
    # or a pole singularity is not acceptable at a polished joint.
    a, da = periodic(17,9)
    b, db = periodic(16,8)
    def grid(s):
        return (s@poles.reshape(17,-1)).reshape(len(a),16,3)
    cross = np.cross(db@grid(a), b@grid(da))
    area = np.linalg.norm(cross,axis=-1)
    assert np.min(area)>1.e-8
    return cross/area[...,None], area


def model(c, study):
    (uv,origin,_,_),photo = camera(c,study)
    original = bridge(c)
    changed,delta,outline = solve(c,original,uv,origin)
    for old,new in zip(original.data[0][[0,1]+list(range(5,17))],
                       changed.data[0][[0,1]+list(range(5,17))]):
        assert np.array_equal(old,new)
    a,b = [part_mesh(p) for p in (original,changed)]
    assert len(a[0]) == len(b[0]) == 1696 and np.array_equal(a[1],b[1])
    assert np.array_equal(a[0][:32],b[0][:32])
    assert np.array_equal(a[0][576:],b[0][576:])
    # The lining is exactly nineteen rows, with its shared endpoints
    # repeated for the paint on the exterior.
    assert (a[0][:608,6]==160).all() and (a[0][608:,6]==163).all()
    assert np.array_equal(a[0][576:608,:3],a[0][608:640,:3])
    return a,b,original,changed,outline,photo


def lining(xyz):
    return np.stack([xyz[:608,:3],xyz[:608,3:6]]).astype('<f4',order='C')


def inspect(c,raw,study):
    import trimesh
    code = c.code.replace(' ','-')
    a,b,original,changed,outline,photo = model(c,study)
    assert sha(study.parent.parent/'shared/reference'/photo['file']) == photo['sha256']
    v,t,_ = parts(raw,c)
    mask = np.isin(keys(v),keys(a[0].astype('f')))
    assert mask.sum()==1696
    includes = mask[t]
    assert includes.any(1).sum()==includes.all(1).sum()==3264
    t = t[~includes.all(1)]
    delta = np.linalg.norm(b[0][:,:3]-a[0][:,:3],axis=1)
    faces = a[1][(delta[a[1]]>1.e-6).any(1)]
    assert faces.max()<608
    old,area0 = outward(original.data[0])
    new,area1 = outward(changed.data[0])
    dot = float((old*new).sum(-1).min())
    assert dot>.70 and (area1/area0).min()>.45,(code,dot,(area1/area0).min())
    scores = []
    for xyz,f in (a,b):
        pv = xyz[:,:3].astype('f')
        qv = np.rint(pv*8)/8.
        for vertices in (pv,qv):
            active = trimesh.Trimesh(vertices=vertices, faces=f, process=True)
            assert active.is_volume and active.is_watertight and active.body_count==1 and active.euler_number==0
            assert check_grid(vertices,faces,v,t)==0, (code,'moving surface met an adjoining piece')
        holes,grid = mapseat(c,study,np.vstack([v,qv]),np.vstack([t,f.astype('i')+len(v)]))
        assert len(holes)==1,code
        visible,score = holes[0]
        target = polygon(outline,grid)
        score.update(mismatch=float((target^visible).sum())/64,
                     referenceArea=float(target.sum())/64, edge=max(abs(x) for x in score['delta']))
        scores.append(score)
    assert scores[1]['mismatch']<scores[0]['mismatch'] and .8<scores[1]['ratio']<1.2
    assert scores[1]['edge']<=scores[0]['edge']+.125
    print('Port',code,*(round(x['mismatch'],3) for x in scores),
          'mm',round(float(delta.max()),3),'normal',round(dot,4),flush=True)
    row = dict(before=scores[0],after=scores[1],outline=outline.tolist(),photo=photo['file'],
               sha=photo['sha256'],y=photo['offset'],maximumMM=float(delta.max()),
               activeFaces=len(faces),minNormalDot=dot,contactsOnEditedStrip=0,
               lining={key:sha256(lining(pair[0]).tobytes()).hexdigest()
                       for key,pair in [('stock',a),('insert',b)]},
               centreMM=changed.data[0][3,:,:2].mean(0).tolist())
    return row,changed


def reread(path,results):
    from OCP.gp import gp_Dir,gp_Lin
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TopAbs import TopAbs_SOLID,TopAbs_FACE
    from step import point,check,shapes
    reader=STEPControl_Reader()
    assert reader.ReadFile(str(path))==IFSelect_RetDone and reader.TransferRoots()==1
    imported=reader.OneShape()
    items=list(shapes(imported,TopAbs_SOLID))
    assert len(items)==10
    for solid,(code,row) in zip(items,results.items(),strict=True):
        assert len(list(shapes(solid,TopAbs_FACE)))==1
        value=check(solid)
        assert abs(value-row['volumeMM3'])<1.e-6*value
        walk=IntCurvesFace_ShapeIntersector()
        walk.Load(solid,1.e-6)
        def probe(x,y):
            line=gp_Lin(point(x+row['offsetMM'],y,0.),gp_Dir(0.,-1.,0.))
            walk.Perform(line,-170.,170.)
            assert walk.IsDone()
            return walk.NbPnt()
        x,y=row['centreMM']
        assert probe(x,y)==0 and probe(x,666.25)==2,code
    print('Read back',len(items),'closed solids, through passages plus lower stocks',flush=True)


def write_step(path,results,objects):
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Writer,STEPControl_AsIs
    from step import check,build
    builder=BRep_Builder()
    group=TopoDS_Compound()
    builder.MakeCompound(group)
    for index,(piece,(code,row)) in enumerate(zip(objects,results.items(),strict=True)):
        row['offsetMM']=360*index
        solid=build(piece,row['offsetMM'])
        row['volumeMM3']=float(check(solid))
        builder.Add(group,solid)
    writer=STEPControl_Writer()
    assert writer.Transfer(group,STEPControl_AsIs)==IFSelect_RetDone
    assert writer.Write(str(path))==IFSelect_RetDone
    reread(path,results)


def build_pack(folder,study,mesh,mode):
    check=folder/'Checks/Ports.json'
    step=folder/'Ports.step'
    pending=folder/'.Ports.pending.step'
    note=check.with_suffix('.pending')
    assert check.parent.is_dir() and not check.is_symlink() and not step.is_symlink()
    assert not pending.exists() and not note.exists() and not pending.is_symlink() and not note.is_symlink()
    root=Path(__file__).resolve().parent
    status=dict(file=step.name,mesh=sha(mesh),inputs={k:sha(study/k) for k in ('WheelTrace.json','WheelCamera.json')},
                authors={k:sha(root/k) for k in [Path(__file__).name,'track_intake.py','geometry.py','sculpt.py',
                                                       'track_projection.py','track_intake_check.py','registration.py','step.py']},
                samplesPerPixel=64,omitted=['VCARB-03'],cars={})
    assert status['mesh']==load(folder/'Native.json')['bindings']['Atelier.mesh']
    raw=mesh.read_bytes()
    objects=[]
    for car in GRID:
        code=car.code.replace(' ','-')
        if car.id in WAIST:
            row,obj=inspect(car,raw,study)
            objects.append(obj)
            status['cars'][code]=row
        else:
            assert code=='VCARB-03'
    assert len(objects)==10
    if mode=='verify':
        receipt=load(check)
        assert receipt['sha256']==sha(step)
        for code,row in status['cars'].items():
            for k in ('offsetMM','volumeMM3'):
                row[k]=receipt['cars'][code][k]
        assert dict(status,sha256=sha(step))==receipt
        reread(step,receipt['cars'])
        return
    try:
        write_step(pending,status['cars'],objects)
        if mode=='publish':
            assert not check.exists() and not step.exists()
            status['sha256']=sha(pending)
            with note.open('x',encoding='utf8') as fp:
                json.dump(status,fp,indent=1,allow_nan=False)
            assert load(note)==status
            pending.rename(step)
            try:
                note.rename(check)
            except BaseException:
                step.rename(pending)
                raise
    finally:
        for p in (pending,note):
            if p.is_file() and not p.is_symlink():
                p.unlink()


def pack(folder,study,codes):
    """Return just the changed end of the original 17 x 16 periodic surface."""
    record=load(folder/'Checks/Ports.json')
    assert all(sha(Path(__file__).with_name(k))==h for k,h in record['authors'].items())
    assert record['sha256']==sha(folder/record['file'])
    assert all(sha(study/k)==h for k,h in record['inputs'].items())
    blocks={}
    for c in GRID:
        code=c.code.replace(' ','-')
        if code not in codes or code not in TARGET:
            continue
        a,b,*_=model(c,study)
        for name,(xyz,faces) in zip(('stock','insert'),(a,b)):
            data=lining(xyz)
            assert sha256(data.tobytes()).hexdigest()==record['cars'][code]['lining'][name]
            blocks[code+'-'+name]=data
    buff=io.BytesIO()
    np.savez(buff,**blocks)
    sys.stdout.buffer.write(buff.getvalue())


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder',type=Path)
    cli.add_argument('work',type=Path)
    cli.add_argument('mode',choices=['probe','publish','verify','pack'])
    cli.add_argument('codes',nargs='*')
    options=cli.parse_args()
    folder=options.folder.resolve()
    study=options.work.resolve()/'checks'
    assert __debug__ and folder.name=='Forebody' and study.parent.name=='latest'
    if options.mode=='pack':
        pack(folder,study,options.codes)
    else:
        assert not options.codes
        build_pack(folder,study,Path(__file__).resolve().parents[2]/'Paddock/Resources/Track/Atelier.mesh',options.mode)
