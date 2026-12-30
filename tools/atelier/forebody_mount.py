"""Seat the Halo arm ends, left and right mounting feet, collars and pins.

Keep both bearing axes, the stock outer skins and the original fastener centres.
These concealed interfaces are inferred from the exhibition assembly, in mm.
"""
from argparse import ArgumentParser
from pathlib import Path
from itertools import combinations

import numpy as np
from scipy.spatial import cKDTree
from OCP.TopAbs import TopAbs_SOLID
from OCP.gp import gp_Ax2,gp_Dir,gp_Pnt,gp_Trsf
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from forebody_arch import RAIL,overlap,trim,mass,fit
from forebody_step_join import CARS,digest,read,labels,identity,save
from forebody_rear_package import export,reimport,volume
from forebody_clevis import broad
from assembly import shared,specific
from sculpt import part_mesh
from step import shapes,check

PAD='Halo foot'
RING='Halo retention collar'
STUD='Halo retention pin'
TAGS=(RAIL,PAD,RING,STUD)
KIT=dict(study='Halo pivot seats',modules={0:'Cross member',1:'Mounting feet',2:'Recessed collars'})


def mirror(obj):
    transform=gp_Trsf()
    transform.SetMirror(gp_Ax2(gp_Pnt(0.,0.,0.),gp_Dir(0.,1.,0.)))
    shape=BRepBuilderAPI_Transform(obj,transform,True).Shape()
    result,=shapes(shape,TopAbs_SOLID)
    check(result)
    return result


def symmetric(p,q):
    a=part_mesh(p)[0][:,:3]
    b=part_mesh(q)[0][:,:3]
    assert len(a)==len(b)
    return float(cKDTree(a).query(b*[1.,1.,-1.])[0].max())


def source(root,car):
    code=car.code.replace(' ','-')
    core=shared()
    items=specific(car)
    n=len(core)
    path=root/(code+'.step')
    lookup=labels(path,car)
    model=digest(path)
    assert read(root/'Checks'/'Fits.json')[code]['asset']==model
    bodies={j-n:lookup[key]for j,key in enumerate(identity(core+items))
            if j>=n and items[j-n].name in TAGS}
    assert len(bodies)==7
    return items,bodies,{path.name:model}


def locate(items,body):
    beam,=(i for i in body if items[i].name==RAIL)
    sides=[]
    for side in (1,-1):
        arm=[]
        for label in (PAD,RING,STUD):
            i,=(i for i,obj in body.items() if items[i].name==label and broad(obj)[:,1].mean()*side>0)
            arm.append(i)
        sides.append(tuple(arm))
    return beam,sides


def verify(items,source,done):
    beam,sides=locate(items,source)
    records=[]
    for side in sides:
        pad,ring,pin=side
        linked=set()
        for i,j in combinations((beam,*side),2):
            before=overlap(source[i],source[j])
            remain,gap=fit(done[i],done[j])
            if gap<.005:linked.add((i,j))
            records.append(dict(parts=[i,j],before=before,after=remain,gap=gap))
        assert {(beam,pad),(ring,pin)}<=linked and (
                (beam,ring)in linked or (pad,ring)in linked),linked
    return records


def core(car,items,bodies):
    beam,sides=locate(items,bodies)
    keys=[i for row in sides for i in row[1:]]
    work={beam:trim(bodies[beam],[bodies[i]for i in keys])}
    delta=max([symmetric(items[beam],items[beam])]+
              [symmetric(items[i],items[j])for i,j in zip(*sides)])
    if car.code=='MCL40':assert delta<1.e-5,(car.code,delta)
    modes={beam:(0,0)}
    for index,(pad,ring,pin) in enumerate(sides):
        work[ring]=trim(bodies[ring],[bodies[pin]])
        if car.code=='MCL40':
            # On one side the tool meets the periodic surface seam. Cut on
            # the other side of the identical stock and inspect both bores.
            if index==1:
                pocket=bodies[pad]
                for i in (beam,ring,pin):
                    if overlap(pocket,bodies[i])>1.e-5:pocket=trim(pocket,[bodies[i]])
                work[pad]=pocket
                work[sides[0][0]]=mirror(pocket)
        else:work[pad]=trim(bodies[pad],[bodies[i]for i in (beam,ring,pin)])
        modes[pad]=(1,1)
        modes[ring]=(2,2)
    assert len(work)==5
    for i,s in work.items():
        fraction=mass(s)/mass(bodies[i])
        assert .70<fraction<1.,(i,fraction)
    return work,modes,delta


def package(root,code,test=False):
    path=root/(code+'-Mount.step')
    tmp=path.with_suffix('.pending')
    note=root/'Checks'/(code+'-Mount.json')
    method=digest(Path(__file__))
    if note.exists() or path.exists():
        status=read(note)
        assert status['sha256']==digest(path) and status['method']==method
        assert all(digest(root/k)==v for k,v in status['source'].items())
        print('Current',code,flush=True)
        return status
    c=CARS[code]
    print('Rebuild',code,flush=True)
    items,bodies,files=source(root,c)
    work,modes,error=core(c,items,bodies)
    assert not path.is_symlink() and not tmp.exists() and not tmp.is_symlink()
    try:
        rows=export(tmp,c,dict(work=work,parts=items,modes=modes,original=len(items)),**KIT)
        built=reimport(tmp,c,rows,**KIT)
        assert set(built)==set(work)
        for r in rows:r['stock']=volume(bodies[r['local']])
        records=verify(items,bodies,{**bodies,**built})
        report=dict(file=path.name,code=code,sha256=digest(tmp),method=method,
                    source=files,items=rows,mirrorToleranceMM=error,contact=records)
        if not test:
            tmp.replace(path)
            save(note,report)
        print('Inspected',code,len(rows),len(records),max(r['after']for r in records),flush=True)
        return report
    finally:
        if tmp.is_file() and not tmp.is_symlink():tmp.unlink()


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('codes',nargs='*')
    ap.add_argument('--trial',action='store_true')
    opts=ap.parse_args()
    assert __debug__ and set(opts.codes)<=set(CARS)
    for code in opts.codes or CARS:package(opts.folder,code,opts.trial)
