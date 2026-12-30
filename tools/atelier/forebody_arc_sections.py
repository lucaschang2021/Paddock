"""Inspect the cut Halo bosses in one longitudinal CAD section.

The thin traces are evaluated on the B-reps. The aperture silhouette in
the small locator map uses the display mesh and never enters the fit test.
"""
from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np
from forebody_step_join import digest
from forebody_axle import raw
from sculpt import part_mesh
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.gp import gp_Pln,gp_Pnt,gp_Dir
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS
import manifold3d as manifold
from step import shapes
from forebody_arch import source,SHELL,BODY,LENS,RAIL,LEG,HOOD,FIN,ARC
from forebody_step_join import CARS,read_changes,read

def trace(curve,step):
    # A nearly straight chord can hide a reversal. Check intermediate
    # samples at 1/4 and 3/4 as well as the midpoint, in batches.
    ts=np.linspace(curve.FirstParameter(),curve.LastParameter(),9)
    for _ in range(19):
        pts=np.array([curve.Value(t).Coord() for t in ts])
        delta=pts[1:]-pts[:-1]
        length=(delta*delta).sum(1)
        refine=length>9.
        for w in (.25,.5,.75):
            q=np.array([curve.Value(t).Coord()for t in (1.-w)*ts[:-1]+w*ts[1:]])
            v=q-pts[:-1]
            u=np.clip((v*delta).sum(1)/np.maximum(length,1.e-24),0.,1.)
            refine|=np.linalg.norm(v-u[:,None]*delta,axis=1)>step
        if not refine.any():return pts
        ts=np.sort(np.r_[ts,((ts[1:]+ts[:-1])*.5)[refine]])
    raise ValueError('Section did not converge')


def sections(obj,y,step=.0003):
    job=BRepAlgoAPI_Section(obj,gp_Pln(gp_Pnt(0.,y,0.),gp_Dir(0.,1.,0.)),False)
    job.Approximation(True)
    job.Build()
    assert job.IsDone()
    edges=[]
    for edge in shapes(job.Shape(),TopAbs_EDGE):
        line=BRepAdaptor_Curve(TopoDS.Edge(edge))
        points=trace(line,step)
        if len(points)<2:continue
        assert np.max(abs(points[:,1]-y))<.0002
        edges.append(points[:,[0,2]])
    loops=[]
    while edges:
        ring=edges.pop()
        while np.linalg.norm(ring[0]-ring[-1])>.002:
            if not edges:raise ValueError(('wire',ring[-1],ring[0]))
            gap,i,j=min((np.linalg.norm(ring[-1]-edge[j]),i,j) for i,edge in enumerate(edges) for j in (0,-1))
            if gap>.002:raise ValueError(('curve gap',gap,ring[-1]))
            edge=edges.pop(i)
            ring=np.vstack((ring,(edge[::-1] if j else edge)[1:]))
        if len(ring)>3:loops.append(ring[:-1])
    total=manifold.CrossSection()
    for contour in loops:
        u,v=contour.T
        determinant=np.dot(u,np.roll(v,-1))-np.dot(v,np.roll(u,-1))
        poly=manifold.CrossSection(np.ascontiguousarray(contour if determinant>0 else contour[::-1]))
        total=(total-poly)+(poly-total)
    return total


def overview(root,code,y):
    c=CARS[code]
    parts,bodies,files=source(root,code)
    receipt=read(root/'Checks'/(code+'-Arc.json'))
    info={k:t for k,t in ARC['modules'].items() if any(v['sg']==k for v in receipt['items'])}
    new=read_changes(root/receipt['file'],c,receipt['items'],study=ARC['study'],modules=info)
    from OCP.gp import gp_Pnt
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    clip=BRepPrimAPI_MakeBox(gp_Pnt(-1332.,-87.,440.),gp_Pnt(-263.,87.,955.)).Shape()
    allsets={}
    for i,s in bodies.items():
        if parts[i].name==FIN:continue
        if parts[i].name==SHELL:s=BRepAlgoAPI_Common(s,clip).Shape()
        base=sections(s,y)
        post=sections(new[i],y)if i in new else base
        assert base.area()>0. and post.area()>0.
        allsets[parts[i].name]=(base,post)
    return allsets,parts,files,receipt

def paths(a,tol=.012):
    return [v.round(3).tolist()for v in a.simplify(tol).to_polygons()]


def record(root,code):
    y=1.25
    series,parts,files,receipt=overview(root,code,y)
    assert files==receipt['source'] and digest(root/receipt['file'])==receipt['sha256']
    files[receipt['file']]=receipt['sha256']
    assert set(series)=={SHELL,BODY,LENS,LEG,RAIL,HOOD}
    # A three-layer overlap must only be counted once in the diagram.
    sets=[];overlays=[]
    for k in range(2):
        whole=manifold.CrossSection()
        common=manifold.CrossSection()
        for pair in series.values():
            common=common+(whole^pair[k])
            whole=whole+pair[k]
        sets.append(whole)
        overlays.append(common)
    delta=(sets[0]-sets[1]).area()+(sets[1]-sets[0]).area()
    blank,final=[a.area() for a in overlays]
    print(code,'overlap',round(blank,2),round(final,3),'boundary',round(delta,3),flush=True)
    assert blank>1000. and final<1. and delta<.00003*sets[0].area(),code
    # Side-view locator. This neutral context is deliberately excluded
    # from both thickness measurements and the highlighted section.
    locator=manifold.CrossSection()
    for piece in parts:
        if piece.name not in ('Halo foot','Cockpit shoulder rail','Cockpit surround',
                              'Cockpit return','Headrest cheek','AMR26 raised shoulder'):continue
        v,f=part_mesh(piece)
        if v[:,2].mean()<0:continue
        locator=locator+raw(v[:,:3],f).project()
    stop=manifold.CrossSection.square((1820.,1100.)).translate((-1500.,0.))
    locator=locator^stop
    assert locator.area()>10000.
    tags={SHELL:'cell',BODY:'housing',LEG:'post',RAIL:'beam',LENS:'glass',HOOD:'cover'}
    stack={tags[k]:[paths(v[0])]+([paths(v[1])]if v[1]is not v[0]else []) for k,v in series.items()}
    return dict(files=files,y=y,row=stack,overlap=paths(overlays[0]),locator=paths(locator,.12),
                body=list(series[BODY][0].bounds()),post=list(series[LEG][0].bounds()),
                crown=list(series[RAIL][0].bounds()),silhouetteDelta=delta,
                area=sets[0].area(),before=blank,after=final,
                contacts=len(receipt['contact']),replaced=len(receipt['items']))


def run(folder,codes):
    result={code:record(folder,code)for code in codes or CARS}
    if not codes:
        target=folder/'Checks'/'ArcProfiles.json'
        tmp=target.with_suffix('.pending')
        assert not target.is_symlink() and not tmp.is_symlink() and len(result)==11
        tmp.write_text(json.dumps(result,allow_nan=False,separators=(',',':'))+'\n',encoding='utf8')
        tmp.replace(target)


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('codes',nargs='*')
    a=ap.parse_args()
    assert __debug__ and set(a.codes)<=set(CARS)
    run(a.folder,a.codes)
