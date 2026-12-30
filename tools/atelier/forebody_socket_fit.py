"""Seat the separated main ring and rear supports, keeping stock body fit.

Taper bores and stud shoulders retain the stock coordinates. Cut removable
foam and removable panels to the pad blank. Do not emboss its rebate on the
inside of the headrest. Reopen every part before accepting it.
"""
from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.gp import gp_Pnt
from forebody_step_join import CARS,save,read,digest
from forebody_pockets import (source,POCKET,pad_cut,relief,RAIL,PAD,RING,STUD,broad,pocket)
from forebody_arch import overlap
from forebody_rear_package import reimport,export
from forebody_burial import shorten
from step import check,build
import forebody_pockets
import forebody_burial
import forebody_hardware

KNOWN={'a69e051d59227d7e45008ee4077485488f526aaaec2655cf5d259a172b93ada8',
       '01ef62ca479229a8b16b87b4eb79d2cc115a2663ca3103094cfbf787da5daa93',
       '75fe9a8631461f6e154c1384912de58d5e734afcc307f07dc18f44d1371c0ab3'}


PRE_RAISE='dfe938048f55c47c8ca9aba2147ae35500e2bc5e5e920564a28d5bc295b6de7c'
FIRST='95cb149def1ef1f5f29a9b2932504dd887f6f8bb28d6deeed8b40829149be095'


def pad_tool(code,part,stock):
    # The short Haas support intersects a shoulder knot with the larger
    # allowance. Use equal relief on both cheeks, retaining the .4 end.
    if code!='VF-26':return pad_cut(part,stock)
    for a,b in zip(broad(build(part,0.)),broad(stock)):
        assert abs(a-b).max()<.02
    v=part.data[0].copy()
    mid=v.mean(axis=1,keepdims=True)
    v=mid+(v-mid)*1.005
    v[0,:,0]-=.4
    v[-1,:,0]+=.4
    result=build(replace(part,data=(v,*part.data[1:]),seams=()),0.)
    check(result)
    return result


def skirt(part):
    # Leave the end seats at X=64 and X=305. Clear the radial mould line.
    v=part.data[0].copy()
    mid=v.mean(axis=1,keepdims=True)
    v=mid+1.0028*(v-mid)
    result=build(replace(part,data=(v,*part.data[1:]),seams=()),0.)
    check(result)
    return result


def limited(s,tool):
    lo,hi=broad(s)
    box=BRepPrimAPI_MakeBox(gp_Pnt(*(lo-8.)),gp_Pnt(*(hi+8.))).Shape()
    op=BRepAlgoAPI_Common(tool,box)
    assert op.IsDone()
    return op.Shape()


def prepare(root,code,refs):
    car=CARS[code]
    items,stock,files,possible=source(root,car)
    assert refs['source'][code+'.step']==files[code+'.step']
    assert refs['method']==digest(Path(forebody_hardware.__file__))
    assert refs['sha256']==digest(root/refs['file'])
    files[refs['file']]=refs['sha256']
    beam,=(i for i,q in items.items()if q.name==RAIL)
    x=refs['seat']['station']
    blanks={beam:shorten(relief(items[beam],stock[beam]),x+.28)}
    stock[beam]=shorten(stock[beam],x)
    sizes={}
    for j,item in items.items():
        if item.name==PAD:
            blanks[j]=pad_tool(code,item,stock[j])
            sizes[j]=skirt(item)
    def tools(i):
        q={}
        for j in possible[i]:
            key=items[j].name
            if key==RAIL:q[j]=blanks[j]
            elif key==PAD and items[i].name=='Headrest cheek':q[j]=blanks[j]
            elif key==PAD and items[i].name in ('Cockpit shoulder rail','Engine cowling','AMR26 raised shoulder'):q[j]=sizes[j]
            else:q[j]=stock[j]
        return q
    return items,stock,files,possible,tools


def fit(code,i,items,stock,tools):
    order=list(tools)
    flip=sorted(order,key=lambda j:items[j].name==RAIL)
    if (code=='W17' and i==42)or(code=='VF-26' and items[i].name=='Headrest cheek'):
        order,flip=flip,order
    for turn,seq in enumerate((order,flip,order[::-1])):
        try:
            result=pocket(i,stock,{j:tools[j]for j in seq})
            if result:
                _,note=result
                note['order']=seq
            return result
        except (ValueError,RuntimeError)as exc:
            if turn==2:raise
            print('Change order',i,str(exc)[:90],flush=True)


def inspect(code,i,s,items,stock,ids):
    residual={};gap={}
    for j in ids:
        name=items[j].name
        # Each turned insert is a subset of the unmachined blank used
        # in these tests. The clipping planes lie outside the socket by 8 mm.
        tool=stock[j]
        volume=overlap(s,limited(s,tool)if name==RAIL else tool)
        if volume>.001:raise ValueError(('overlap',code,i,j,volume))
        residual[j]=volume
        if items[i].name in ('Headrest cheek','Cockpit shoulder rail','AMR26 raised shoulder') and name in (RAIL,PAD):
            sep=BRepExtrema_DistShapeShape(s,tool)
            if not sep.IsDone()or sep.InnerSolution():raise ValueError(('inside',code,i,j))
            if (items[i].name=='Headrest cheek' or name==RAIL)and sep.Value()<.025:
                raise ValueError(('gap',code,i,j,sep.Value()))
            gap[j]=sep.Value()
    return dict(after=residual,clearanceMM=gap)


def package(root,code,trial=False):
    path=root/(code+'-Sockets.step')
    note=root/'Checks'/(code+'-Sockets.json')
    tmp=path.with_suffix('.pending')
    assert not tmp.exists()and not any(f.is_symlink()for f in (path,note,tmp))
    method=digest(Path(__file__))
    libs={Path(m.__file__).name:digest(Path(m.__file__)) for m in (forebody_pockets,forebody_burial)}
    mount=read(root/'Checks'/(code+'-Mount.json'))
    old=None
    if path.exists()or note.exists():
        old=read(note)
        assert digest(path)==old['sha256']
        for key,value in old['source'].items():
            if key==mount['file']and value==mount.get('trial',{}).get('sha256'):continue
            assert digest(root/key)==value
        if old['method']==method:
            assert old['libs']==libs and old['source'][mount['file']]==mount['sha256']
            print('Current',code,flush=True)
            return old
        assert old['method']in KNOWN or old['method'] in (FIRST,PRE_RAISE)
    print('Opening',code,flush=True)
    items,stock,files,possible,tools=prepare(root,code,mount)
    if old and (old['method']==FIRST or (old['method']==PRE_RAISE and code!='AMR26')):
        # Re-read unchanged cars and re-check the actual seating solids,
        # preserving their identity and the author of the STEP.
        assert (code!='VF-26' or old['method']==PRE_RAISE) and old['libs']==libs and old['source']==files
        actual=reimport(path,CARS[code],old['items'],**POCKET)
        for r in old['items']:
            i=r['local']
            assert r['replace'] and r['id']>=0
            r.update(inspect(code,i,actual[i],items,stock,possible[i]))
        peak=max(max(r['after'].values())for r in old['items'])
        assert sum(len(r['after']) for r in old['items'])==old['pairs']
        assert peak<=.001 and digest(path)==old['sha256']
        old.update(producer=old.get('producer',old['method']),method=method,maxIntersection=peak)
        if not trial:save(note,old)
        print('Rechecked',code,len(old['items']),old['pairs'],peak,flush=True)
        return old
    done={};stats={}
    for i in possible:
        print('Seat',code,i,items[i].name,flush=True)
        result=fit(code,i,items,stock,tools(i))
        if result:done[i],stats[i]=result
    assert len(done)>=9
    packet=dict(work=done,parts=items,modes={i:(0,0)for i in done},original=max(items)+1)
    try:
        rows=export(tmp,CARS[code],packet,**POCKET)
        actual=reimport(tmp,CARS[code],rows,**POCKET)
        assert set(actual)==set(done)
        for r in rows:
            i=r['local']
            print('Verify',code,i,items[i].name,flush=True)
            assert r['replace'] and r['id']>=0
            r.update(stats[i])
            r.update(inspect(code,i,actual[i],items,stock,possible[i]))
        biggest=max(max(r['after'].values())for r in rows)
        pairs=sum(len(q['after'])for q in rows)
        result=dict(code=code,file=path.name,sha256=digest(tmp),method=method,libs=libs,
                    source=files,items=rows,maxIntersection=biggest,pairs=pairs,
                    radialReliefMM=.18,endExtensionMM=.28,headrestScale=1.005 if code=='VF-26' else 1.008,panelScale=1.0028)
        assert digest(Path(__file__))==method
        assert all(digest(root/k)==v for k,v in files.items())
        if old:
            assert digest(path)==old['sha256']
            result['trial']=dict(sha256=old['sha256'],method=old['method'])
        if not trial:
            tmp.replace(path)
            save(note,result)
        print('Finished',code,len(rows),pairs,biggest,flush=True)
        return result
    finally:
        if tmp.is_file()and not tmp.is_symlink():tmp.unlink()


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('codes',nargs='+',choices=CARS)
    ap.add_argument('--trial',action='store_true')
    args=ap.parse_args()
    assert __debug__
    for code in args.codes:package(args.folder,code,args.trial)
