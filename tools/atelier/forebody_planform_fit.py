"""Local production change for three noses. Chassis measurements in mm.

The front axle, movable surfaces and tub do not move. Mill the existing
legs only on the attachment side. Keep the reference files immutable.
"""
from pathlib import Path
import sys, os, json
from types import SimpleNamespace
import numpy as np
if __name__=='__main__':
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))
from forebody_wall_fit import setup, read, digest, inputs
from forebody_planform import DIES, reform
from forebody_rear_package import export, reimport, CARS
from forebody_front_package import fingerprint
from forebody_arch import fit, trim, mass
from forebody_checks import mesh_verify, gauge, bridges, travel, static_pairs, number
from track_nose_check import section_report
from step import build, check

HERE=Path(__file__).resolve().parent
PICKS={'R26':(925,944,962),'MAC-26':(859,881,899),'A526':(964,978,992)}


def kit(c):
    groups={0:'Survival cell',1:'Pylon seats'}
    if c=='A526':groups.update({2:'Control housing',3:'Turned locks',4:'Quarter-turn seats'})
    return dict(study='Nose profile',modules=groups)

def baseline(root,c):
    setup(root)
    if c=='A526':
        from forebody_datum_survey import surfaces
        from forebody_chin import apply as chin
        from forebody_web import apply as web
        from forebody_spoon import apply as spoon
        car,_,dat=surfaces(root)
        base=chin(car,dat,pose=read(root/'Checks/A526-Chin.json')['fit'])
        stock=spoon(car,web(car,base))
    else:
        car,_,stock,_=inputs(root,c)
    doc=read(root/'Checks'/(c+'-Complete.json'))
    assert doc['nose']['net']==fingerprint(stock[0].data[0])
    assert doc['nose']['id']==683 and stock[0].name=='Survival cell and nose'
    assert [stock[i].name for i in PICKS[c]]==['Main plane','Nose pylon','Nose pylon']
    updated=stock.copy()
    updated[0]=reform(stock[0],c)
    if c=='A526':
        from forebody_planform_lift import install
        ids=install(stock,updated)
        assert ids==[0,13,14,975,978,992,*range(1006,1014)]
    return car,stock,updated

def clean(body):
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    check(body)
    op=BOPAlgo_CheckerSI()
    op.AddArgument(body)
    op.SetLevelOfCheck(5)
    op.SetNonDestructive(True)
    op.SetRunParallel(False)
    op.Perform()
    assert not op.HasErrors() and op.DS().Interferences().Extent()==0
    assert mass(body)>0.

def contact(parts,i,j,seat=True):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy as Copy
    def along(a,b):return fit(Copy(parts[a]).Shape(),Copy(parts[b]).Shape())
    a,d=along(i,j);b,e=along(j,i)
    assert max(abs(a),abs(b))<.001 and (not seat or max(d,e)<.005),(i,j,a,d,b,e)
    return dict(ids=[i,j],volume=max(abs(a),abs(b)),gap=max(d,e),seat=seat)

def stock_checks(car,old,new):
    changed=new[0]
    mesh=mesh_verify(changed,True)
    bound=section_report(car,changed)
    print('Section',car.code,bound,flush=True)
    assert min(bound[k]for k in ('reach','clearanceFront','minimumCover','side','keel','crown'))>.25
    assert bound['radius950']>=20 and bound['radiusXA']>=45 and bound['minimumCurvaturePerM']>0
    assert bound['flankAngleDeg']<.0001
    guide,limiting=gauge(car,changed)
    assert min(guide[k]for k in ('Full','ground','roof','width','negative'))>0 and guide['radius']>45
    buffers=bridges(car,new)
    for t in buffers.values():
        assert t['faces']['zero']==t['faces']['reversed']==0
        assert min(t['limits'][k]for k in ('reach','clearanceFront','minimumCover','side','keel','crown'))>.25
    changed_ids=[j for j,(a,b) in enumerate(zip(old,new,strict=True)) if a is not b]
    a,n=static_pairs(car,old,changed_ids)
    b,m=static_pairs(car,new,changed_ids)
    print('Contacts',len(a),len(b),'new',b-a,'lost',a-b,flush=True)
    assert a==b,(b-a,a-b)
    movement=travel(car,new)
    assert movement['poses']==25 and not movement['newContacts']
    print('Motion checked',car.code,flush=True)
    return dict(mesh=mesh,bound=bound,envelope=guide,limiting=limiting,bridges=buffers,contactSet=sorted(b),checks=m,travel=movement)

def mill(root,car,new,temp):
    from forebody_stud import machine, TITLE, LOCAL
    c=car.code
    plane,*legs=PICKS[c]
    main=build(new[plane],0.)
    raw=build(new[0],0.)
    jobs={0:raw}
    modes={0:(0,14)}
    parts={i:p for i,p in enumerate(new)}
    with_axes=[]
    fixed={plane:main}
    mates=[(0,plane,False)]
    for i in legs:
        old=build(new[i],0.)
        jobs[i]=trim(old,[raw,main])
        ratio=mass(jobs[i])/mass(old)
        print('Seat',c,i,ratio,flush=True)
        assert .26<ratio<1.
        modes[i]=(1,0)
        mates.extend([(i,0,True),(i,plane,True)])
    if c=='A526':
        from forebody_chin_fit import annulus
        jobs[14]=build(new[14],0.)
        jobs[13]=annulus(new[13],raw,jobs[14])
        modes[13]=modes[14]=(2,0)
        mates.extend([(13,0,True),(13,14,True)])
        fixed[976]=build(new[976],0.)
        jobs[975]=trim(build(new[975],0.),[raw,fixed[976]])
        mates.extend([(975,0,True),(975,976,True)])
        modes[975]=(2,0)
        from forebody_planform_lift import drill,latches
        latches(raw,new,jobs,modes,mates)
        with_axes=drill(raw)
        jobs[0],locks=machine(raw,with_axes)
        for j,head in zip(LOCAL,locks,strict=True):
            jobs[j]=head
            parts[j]=SimpleNamespace(name=TITLE,group=0,material=6)
            modes[j]=(3,0)
            mates.append((j,0,True))
    assert all(mass(s)>0 for s in jobs.values())
    pkg=dict(work=jobs,parts=parts,modes=modes,original=max(jobs)+1)
    rows=export(temp,car,pkg,**kit(c))
    const=reimport(temp,car,rows,**kit(c))
    assert set(jobs)==set(const)
    for j,solid in const.items():
        clean(solid)
    areas=[]
    for i,j,seat in mates:
        item=contact(const|fixed,i,j,seat)
        areas.append(item)
        print('Seat check',c,i,j,round(item['gap'],6),flush=True)
    return rows,const,areas,[dict(centre=x.tolist(),axis=a.tolist())for x,a in with_axes]

def samples(root,car,old,new,shell):
    from forebody_fitted_sections import rings, MARKERS
    from forebody_splines import ISLANDS, detail, surface_grade
    from OCP.BRep import BRep_Tool
    from OCP.Geom import Geom_BSplineSurface
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from step import shapes
    faces=[BRep_Tool.Surface_s(TopoDS.Face(x)) for x in shapes(shell,TopAbs_FACE)]
    skin,=[p for p in faces if isinstance(p,Geom_BSplineSurface) and p.IsUPeriodic()]
    grade=surface_grade(skin)
    assert grade['periodic'] and grade['closure']<1.e-5
    src=read(root/'Checks/FittedSections.json')[car.code]['profile']['new']
    before=rings(car,old[0],src);after=rings(car,new[0],src)
    cuts=detail({ISLANDS[0]:skin},dict(old=before,new=after))
    assert list(cuts)==MARKERS
    rows=[]
    for key,r in cuts.items():
        def stats(data):
            t=data['sections'][key]
            return dict(width=t['w'],depth=t['h'],floor=t['low'],top=t['high'])
        mm=r['x']-before['lip']
        if mm>=1430:
            assert all(stats(before)[p]==stats(after)[p] for p in ('depth','floor','top')),key
            if car.code!='A526' or mm>=2100:assert stats(before)==stats(after),key
        assert r['worstMM']<.02 and r['extremumMM']<.002,(key,r)
        rows.append(dict(marker=key,mm=round(mm,3),station=r['x'],old=stats(before),
                         new=stats(after),reopened=r['worstMM'],sample=r))
    print('Reopened',car.code,len(rows),max(t['reopened']for t in rows),flush=True)
    return rows

def tag(root,code):
    fs=['Checks/'+code+s+'.json'for s in ('-Surface','-Complete','-Cap')]
    if code=='A526':fs+=['Checks/A526-'+s+'.json'for s in ('Web','Spoon','Chin','Studs')]
    return dict(files={n:digest(root/n)for n in fs},scripts={f:digest(HERE/f)for f in
        ('forebody_planform.py','forebody_planform_fit.py','forebody_planform_lift.py','forebody_front_package.py',
         'forebody_stud.py','forebody_checks.py','forebody_fitted_sections.py')})

def verify(root,c):
    data=read(root/'Checks'/(c+'-Planform.json'))
    assert data['sources']==tag(root,c) and data['code']==c
    path=root/(c+'-Planform.step')
    assert path.name==data['file'] and digest(path)==data['sha256']
    assert data['parent']==read(root/'Checks'/(c+'-Complete.json'))['nose']['net']
    assert data['parent']!=data['net'] and len(data['cuts'])==59
    assert data['validation']['travel']['poses']==25
    return data

def produce(root,c,mode):
    assert root.name=='Forebody' and c in DIES
    base=c+'-Planform'
    path=root/(base+'.step'); note=root/'Checks'/(base+'.json')
    if mode=='verify' or note.is_file() and mode not in ('test','probe'):
        r=verify(root,c)
        if mode=='verify':
            for shape in reimport(path,CARS[c],r['items'],**kit(c)).values():clean(shape)
        print('Checked',c,r['sha256'][:16],flush=True)
        return
    temp=path.with_name('.'+base+'.pending.step')
    checkfile=note.with_suffix('.pending')
    assert mode in ('test','publish','probe')
    outputs=(temp,path,note,checkfile) if mode=='publish' else (temp,checkfile)
    assert all(not p.exists() and not p.is_symlink()for p in outputs)
    car,stock,new=baseline(root,c)
    try:
        rows,parts,mates,axes=mill(root,car,new,temp)
        cuts=samples(root,car,stock,new,parts[0])
        if mode=='probe':return
        checks=stock_checks(car,stock,new)
        info=dict(code=c,items=rows,sourceID=683,parent=fingerprint(stock[0].data[0]),
                  net=fingerprint(new[0].data[0]),file=path.name,sha256=digest(temp),
                  axes=axes,seats=mates,cuts=cuts,validation=checks,sources=tag(root,c))
        if mode=='publish':
            with checkfile.open('x',encoding='utf8')as f:
                json.dump(info,f,allow_nan=False,default=number,indent=2)
            assert read(checkfile)['sha256']==digest(temp)
            temp.rename(path)
            checkfile.rename(note)
            verify(root,c)
            print('Saved',c,len(rows),path.name,flush=True)
    finally:
        for p in (temp,checkfile):
            if p.is_file()and not p.is_symlink():p.unlink()

if __name__=='__main__':
    assert __debug__
    for c in sys.argv[3:]:
        produce(Path(sys.argv[1]).resolve(),c,sys.argv[2])
