"""RB22: two top vanes, four rebated supports and the original fastener axes.

All distances here are mm. X points aft. Y points out of the left of
the STEP assembly, Z is height. The inboard pads and the blind sockets
are display engineering, inferred rather than measured internal geometry.
"""
from itertools import combinations
from pathlib import Path
from hashlib import sha256
import json,math
import numpy as np
from OCP.gp import gp_Pnt,gp_Ax1,gp_Ax2,gp_Dir,gp_Vec
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder,BRepPrimAPI_MakePrism,BRepPrimAPI_MakeRevol
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.TopAbs import TopAbs_SOLID
from step import build,check,shapes
from assembly import specific,shared
from forebody_hardware import plate
from forebody_arch import trim,overlap,mass
from forebody_rear_package import export,reimport,CARS
from forebody_wake import LOCAL,studs,shank,revised,net,TOP
from forebody_checks import mesh_verify,validate_solid

GROUPS=dict(study='Wake vane fit',
            modules={0:'Upper blades',1:'Rebated webs',2:'Sleeves',3:'Locks',4:'Socket floors'})
CAR=CARS['RB22']


def identity():
    return {k:digest(Path(__file__).with_name(k))for k in ('forebody_wake.py','forebody_wake_cut.py')}


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def spindle(x,z,s,contour):
    profile=plate([(x+r,d*s,z)for d,r in contour])
    axis=gp_Ax1(gp_Pnt(x,0.,z),gp_Dir(0.,s,0.))
    obj,=shapes(BRepPrimAPI_MakeRevol(profile,axis).Shape(),TopAbs_SOLID)
    check(obj)
    return obj


def cylinder(x,z,s,start,end,r):
    axis=gp_Ax2(gp_Pnt(x,start*s,z),gp_Dir(0.,s,0.))
    return BRepPrimAPI_MakeCylinder(axis,r,end-start).Shape()


def socket(x,z,s,d,r,depth):
    path=plate([(x+r*math.cos(t),d*s,z+r*math.sin(t))
                for t in (np.arange(6)+.5)*math.pi/3])
    shape,=shapes(BRepPrimAPI_MakePrism(path,gp_Vec(0.,s*depth,0.)).Shape(),TopAbs_SOLID)
    return shape


def fitting(x,z,side,d,start,face):
    # A flat spotface normal to the stud. Leave a very small annular reveal
    # around the boss. Both structural parts sit against the through sleeve.
    sleeve=spindle(x,z,side,[(start,0.),(start,2.87),(start+.21,3.08),(d,3.08),
         (d,4.9),(d+.21,5.11),(face-.27,5.11),(face,4.84),(face,3.93),
         (face-.16,3.77),(face-.58,3.77),(face-.58,0.)])
    screw=spindle(x,z,side,[(face-.58,0.),(face-.58,3.66),(face+.86,3.66),
          (face+1.09,3.43),(face+1.09,2.31),(face+.78,2.),(face+.78,0.)])
    well=socket(x,z,side,face-.36,1.79,2.)
    head=trim(screw,[well])
    floor=socket(x,z,side,face-.36,1.76,.24)
    bore=cylinder(x,z,side,start-18.,face+8.,3.08)
    spot=cylinder(x,z,side,d,face+8.,5.34)
    return bore,spot,sleeve,head,floor


def make():
    base=specific(CAR)
    parts=revised(CAR,base)
    work={};groups={};stock={}
    records={}
    for i,s in zip(LOCAL,(1.,-1.),strict=True):
        upper=build(parts[i],0.)
        groups[i]=(0,21)
        stock[i]=upper
        # The original floor and both lower decks remain unchanged.
        fixed=[426,464 if s>0 else 509,i-2,i-1]
        assert all(parts[j].name in ('Floor foot','Carbon floor','Tyre wake board')for j in fixed)
        for j in fixed:
            if j not in stock:stock[j]=build(base[j],0.)
        tools=[]
        records[i]=dict(baseline=net(base[i].data[0]),net=net(parts[i].data[0]),
                        skin=mesh_verify(parts[i],True),originalSolid=validate_solid(CAR,parts[i]))
        for j,x,z,d,start,face in studs(i):
            axis=base[j+1].data[0]
            assert np.allclose(axis[:2],[x,z],rtol=0.,atol=1.e-7)
            web=shank(parts[j],s,j-i)
            parts[j]=web
            hanger=build(web,0.)
            groups[j]=(1,22)
            bumpers=[stock[f]for f in fixed]+[upper]
            blank=trim(hanger,bumpers)
            bore,spot,sleeve,lock,plug=fitting(x,z,s,d,start,face)
            work[j]=trim(blank,[bore,spot])
            tools.extend([bore,spot])
            for k,obj in enumerate([sleeve,lock,plug],1):
                work[j+k]=obj
                groups[j+k]=(1+k,22+k)
            records[j]=dict(baseline=net(base[j].data[0]),net=net(web.data[0]),axis=[x,z],
                            seat=d,exposed=face,stock=mass(hanger),land=mass(blank),contacts=fixed+[i])
            print('  Seat',j,'cut volume',round(mass(hanger)-mass(work[j]),2),flush=True)
        work[i]=trim(upper,tools)
    assert len(work)==len(groups)==18
    return dict(work=work,parts=parts,modes=groups,original=len(base)),stock,records


def inspect(work,stock):
    from forebody_mount import broad
    solids={**stock,**work}
    bounds={i:broad(a)for i,a in solids.items()}
    seen=[];mounted=set()
    for a,b in combinations(sorted(solids),2):
        if a not in work and b not in work:continue
        if any(np.min(bounds[i][1]-bounds[j][0])<-.01 for i,j in ((a,b),(b,a))):continue
        u,v=solids[a],solids[b]
        vol=float(overlap(u,v))
        assert vol<.001,('interference',a,b,vol)
        test=BRepExtrema_DistShapeShape(u,v)
        assert test.IsDone()
        gap=float(test.Value())
        if gap<.0001:mounted.add((a,b))
        seen.append([a,b,vol,gap])
    for k in LOCAL:
        for j,*_ in studs(k):
            expected=[(k,j),(k,j+1),(j,j+1),(j+1,j+2),(j+2,j+3),
                      (k-1,j),(k-2,j),(464 if k==556 else 509,j)]
            assert set(expected)<=mounted,('open seat',set(expected)-mounted)
        for i in range(k,k+9):
            mate=i+11 if k==556 else i-11
            assert abs(mass(work[i])/mass(work[mate])-1.)<.000003
    return dict(pairs=seen,touch=len(mounted),maxOverlap=max(r[2]for r in seen))


def data(root):
    entry=json.loads((root/'Checks/RB22-Wake.json').read_bytes())
    assert entry['authors']==identity()and entry['source']==digest(root/'RB22.step')
    path=root/'RB22-Wake.step'
    assert entry['file']==path.name and entry['sha256']==digest(path)
    assert entry['ordinates']==list(TOP) and len(entry['items'])==18
    return entry


def run(root,trial=False):
    from forebody_step_join import save
    src=root/'RB22.step'
    dest=root/'RB22-Wake.step'
    receipt=root/'Checks/RB22-Wake.json'
    tmp=root/'.RB22-Wake.pending.step'
    assert not any(p.is_symlink()for p in (src,dest,receipt,tmp)) and not tmp.exists()
    if receipt.exists():
        verified=data(root)
        print('Verified',verified['file'],verified['sha256'])
        return
    assert not dest.exists()
    proof=identity()
    before=digest(src)
    packet,stock,records=make()
    try:
        items=export(tmp,CAR,packet,**GROUPS)
        work=reimport(tmp,CAR,items,**GROUPS)
        print('Checked volume of',len(work),'reimported solids',flush=True)
        assert set(work)==set(packet['work'])
        checkset=inspect(work,stock)
        for row in items:
            i=row['local']
            assert row['replace']and row['id']==len(shared())+i
            row.update(records.get(i,{}))
        result=dict(code='RB22',file=dest.name,sha256=digest(tmp),authors=proof,
                    items=items,source=before,ordinates=TOP,contacts=checkset)
        assert digest(src)==before and identity()==proof
        print('Reopened',len(items),'solids;',len(checkset['pairs']),'pairs;',
              checkset['touch'],'seated;',checkset['maxOverlap'],'max interference',flush=True)
        if not trial:
            tmp.rename(dest)
            save(receipt,result)
            data(root)
    finally:
        if tmp.is_file()and not tmp.is_symlink():tmp.unlink()


if __name__=='__main__':
    from argparse import ArgumentParser
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--trial',action='store_true')
    args=parser.parse_args()
    run(args.root,args.trial)
