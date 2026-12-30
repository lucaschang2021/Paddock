"""Reopen the installed STEP layers for the inspection desk.

Project analytically measured shell slices to the imported B-spline. The
side view of the Halo is a projected mesh, while its sections come from
the CAD solids. Distances are in millimetres, using one common ground.
"""
from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from forebody_step_join import FRONT,read,digest,read_changes,open_assembly
from OCP.BRep import BRep_Tool
from OCP.Geom import Geom_BSplineSurface
from OCP.TopAbs import TopAbs_SOLID,TopAbs_FACE
from step import check
from forebody_checks import placed,skin,refine,basis,number
from forebody_front_package import revision,fingerprint
from forebody_splines import ISLANDS,surface_grade,detail
from track_nose_check import periodic
from assembly import specific
from grid import GRID
from OCP.TopoDS import TopoDS
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.gp import gp_Pln,gp_Pnt,gp_Dir
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopAbs import TopAbs_EDGE
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from step import shapes,build
from forebody_axle import raw
from sculpt import part_mesh

def xlines(s,x):
    job=BRepAlgoAPI_Section(s,gp_Pln(gp_Pnt(x,0.,0.),gp_Dir(1.,0.,0.)),False)
    job.Approximation(True)
    job.Build()
    assert job.IsDone()
    edges=[]
    for edge in shapes(job.Shape(),TopAbs_EDGE):
        curve=BRepAdaptor_Curve(TopoDS.Edge(edge))
        chain=GCPnts_QuasiUniformDeflection(curve,.04)
        assert chain.IsDone()
        points=np.asarray([chain.Value(i+1).Coord()for i in range(chain.NbPoints())])
        assert np.max(abs(points[:,0]-x))<.001
        edges.append((points[:,1:]*[-1.,1.]).round(2))
    return edges
def projection(part):
    v,f=part_mesh(part)
    solid=raw(v[:,:3],f)
    return [a.round(2)for a in solid.project().simplify(.05).to_polygons()]

# Spacing is finer at the tip and the Halo foot. A means relative to
# the front axle, N means measured aft from the nose of this car.
TIP=(5,10,15,20,25,35,50,70,100,130,160,200,235,265,300,340)
FIXED=(-818,-740,-660,-600,-547,-480,-400,-340,-292,-220,-145,-80,0,80,160,
       240,320,400,475,550,600,640,680,700,720,740,760,780,800,820,840,865,
       890,915,940,965,990,1015,1040,1065,1090,1115,1140)
MARKERS=['N'+str(t)for t in TIP]+['A'+str(t)for t in FIXED]


def rings(c,p,prior):
    poles,k=refine(p.data[0],p.seams)
    ts=np.linspace(k[0],k[-1],4096)
    axis=poles[:,0,0]
    assert np.max(np.ptp(poles[:,:,0],axis=1))<1.e-5
    raw=basis(k,ts)[0]@axis
    i=int(raw.argmin())
    assert np.all(np.diff(raw[i:])>0.)
    lip=round(float(raw[i]),3)
    assert abs(prior['lip']-lip)<.002
    xx=np.r_[lip+np.array(TIP),c.front+np.array(FIXED)]
    assert np.min(np.diff(xx))>1.
    path=np.linspace(lip+2.,320.,532)
    x=np.r_[xx,path]
    v=np.interp(x,raw[i:],ts[i:])
    for _ in range(5):
        a,r=basis(k,v)
        v-=(a@axis-x)/(r@axis)
    a=basis(k,v)[0]
    assert np.max(abs(a@axis-x))<.00001
    # Match the 1,024-station CAD metrology. Keep every eighth point
    # on the displayed outline and measure the rounding error separately.
    u=periodic(32,32)[0]
    lateral=(a[:len(xx)]@poles[:,:,2])@u.T
    up=(a[:len(xx)]@poles[:,:,1])@u.T
    cuts={}
    for j,tag in enumerate(MARKERS):
        y,z=lateral[j],up[j]
        row=dict(x=round(float(xx[j]),3),h=round(np.ptp(z),3),w=round(np.ptp(y),3),
                 low=round(z.min(),3),high=round(z.max(),3),edge=np.stack([y[::8],z[::8]],1).round(2))
        cuts[tag]=row
    z=(a[len(xx):]@poles[:,:,1])@u[::8].T
    side=np.stack([path,z.min(1),z.max(1)],1)
    return dict(sections=cuts,lip=lip,profile=side.round(2))


def record(car,root,source):
    code=car.code.replace(' ','-')
    template=source[code]
    old=placed(car,'detail')
    live=revision(car,specific(car))
    before=rings(car,skin(old),template['old'])
    after=rings(car,skin(live),template['new'])
    for tag,section in template['old']['sections'].items():
        assert abs(before['sections'][tag]['h']-section['h'])<.01,(code,tag,section['h'])
    for tag in ('A-145','A0','A550'):
        assert abs(after['sections'][tag]['h']-template['new']['sections'][tag]['h'])<.01
    stamp=read(root/'Checks'/'Fits.json')[code]['asset']
    path=root/(code+'.step')
    assert stamp==digest(path)
    doc,tree,_,groups,children=open_assembly(path,car)
    solids={}
    for group in ('Halo','Chassis'):
        for title,label in children(groups[group]).items():
            part=title.rsplit(' ',1)[0]
            if part not in ISLANDS:continue
            body,=shapes(tree.GetShape_s(label),TopAbs_SOLID)
            check(body)
            solids[part]=body
    assert set(solids)==set(ISLANDS)
    signatures={path.name:stamp}
    front=root/'Checks'/(code+'-Front.json')
    if front.is_file():
        packet=read(front)
        assert packet['baseline']==stamp
        model=packet['step']
        ext=root/(code+'-Front.step')
        assert digest(ext)==model['sha256']
        signatures[ext.name]=model['sha256']
        groups={row['sg']:FRONT[row['sg']]for row in model['items']}
        items=read_changes(ext,car,model['items'],modules=groups,study='Front details')
        for row in model['items']:
            if row['part'] not in ISLANDS:continue
            assert fingerprint(live[row['local']].data[0])==row['net']
            solids[row['part']]=items[row['local']]
    surfaces={}
    for k,obj in solids.items():
        faces=[BRep_Tool.Surface_s(TopoDS.Face(f))for f in shapes(obj,TopAbs_FACE)]
        surface,=(s for s in faces if isinstance(s,Geom_BSplineSurface))
        surfaces[k]=surface
    grades={k:surface_grade(s)for k,s in surfaces.items()}
    assert all(g['periodic'] and g['closure']<1.e-5 for g in grades.values())
    # Keep grading the nominal skins. The plotted section through the
    # post and shroud must use the contact-trimmed STEP solids, including
    # the internal return faces absent from the original control nets.
    from forebody_arch import ARC
    receipt=read(root/'Checks'/(code+'-Arc.json'))
    assert receipt['source']==signatures
    ext=root/receipt['file']
    assert digest(ext)==receipt['sha256']
    signatures[ext.name]=receipt['sha256']
    modules={k:title for k,title in ARC['modules'].items()
             if any(item['sg']==k for item in receipt['items'])}
    changed=read_changes(ext,car,receipt['items'],study=ARC['study'],modules=modules)
    for entry in receipt['items']:
        if entry['part'] in solids:solids[entry['part']]=changed[entry['local']]
    profile=dict(old=before,new=after,axle=car.front)
    proof=detail(surfaces,profile)
    worst=max(row['worstMM']for row in proof.values())
    assert worst<.02,(code,worst)
    assert max(row['extremumMM'] for row in proof.values())<.002,code
    for stock,shape in [(old,before),(live,after)]:
        shape['arc']=[]
        for key in ISLANDS[1:]:
            part,=(p for p in stock if p.name==key)
            shape['arc'].extend(projection(part))
            obj=solids[key] if stock is live else build(part,0)
            v=part_mesh(part)[0][:,0]
            a,b=v.min()-3.,v.max()+3.
            for tag,plane in shape['sections'].items():
                if a<=plane['x']<=b:
                    lines=xlines(obj,plane['x'])
                    if lines:plane.setdefault('arch',[]).extend(lines)
    count=sum('arch'in row for row in after['sections'].values())
    assert count>10,(code,count)
    print(code,len(proof),count,worst,max(row['extremumMM']for row in proof.values()),flush=True)
    return dict(profile=profile,survey=dict(files=signatures,cuts=proof,skins=grades))


def run(root,cases):
    src=read(root/'Sections.json')
    rows={c.code.replace(' ','-'):record(c,root,src) for c in GRID if not cases or c.code.replace(' ','-') in cases}
    if cases:return rows
    assert len(rows)==11
    path=root/'Checks'/'FittedSections.json'
    tmp=path.with_suffix('.pending')
    assert not path.is_symlink() and not tmp.is_symlink()
    tmp.write_text(json.dumps(rows,default=number,allow_nan=False,separators=(',',':'))+'\n',encoding='utf8')
    tmp.replace(path)


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('subset',nargs='*')
    cfg=p.parse_args()
    assert __debug__ and set(cfg.subset)<={c.code.replace(' ','-')for c in GRID}
    run(cfg.root,cfg.subset)
