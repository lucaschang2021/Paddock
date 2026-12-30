"""Recessed shoulder shut line on the VCARB 03 after fitting the Halo sockets."""
from pathlib import Path
import json, sys
import numpy as np
from forebody_vcarb_panel import CODE, RAILS, FIRST, COUNT, TRACE, LOCKS, PHOTO, extra, screen, fingerprint
from forebody_wall_fit import read, digest, setup

KIT=dict(study='VCARB 03 access panel',modules={0:'Port shoulder',1:'Starboard shoulder'})
LABEL=CODE+'-Service'


def authors():
    return {name:digest(Path(__file__).with_name(name)) for name in (
        'forebody_vcarb_panel.py','forebody_vcarb_panel_fit.py',
        'forebody_rear_package.py','forebody_socket_fit.py','track_shoulders.py')}


def trim(a,tool):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.TopAbs import TopAbs_SOLID
    from step import shapes,check
    op=BRepAlgoAPI_Cut(a,tool)
    assert op.IsDone()
    q,=shapes(op.Shape(),TopAbs_SOLID)
    check(q)
    return q


def interference(a,b):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.TopAbs import TopAbs_SOLID
    from step import shapes
    from forebody_rear_package import volume
    op=BRepAlgoAPI_Common(a,b)
    assert op.IsDone()
    return sum(volume(t) for t in shapes(op.Shape(),TopAbs_SOLID))


def seat(piece,angle):
    """Locate the conical parametrisation seam away from the shoulder knots."""
    from OCP.gp import gp_Ax2,gp_Dir
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
    from step import point
    a,b,u,v,_=piece.data
    x,y,z=b-a
    axis=gp_Ax2(point(*a),gp_Dir(x,-z,y))
    axis.Rotate(axis.Axis(),angle)
    return BRepPrimAPI_MakeCone(axis,u,v,np.linalg.norm(b-a)).Solid()


def hexagon(piece,height):
    from geometry import sample
    from OCP.gp import gp_Vec
    from step import point
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.TopAbs import TopAbs_SOLID
    from step import shapes,check
    # Use the same six orientations as the visible recess.
    positions=sample(piece)[0]
    a,b,*_=piece.data
    assert len(positions[0])==6
    polygon=BRepBuilderAPI_MakePolygon()
    for p in positions[0]:polygon.Add(point(*p))
    polygon.Close()
    plane=BRepBuilderAPI_MakeFace(polygon.Wire(),True).Face()
    normal=(b-a)/np.linalg.norm(b-a)
    pick,=shapes(BRepPrimAPI_MakePrism(plane,gp_Vec(*(height*normal[[0,2,1]]*[1.,-1.,1.]))).Shape(),TopAbs_SOLID)
    check(pick)
    return pick


def photo(root,parts):
    from geometry import sample
    from forebody_bridge_sight import cameras,orthographic
    from forebody_machine import CARS
    ref=root.parent/'shared/reference'
    data,cam,_=cameras(root/'checks',ref,CODE)
    assert data['sha256']==PHOTO==digest(ref/data['file'])
    side,_=orthographic(CARS[CODE],data,cam)
    bead=sample(parts[0])[0].mean(1)
    pin=sample(parts[1])[0][-1].mean(0,keepdims=True)
    xy=(side(bead)-[417.,39.])*3.
    assert np.max(abs(xy-screen(bead)))<1.e-6
    u=xy[:-1]
    d=np.diff(xy,axis=0)
    a=TRACE[:,None,:]-u
    t=np.clip((a*d).sum(2)/(d*d).sum(1),0.,1.)
    deviations=np.linalg.norm(a-t[:,:,None]*d,axis=2).min(axis=1)/3.
    error=np.linalg.norm(screen(pin)-LOCKS,axis=1)/3.
    assert deviations.max()<.35 and error.max()<.15
    return dict(image=PHOTO,points=TRACE.tolist(),screws=LOCKS.tolist(),crop=[417,39,3],
                sampleMM=bead.tolist(),meanPX=float(deviations.mean()),maxPX=float(deviations.max()),
                lockPX=float(error.max()),size=int(len(deviations)))


def produce(root,work,tmp):
    from forebody_rear_package import export, reimport, volume
    from forebody_machine import build, CARS, specific
    from forebody_socket_fit import POCKET
    from step import check
    car=CARS[CODE]
    parents=specific(car)
    record=root/'Checks'/(CODE+'-Sockets.json')
    before=read(record)
    source=root/before['file']
    assert before['sha256']==digest(source)
    original=reimport(source,car,before['items'],**POCKET)
    parts=extra(parents[RAILS[0]])
    assert len(parts)==COUNT
    compact=extra(parents[RAILS[0]],True)
    approval=photo(work,parts)
    stock={j:p for j,p in enumerate(parts,FIRST)}
    solids,notes,groups={},[],{}
    for side,rail in enumerate(RAILS):
        start=FIRST+4*side
        stock[rail]=parents[rail]
        skin=original[rail]
        # Preserve the previously milled chassis interface and cut just
        # the new seal and its quarter-turn seat. The pin and dark centre
        # meet on separate lands. They occupy no common volume.
        for j in (start,start+1):
            insert=(seat(stock[j],np.pi*.5) if side and j==start+1 else build(stock[j],0.))
            print('Machine',rail,j,stock[j].name,flush=True)
            recess=trim(skin,insert)
            depth=volume(skin)-volume(recess)
            share=depth/volume(insert)
            assert .40<share<.92
            notes.append(dict(local=j,removed=depth,fraction=share))
            solids[j]=insert
            skin=recess
        solids[rail]=skin
        solids[start+2]=trim(build(stock[start+2],0.),hexagon(stock[start+3],.82))
        solids[start+3]=hexagon(stock[start+3],.31)
        for j in [rail,*range(start,start+4)]:
            groups[j]=(side,0)
    entries=export(tmp,car,dict(parts=stock,work=solids,original=FIRST,modes=groups),**KIT)
    seen=reimport(tmp,car,entries,**KIT)
    for entry in entries:
        i=entry['local']
        check(seen[i])
        entry.update(net=fingerprint(stock[i]))
        if i>=FIRST:entry['mobile']=fingerprint(compact[i-FIRST])
    # Independent contact checks after the STEP writer has sewn its faces.
    pairs=[]
    from itertools import combinations
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    for side,rail in enumerate(RAILS):
        j=FIRST+4*side
        for a,b in combinations((rail,*range(j,j+4)),2):
            overlap=interference(seen[a],seen[b])
            assert overlap<.00001,(a,b,overlap)
            distance=BRepExtrema_DistShapeShape(seen[a],seen[b])
            assert distance.IsDone()
            gap=float(distance.Value())
            seated=(a,b)in {(rail,j),(rail,j+1),(j+1,j+2),(j+2,j+3)}
            assert (gap<.0001)==seated,(a,b,gap,seated)
            pairs.append(dict(ids=[a,b],overlap=overlap,distance=gap,seat=seated))
    print('Commissioned',len(entries),'solids',len(pairs),'pairs',sum(p['seat'] for p in pairs),flush=True)
    sources={before['file']:before['sha256'],'Checks/'+record.name:digest(record)}
    values=dict(code=CODE,authors=authors(),file=LABEL+'.step',items=entries,sha256=digest(tmp),
                origin=sources,seats=notes,pairs=pairs,trace=approval)
    return json.loads(json.dumps(values,allow_nan=False))


def validate(data):
    assert data['code']==CODE and data['authors']==authors()
    assert [a['local'] for a in data['items']]==[*RAILS,*range(FIRST,FIRST+COUNT)]
    assert all(a['id']==a['local']+683 and a['replace']==(a['local'] in RAILS) for a in data['items'])
    assert len(data['pairs'])==20 and sum(a['seat'] for a in data['pairs'])==8
    assert data['trace']['image']==PHOTO and data['trace']['size']==12


def verify(root,data):
    validate(data)
    assert all(digest(root/p)==h for p,h in data['origin'].items())
    assert data['file']==LABEL+'.step' and digest(root/data['file'])==data['sha256']


def run(root, work, trial):
    dest = root/(LABEL+'.step')
    receipt = root/'Checks'/(LABEL+'.json')
    output = work.parent/'shared'/'exchange'/(LABEL+'.pending.step')
    mark = receipt.with_suffix('.pending')
    assert all(not p.is_symlink() and p.resolve() == p for p in (dest, receipt, mark, output))
    assert not mark.exists() and not output.exists()
    if receipt.is_file():
        verify(root, read(receipt))
        return
    assert not dest.exists()
    try:
        with output.open('xb'):
            pass
        data = produce(root, work, output)
        validate(data)
        if trial:
            return
        with mark.open('x', encoding='utf8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1, allow_nan=False)
        assert read(mark)==data and not dest.exists()
        output.rename(dest)
        try:
            verify(root, data)
            assert not receipt.exists()
            mark.rename(receipt)
        except BaseException:
            if not receipt.exists() and digest(dest)==data['sha256']:
                dest.rename(output)
            raise
    finally:
        for temp in (output, mark):
            if temp.is_file() and temp.resolve() == temp and not temp.is_symlink():
                temp.unlink()


if __name__ == '__main__':
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('--trial', action='store_true')
    opts = parser.parse_args()
    root, work = opts.root.resolve(), opts.work.resolve()
    assert root.name == 'Forebody' and work.name == 'latest' and __debug__
    setup(root)
    run(root, work, opts.trial)
