"""Acceptance checks for local surface repairs. No photos or render engine required."""
import os
os.environ['ATELIER_SERIES']='track'
from pathlib import Path
from argparse import ArgumentParser
import json

import numpy as np
from scipy.sparse.csgraph import connected_components
from assembly import shared,specific
from contacts import points,contacts
from grid import GRID
from track_halo import RAIL,RAILS
from geometry import sample,periodic
from sculpt import part_mesh
from track_mould import refine,basis,spline,parameter


def reveal(part):
    p=part.data[0]
    axis=part.seam_axis
    q,k=refine(p,part.seams,axis)
    old=spline(len(p))
    angles=periodic(p.shape[1],2)[0]
    t=np.linspace(.0,old[-1],513)
    outside=np.ones(len(t),bool)
    sections=[]
    def surface(t):
        oldring=np.einsum('ij,jkn->ikn',basis(old,t)[0],p)
        fresh=np.einsum('ij,jkn->ikn',basis(k,t)[0],q)
        return angles@oldring,angles@fresh
    for x,w,d in part.seams:
        centre=parameter(np.roll(p,-axis,axis=2),old,x)
        src,dst=surface([centre])
        displacement=np.linalg.norm(src[0]-dst[0],axis=1)
        # Same parameter values, not two independent tessellations.
        speed=abs(float((basis(old,[centre])[1]@p[:,:,axis].mean(axis=1))[0]))
        outside &= np.abs(t-centre)>4.*w/speed
        assert np.median(displacement)>.68*d and displacement.max()<1.01*d
        sections.append(dict(axis='XYZ'[axis],stationMM=x,widthMM=w,depthMM=d,measuredMedianMM=round(float(np.median(displacement)),4)))
    assert (np.diff(k[3:-3])>0).all()
    src,dst=surface(t[outside])
    drift=float(np.max(abs(src-dst)))
    assert drift<1.e-7,(part.name,drift)
    v,f=part_mesh(part)
    a,b,c=np.rint(v[:,:3]*8.).astype('i')[f].transpose(1,0,2)
    collapsed=np.flatnonzero(~np.any(np.cross(b-a,c-a),axis=1))
    return dict(name=part.name,sections=sections,unmodifiedMaxMM=drift,
                simpleInteriorKnots=len(k)-8,packedDegenerate=int(len(collapsed)))


def compare_views(folder,code,views,final):
    from white_audit import PLATES,OVERVIEWS
    from PIL import Image
    def record(stage):
        return json.loads((folder/stage/(code+'.json')).read_bytes())
    b,a=record('before'),record('after')
    assert a['team']==b['team'] and a['widthMM']<=1900 and a['wheelbaseMM']==b['wheelbaseMM']<=3400
    assert max(abs(c[0][1]) for c in a['tyreBoundsMM'])<=1.e-5
    assert not a['nearZeroArea'] and not a['opposedNormals'] and a['finite']
    result={}
    for v in (PLATES if final else views):
        first=b['views'][v];last=a['views'][v]
        assert first['cameraAndLight']==last['cameraAndLight'] and first['geometry']==b['meshHash']
        assert last['geometry']==a['meshHash'],(code,v,'stale proof')
        stats={}
        for style in (['clay'] if v in OVERVIEWS and v!='fore45' else ['clay','zebra','wire']):
            path=f'{code}-{v}-{style}.webp'
            with Image.open(folder/'before'/path) as pre,Image.open(folder/'after'/path) as post:
                assert pre.size==post.size
                delta=(np.abs(np.asarray(pre).astype('i')-np.asarray(post)).max(axis=2)>28)
                stats[style]=int(delta.sum())
                if style!='wire':
                    with Image.open(folder/'compare'/path) as pair:
                        assert pair.size==(pre.width*2+5,pre.height+34)
        result[v]=stats
    return dict(code=code,referenceMM=b['widthMM'],widthMM=a['widthMM'],wheelbaseMM=a['wheelbaseMM'],
                patchMinMM=[float(v[0][1]) for v in a['tyreBoundsMM']],proofs=result,
                geometry=a['meshHash'],parts=a['parts'],faces=a['faces'])


def structure(car,parts,stage):
    from step import build, check
    pieces=[p for p in parts if p.seams]
    seams=[reveal(part) for part in pieces]
    for rec in seams:
        assert rec['packedDegenerate']==0,(car.code,rec)
    front=[p for p in parts if p.group==1 or p.name=='Survival cell and nose'
           or p.name.startswith(('Nose quarter','Instrument mast','Pitot'))]
    v,f,tag=points(car,front)
    n,labels=connected_components(contacts(v,f,tag,.12),directed=False)
    assert n==1,(car.code,'loose foreplane',[p.name for p,l in zip(front,labels) if l!=labels[0]])
    solids=pieces+[p for p in front if p.name.startswith(('Nose quarter','Front hinge thrust',
                              'Front separator','Pylon shoe','Pitot bore','Pitot socket'))]
    volumes=[check(build(piece,0)) for piece in solids]
    return dict(partsTested=len(solids),minVolumeMM3=float(min(volumes)),frontCluster=n,seams=seams)


def roof_edges(car,parts):
    """Confirm both ends of tiny turned-up lips survive the display packing."""
    from step import build,check
    rows=[]
    head=[]
    bar=next(p for p in parts if p.name=='Onboard camera')
    hoop=next(p for p in parts if p.name=='Roll hoop intake')
    lid = ('Onboard camera','Camera ferrule','Aerial grommet','Telemetry antenna','Aerial lead')
    for p in parts:
        case = car.id=='mercedes' and p.group==5 and p.name in lid
        if not p.packed_fan and not case:continue
        pts,f=part_mesh(p)
        for xyz in (pts[:,:3],np.rint(pts[:,:3]*8.)/8.):
            u,v,w=xyz[f].transpose(1,0,2)
            dot=(np.cross(v-u,w-u)*pts[f,3:6].mean(axis=1)).sum(axis=1)
            assert np.min(dot)>0.,(car.code,p.name,'turning lip',min(dot))
        # Fan end caps are a triangulation choice. They are no longer
        # exclusive to the little lips on the sides of the intake.
        if case:
            assert check(build(p,0))>0.
            head.append(p)
            continue
        if p.name in (RAIL,'Halo fairing','Pitot stem','Instrument mast collar'):
            assert check(build(p,0))>0., (car.code,p.name)
            peer={RAIL:'Halo','Halo fairing':'Halo post','Pitot stem':'Instrument mast collar',
                  'Instrument mast collar':'Survival cell and nose'}[p.name]
            base=next(q for q in parts if q.name==peer)
            assert connected_components(contacts(*points(car,[base,p]),margin=0.),
                                         directed=False)[0]==1, (car.code,p.name)
            continue
        if p.name in ('Aerial base seal','Aerial plinth','Aerial grommet',
                      'Telemetry antenna','Aerial lead','Camera tail cap'):
            head.append(p)
            continue
        assert p.name in ('Intake upper flick','Airbox horn'),p.name
        assert connected_components(contacts(*points(car,[hoop,p]),margin=0.),directed=False)[0]==1
        rows.append(dict(name=p.name,volumeMM3=round(check(build(p,0)),3),
                         minPackedCrossMM2=round(float(min(dot)),5)))
    assert len(rows)=={'ferrari':4,'williams':4,'redbull':2,'alpine':2}.get(car.id,0)
    if car.id!='mercedes':
        assert len(head)==13,(car.code,len(head))
        assert connected_components(contacts(*points(car,[bar,*head]),margin=0.),
                                    directed=False)[0]==1,(car.code,'camera contacts')
    else:
        # With the #63 plan correction the centreline blades, both collars
        # and two transverse ferrules are now covered by the same test.
        assert [p.name for p in head]==['Onboard camera','Camera ferrule','Camera ferrule',
                 'Telemetry antenna','Aerial grommet','Aerial lead','Aerial grommet']
        assert connected_components(contacts(*points(car,head),margin=0.),
                                    directed=False)[0]==1,(car.code,'camera housing')
    return rows


def config(c,parts):
    from collections import Counter
    from running_gear import AXLES
    spec=Path(__file__).resolve().parents[2]/'specs'/'fia_2026_11teams_spec.json'
    data=json.loads(spec.read_bytes())
    def code(s):return s.upper().replace(' ','').replace('-','').removeprefix('F1')
    row=next(a for a in data['teams'] if code(a['chassis'])==code(c.code))
    pulling=row['suspension']['front'].startswith('pull')
    names=Counter(p.name for p in parts)
    assert names[RAIL]==(2 if c.id in RAILS else 0),(c.code,names[RAIL])
    assert all(p.packed_fan and p.material==0 for p in parts if p.name==RAIL)
    assert names['Push rod']==4-2*int(pulling) and names['Pull rod']==2*int(pulling)
    assert not any('beam wing' in k.lower() or 'wheel brow' in k.lower() for k in names)
    wings=('Main plane','First flap','Trim flap','Rear wing main plane','Lower rear flap','Active rear flap')
    for p in wings+('Carbon floor','Diffuser fence','Tyre wake board','Roll hoop intake',
                    'Nose pylon','Upper wishbone','Lower wishbone','Brake scoop','Pitot stem'):
        assert names[p]>0,(c.code,p)
    assert all(p.kind=='skin' for p in parts if 'wishbone' in p.name.lower())
    from track_floor import _soffit
    from geometry import sample
    from types import SimpleNamespace
    from white_kinematics import UPPER_ONLY
    floor=_soffit(SimpleNamespace(pieces=parts))
    bridges=[]
    for p in parts:
        if p.name!='Diffuser fence':continue
        heights=[max(y-floor(x,z) for x,y,z in ring) for ring in sample(p)[0]]
        bridges.append([round(float(min(heights)),4),round(float(max(heights)),4)])
    assert len(bridges)==4 and min(r[0] for r in bridges)>0. and max(r[1] for r in bridges)<6.0
    assert names['Rain light']==names['Rain light optic']==13
    assert names['RIS optical well']==26 and names['Rocker bushing']==2
    return dict(rolledEdges=roof_edges(c,parts),diffuserSeatDepthMM=bridges,risWells=names['RIS optical well'],
                movingFrontProfiles=1 if c.id in UPPER_ONLY else 2,
                rearProfiles=3,frontRod='pull' if pulling else 'push',rearRod='push',
                halfTrackMM=[q[1] for q in AXLES],foilSegments={k:names[k] for k in wings},
                eyelets=names['Front separator head'],vanes=names['Diffuser fence'])


def run():
    ap=ArgumentParser()
    ap.add_argument('folder',type=Path)
    ap.add_argument('stage',choices=['nose','brake','pod','cover','tail','final'])
    ap.add_argument('--views',nargs='*',default=[])
    ap.add_argument('--cars',nargs='*',default=[])
    opts=ap.parse_args()
    entries=[]
    for car in GRID:
        code=car.code.replace(' ','-')
        if opts.cars and code not in opts.cars:continue
        row=compare_views(opts.folder,code,opts.views,opts.stage=='final')
        if opts.stage in ('nose','cover','tail','final'):
            parts=shared()+specific(car)
            row.update(geometryCheck=structure(car,parts,opts.stage),configuration=config(car,parts))
        print(code,row['parts'],round(row['widthMM'],3),len(row['proofs']),'paired',flush=True)
        entries.append(row)
    out=opts.folder/('QA-'+opts.stage+'.json')
    out.write_text(json.dumps(entries,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    run()
