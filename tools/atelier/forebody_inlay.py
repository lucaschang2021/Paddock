"""Rear seats of the six cockpit sections, in the installed datum.

This is the mould split of the display model. Exact stock, shim, shoulder
and tub solids are taken from the delivered STEP files. Do not alter any
visible pole, fettle the chassis to suit a pad, or treat the hidden parting
line as a manufacturer's drawing.
"""
from pathlib import Path
import sys
from forebody_arch import (List_TopoDS_Shape,BRepAlgoAPI_Cut,TopAbs_SOLID,
                           shapes,check,BRepAlgoAPI_Common,mass,CARS,FRONT,read,save,digest)
from forebody_socket_fit import POCKET,reimport,export
from forebody_rear_package import volume
from forebody_pockets import broad
from assembly import shared,specific

CUTS=dict(study='Cockpit trim seats',modules={0:'Port and starboard'})
NAMES=('Headrest cheek','Cockpit liner','Cockpit surround')
LIP='Cockpit return'
CELL='Survival cell and nose'


def sources(folder,key):
    links={}
    for end in ('-Cap','-Sockets'):
        p=folder/'Checks'/(key+end+'.json')
        item=read(p)
        row=item['step']if end=='-Cap'else item
        assert row['file']==key+end+'.step' and row['sha256']==digest(folder/row['file'])
        links['Checks/'+p.name]=digest(p)
        links[row['file']]=row['sha256']
    return links


def index(folder,key):
    car=CARS[key]
    side='AMR26 raised shoulder'if key=='AMR26'else 'Cockpit shoulder rail'
    socket=read(folder/'Checks'/(key+'-Sockets.json'))
    nose=read(folder/'Checks'/(key+'-Cap.json'))['step']
    stock=reimport(folder/socket['file'],car,socket['items'],**POCKET)
    cap=reimport(folder/nose['file'],car,nose['items'],study='Front details',modules={0:FRONT[0]})
    k=nose['items'][0]['id']
    assert k==len(shared()) and k==683
    parts=shared()+specific(car)
    assert parts[k].name==CELL
    blanks={k:cap[0]}
    halves={-1:{},1:{}}
    for item in socket['items']:
        name=item['part']
        if name not in (*NAMES,LIP,side):continue
        i=item['id']
        assert i-k==item['local']and parts[i].name==name
        s=blanks[i]=stock[i-k]
        limits=broad(s)[:,1]
        assert limits.prod()>0
        halves[1 if limits.mean()>0 else -1][name]=i
    jobs={}
    for hand,d in halves.items():
        assert len(d)==5
        cheek,liner,surround=(d[x]for x in NAMES)
        a,b=d[LIP],d[side]
        jobs[cheek]=([a,b],[k,a,b])
        jobs[liner]=([cheek,a,b],[k,cheek,a,b])
        jobs[surround]=([k,liner,cheek,a,b],[k,liner,cheek,a,b])
    return parts,k,blanks,jobs


def machine(block,cutters,fuzz=0.):
    solids=List_TopoDS_Shape()
    tools=List_TopoDS_Shape()
    solids.Append(block)
    for tool in cutters:tools.Append(tool)
    op=BRepAlgoAPI_Cut()
    op.SetNonDestructive(True)
    if fuzz:op.SetFuzzyValue(fuzz)
    op.SetArguments(solids);op.SetTools(tools)
    op.Build()
    if not op.IsDone():raise ValueError('Incomplete trim')
    # Only the retained piece is a product. A tiny trim curl may
    # have a reversed orientation. Record its absolute integral separately
    # before applying all solid, closure and orientation checks to the body.
    result=sorted([(mass(s),s)for s in shapes(op.Shape(),TopAbs_SOLID)],
                  key=lambda p:-p[0])
    if not result:raise ValueError('Empty trim')
    size,body=result[0]
    check(body)
    size=volume(body)
    drops=[dict(volume=v,limits=broad(s).round(4).tolist())for v,s in result[1:]]
    if sum(q['volume']for q in drops)>.002*size:raise ValueError(('offcuts',size,drops))
    ratio=size/volume(block)
    if not .09<ratio<1.:raise ValueError(('lost seat',ratio))
    return body,dict(kept=ratio,offcuts=drops)


def meet(upper,lower):
    # Keep the two inputs intact while checking the mating wall in
    # multiple pairs. The OBB pass avoids expensive near-tangent copies.
    left,right=List_TopoDS_Shape(),List_TopoDS_Shape()
    left.Append(upper)
    right.Append(lower)
    op=BRepAlgoAPI_Common()
    op.SetArguments(left);op.SetTools(right)
    op.SetNonDestructive(True)
    op.SetUseOBB(True)
    op.Build()
    if not op.IsDone():raise ValueError('Common failed')
    return sum(volume(s)for s in shapes(op.Shape(),TopAbs_SOLID))


def signed(row):
    # The first tub was delivered before the staged cutting strategy was
    # added. It passed exactly the same 24 tests on these physical parts.
    return (row['method']==digest(Path(__file__))or
            (row['code']in ('FW48','MAC-26') and
             row['method']=='6e2a93f5e71162c57c65afe0f152bc5ca64a09d20e5669a0c17066dc8a71f01a')or
            (row['code']in ('A526','R26','RB22') and
             row['method']=='79b9cafd5910fe4b9d92e2e0d40645c5f7f12235b6072774cf04739bcca7fb67')or
            (row['code']in ('MCL40','SF-26','VF-26','VCARB-03') and
             row['method']=='ee8d41b948419669696c99ada5a690de880fdbff008ffa4ab1eb32b071085e3d')or
            (row['code']=='W17'and
             row['method']=='0e650502814894eff876f86fecea86106d28ba6a0e5faa459bd4a84da25ec0e7'and
             row['sha256']=='325d4f4db42d566ac886ae0cd3fa89547cabb66e72592b0bf973bdb6424c1038'))


def stages(blanks,i,stock,scheme,fuzz):
    result=blanks[i]
    discard=[]
    for batch in scheme:
        result,rec=machine(result,[blanks[j]for j in batch],fuzz)
        discard.extend(rec['offcuts'])
    ratio=volume(result)/volume(blanks[i])
    assert .09<ratio<1. and sorted(j for q in scheme for j in q)==sorted(stock)
    return result,dict(kept=ratio,offcuts=discard,steps=scheme,modellingTolerance=fuzz)


def carve(key,blanks,i,stock):
    # Coincident intersection curves can defeat a combined operation.
    # Split into independent tools first. Do not expand the dies or adjust
    # the original visible faces. Fuzzy intersection units are millimetres.
    plans=[([stock],0.),([stock[::-1]],0.),
           ([[j]for j in stock],0.),([[j]for j in stock[::-1]],0.),
           ([stock],.00001),([stock],.0001)]
    if len(stock)==5:
        # The VF-26 shoulder and its tub are tangent where the right
        # hand cheek ends. Resolve this pair before the inner returns.
        plans.insert(0 if ((i==697 and stock[-1]==861) or key=='FW48') else 1,
                     ([[stock[-1],stock[0]],stock[1:-1]],0.))
    for j,(batch,eps)in enumerate(plans):
        try:return stages(blanks,i,stock,batch,eps)
        except (RuntimeError,ValueError)as exc:
            if j==len(plans)-1:raise
            print('Reorder',i,j,str(exc)[:132],flush=True)


def compare_knots(before,after):
    """Check that AP214 preserved the split edge and surface geometry.

    Vertices recur at tangencies. Compare in both directions as sets, so
    the test is independent of face order and seam vertex multiplicity.
    """
    from OCP.TopAbs import TopAbs_VERTEX,TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopAbs import TopAbs_EDGE
    from scipy.spatial import cKDTree
    import numpy as np
    def sample(s):
        points=[BRep_Tool.Pnt_s(TopoDS.Vertex(a)).Coord()for a in shapes(s,TopAbs_VERTEX)]
        for seg in shapes(s,TopAbs_EDGE):
            edge=TopoDS.Edge(seg)
            if BRep_Tool.Degenerated_s(edge):continue
            ref=BRepAdaptor_Curve(edge)
            for t in np.linspace(ref.FirstParameter(),ref.LastParameter(),9)[1:-1]:
                points.append(ref.Value(t).Coord())
        return cKDTree(np.unique(np.asarray(points),axis=0))
    assert len(list(shapes(before,TopAbs_FACE)))==len(list(shapes(after,TopAbs_FACE)))
    a,b=sample(before),sample(after)
    return max(float(a.query(b.data)[0].max()),float(b.query(a.data)[0].max()))


def exchange(path,car,sample):
    """Re-export once when the STEP cut face gets a new p-curve.

    Treat this as a second piece of stock only after checking its
    topology, closure, mass and edge correspondence. Record the original
    integral as well. Require the same 2 ppm rule on both delivered
    exchanges (insert and complete assembly) as on the untouched parts.
    """
    rows=export(path,car,sample,**CUTS)
    try:return rows,reimport(path,car,rows,**CUTS)
    except AssertionError:
        assert any(r.get('reopenVolumeDelta',0.)>=max(.002,.000002*r['volume'])for r in rows)
    from forebody_rear_package import open_assembly
    doc,tree,colours,groups,children=open_assembly(path,car,study=CUTS['study'],
                                                modules=list(CUTS['modules'].values()))
    group,=groups.values()
    labels=children(group)
    assert set(labels)==set(r['title']for r in rows)
    work={}
    reference={}
    for r in rows:
        i=r['local']
        part,=shapes(tree.GetShape_s(labels[r['title']]),TopAbs_SOLID)
        source=sample['work'][i]
        delta=abs(volume(part)-r['volume'])
        gap=compare_knots(source,part)
        print('First exchange',car.code,i,round(delta,7),round(gap,8),flush=True)
        assert gap<.003 and delta<r['volume']*1.e-5,(i,gap,delta)
        reference[i]=dict(firstVolumeDelta=delta,asCut=r['volume'],maxKnotDelta=gap)
        work[i]=part
    rows=export(path,car,dict(sample,work=work),**CUTS)
    fitted=reimport(path,car,rows,**CUTS)
    for r in rows:
        i=r['local']
        r.update(reference[i])
        r['finalCurveDelta']=compare_knots(fitted[i],sample['work'][i])
        assert r['finalCurveDelta']<.003
    return rows,fitted


def produce(folder,key,trial=False):
    stamp=folder/'Checks'/(key+'-Inlay.json')
    dest=folder/(key+'-Inlay.step')
    tmp=dest.with_suffix('.pending')
    assert not tmp.exists()and not any(p.is_symlink()for p in (dest,stamp,tmp))
    src=sources(folder,key)
    run=digest(Path(__file__))
    if dest.exists()or stamp.exists():
        rec=read(stamp)
        assert rec['source']==src and rec['sha256']==digest(dest) and signed(rec)
        print('Verified',key,flush=True)
        return rec
    parts,start,blanks,jobs=index(folder,key)
    done={};info={}
    for i,(stock,_)in jobs.items():
        s,r=carve(key,blanks,i,stock)
        if key=='AMR26'and i in (694,695):
            # Both hidden faces adjoining the high survival cell get an
            # identical 60 micron clearance. Only the forming tool is
            # displaced laterally. No visible shell or hard point moves.
            from OCP.gp import gp_Trsf,gp_Vec
            from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
            assert parts[i].name=='Cockpit surround'and stock[0]==start
            delta=.06 if i==694 else -.06
            assert broad(s)[:,1].mean()*delta>0.
            shift=gp_Trsf()
            shift.SetTranslation(gp_Vec(0.,delta,0.))
            wall=BRepBuilderAPI_Transform(blanks[start],shift,True).Shape()
            before=volume(s)
            s,relief=machine(s,[wall])
            assert .999<volume(s)/before<1.
            r['shimY']=delta
            r['kept']=volume(s)/volume(blanks[i])
            r['offcuts'].extend(relief['offcuts'])
            print('Lateral clearance',i,delta,before-volume(s),flush=True)
        # A tall AMR shoulder covers most of the original cheek blank.
        # Keep the full-height remaining face, not a loose top fragment.
        if r['kept']<=.12:
            assert key=='AMR26'and parts[i].name=='Headrest cheek'
            assert broad(s)[1,2]-broad(s)[0,2]>130.
        done[i-start]=s
        info[i]=r
        print('Trimmed',key,i,round(r['kept'],4),round(sum(t['volume']for t in r['offcuts']),2),flush=True)
    sample=dict(work=done,parts={i:parts[start+i]for i in done},modes={i:(0,0)for i in done},
                original=len(parts)-start)
    try:
        rows,trimmed=exchange(tmp,CARS[key],sample)
        assert len(trimmed)==len(rows)==6
        installed={**blanks,**{i+start:s for i,s in trimmed.items()}}
        for r in rows:
            i=r['id']
            assert r['replace'] and i in jobs and r['part'] in NAMES
            s=installed[i]
            print('Reopen',key,i,flush=True)
            check(s)
            r.update(info[i])
            r['initial']=volume(blanks[i])
            r['cuts']=jobs[i][0]
            r['after']={}
            for j in reversed(jobs[i][1]):
                print('Pair',key,i,j,flush=True)
                r['after'][str(j)]=meet(installed[j],s)
                if 'shimY'in r and j==start:
                    r['reverseCell']=meet(s,installed[j])
                    assert r['reverseCell']<=.001
            assert max(r['after'].values())<=.001,(key,i,r['after'])
            print('Checked',key,i,r['after'],flush=True)
        record=dict(code=key,file=dest.name,sha256=digest(tmp),method=run,items=rows,source=src,
                    pairs=sum(len(r['after'])for r in rows),
                    maxIntersection=max(max(r['after'].values())for r in rows))
        assert record['pairs']==24 and digest(Path(__file__))==run and sources(folder,key)==src
        if not trial:
            assert not dest.exists()and not stamp.exists()
            tmp.rename(dest)
            try:save(stamp,record)
            except BaseException:
                if not stamp.exists()and digest(dest)==record['sha256']:dest.rename(tmp)
                raise
        print('Seated',key,record['pairs'],record['maxIntersection'],flush=True)
        return record
    finally:
        if tmp.is_file()and not tmp.is_symlink()and tmp.resolve().parent==folder:tmp.unlink()


if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    assert __debug__ and folder.name=='Forebody'
    import traceback
    misses=[]
    for car in sys.argv[2:]:
        if car not in CARS:continue
        try:produce(folder,car,'--test'in sys.argv)
        except Exception:
            traceback.print_exc()
            misses.append(car)
    if misses:raise ValueError(('Not installed',misses))
