"""Local pair of seated side foils for the two Sakhir configurations."""
import json
from pathlib import Path

import numpy as np

from forebody_wall_fit import setup, read, digest
from forebody_sakhir import pair, SEATS, SPEC, REMOVE
from forebody_sakhir_survey import survey

KIT = dict(study='Sakhir intake foils', modules={0:'Outer negative Z', 1:'Outer positive Z'})


def authors():
    return {n:digest(Path(__file__).with_name(n)) for n in (
        'forebody_sakhir.py','forebody_sakhir_fit.py','forebody_sakhir_survey.py',
        'forebody_rear_package.py','forebody_joint_mesh.py','forebody_service_packet.py',
        'track_rollover.py','track_intake.py','step.py','geometry.py',
        'alternate_views.json','support_views.json','forebody_vf_throat.py','forebody_vf_survey.py')}


def machined(stock, tools):
    from step import check, shapes
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.TopAbs import TopAbs_SOLID
    from forebody_rear_package import volume
    path = [volume(stock)]
    for tool in tools:
        work = BRepAlgoAPI_Cut(stock,tool)
        assert work.IsDone()
        stock, = shapes(work.Shape(), TopAbs_SOLID)
        check(stock)
        path.append(volume(stock))
    assert path[0] > path[1] > path[2] > .50*path[0]
    return stock,path


def contacts(shape, tools):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    from step import shapes, check
    from forebody_rear_package import volume
    check(shape)
    si=BOPAlgo_CheckerSI()
    si.AddArgument(shape)
    si.SetLevelOfCheck(5)
    si.SetRunParallel(False)
    si.SetNonDestructive(True)
    si.Perform()
    assert not si.HasErrors() and si.DS().Interferences().Extent()==0
    rows=[]
    for t in tools:
        distance=BRepExtrema_DistShapeShape(shape,t)
        assert distance.IsDone()
        cut=BRepAlgoAPI_Common(shape,t)
        assert cut.IsDone()
        crossing=sum(volume(p)for p in shapes(cut.Shape(),TopAbs_SOLID))
        rows.append(dict(gap=distance.Value(),overlap=crossing))
        assert rows[-1]['gap']<.001 and crossing<.0001,rows
    return rows


def site(complete):
    # The AP214 writer changes the header date and exchange hash on a fresh
    # inspection. Identify the car by the fixed engineering inputs instead.
    return dict(code=complete['code'],count=complete['solids'],sources=complete['source'],
                stations=[complete['wheelbase'],complete['width'],*complete['contact']],
                duct=complete['cockpit'].get('Duct'))


def produce(root, work, tmp, code):
    from forebody_checks import mesh_verify, validate_solid, static_pairs, number
    from forebody_rear_package import export, reimport
    from forebody_service_packet import finish
    from forebody_machine import CARS, build, specific
    from forebody_tcam import stamp
    from assembly import shared
    car=CARS[code]
    items=specific(car)
    complete=read(root/'Checks'/(code+'-Complete.json'))
    assert complete['source'][code+'.step']==digest(root/(code+'.step'))
    options={}
    if code=='VF-26':
        from forebody_vf_throat import arch
        from forebody_throat_fit import verify as check_duct
        assert complete['solids']==1780 and 'Duct' in complete['cockpit']
        variant=root/'Checks'/'VF-26-Scoop.json'
        alt=read(variant)
        check_duct(root,alt)
        items=list(items)
        items[210]=arch(items[210],True)
        assert stamp(items[210])==alt['items'][0]['net']
        options={'Checks/'+variant.name:digest(variant),alt['file']:alt['sha256']}
    cutouts=pair(car,items)
    compact=pair(car,items,True)
    tools=[build(items[k],0.)for k in SEATS[code]]
    # Keep part IDs independent from all already installed optional parts.
    first=complete['solids']-len(shared())
    indices=REMOVE[code] or (first,first+1)
    assert first>=len(items)
    blank=items.copy()
    if REMOVE[code]:
        for j,p in zip(indices,cutouts,strict=True):
            blank[j]=p
        touched=indices
    else:
        touched=range(len(blank),len(blank)+2)
        blank.extend(cutouts)
    collisions,trials=static_pairs(car,blank,touched)
    assert len(collisions)==4 and all('Roll hoop intake' in t or 'Engine cowling' in t
                                     for t in collisions),collisions
    print('Before trim',code,sorted(collisions),trials,flush=True)
    journey={}
    stock=dict(zip(indices,cutouts,strict=True))
    solids={}
    for i,p in stock.items():
        validate_solid(car,p)
        solids[i],journey[i]=machined(build(p,0.),tools)
    packet=dict(work=solids,parts=stock,original=first,modes={i:(j,0) for j,i in enumerate(indices)})
    rows=export(tmp,car,packet,**KIT)
    pieces=reimport(tmp,car,rows,**KIT)
    wings=[]
    for j,r in enumerate(rows):
        i=r['local']
        q=pieces[i]
        joints=contacts(q,tools)
        note,(v,f,n,_)=finish(q,True)
        assert note['fallbackCount']==0 and note['section']==0 and note['error']<.00085
        points=(v+note['origin'])[:,[0,2,1]]*[1.,1.,-1.]
        assert (points[:,2]*(-1 if not j else 1)>90.).all()
        assert abs(np.max(abs(points[:,2]))-SPEC[code][2])<.002
        wings.append(points)
        r.update(contacts=joints,volumes=journey[i],net=stamp(stock[i]),
                 body=note,mesh=mesh_verify(stock[i],True),compact=mesh_verify(compact[j],True))
        if r['replace']:
            r['previous']=stamp(items[i])
        print(r['title'],joints,'triangles',len(f),'volume',r['volume'],flush=True)
    assert abs(rows[0]['volume']/rows[1]['volume']-1.) < .00001
    photo=survey(car,work,items,wings)
    for k,j in photo['views'].items():
        print(code,k,j['sizePx'],j['centrePx'],j['lipRelativePx'],flush=True)
    data=dict(code=code,file=code+'-Sakhir.step',sha256=digest(tmp),
              items=rows,authors=authors(),spec=SPEC[code],photo=photo,
              seats=[k+len(shared())for k in SEATS[code]],candidatePairs=trials,
              original=complete['solids'],fitted=complete['solids']+(0 if REMOVE[code] else 2),
              origin={**options,code+'.step':complete['source'][code+'.step']},site=site(complete))
    result=json.loads(json.dumps(data,allow_nan=False,default=number))
    validate(result)
    return result


def validate(doc):
    code=doc['code']
    assert doc['authors']==authors() and doc['spec']==list(SPEC[code])
    assert len(doc['items'])==len(doc['seats'])==2
    assert doc['fitted']==doc['original']+(0 if REMOVE[code] else 2)
    for r in doc['items']:
        assert r['id']==r['local']+683
        assert r['replace']==(r['local'] in REMOVE[code])==('previous'in r)
        assert len(r['contacts'])==2 and all(s['gap']<.001 and s['overlap']<.0001 for s in r['contacts'])
        assert r['group']==5 and r['material']==0 and r['body']['fallbackCount']==0
        assert r['volume']>0. and r['compact']['mobileArea']>0.
    assert set(doc['photo']['views'])=={'Side','Track','Angle'}
    for k,v in doc['photo']['views'].items():
        assert max(abs(t) for t in v['sizePx'])<8.
        if k=='Side':
            assert max(abs(t) for t in v['lipRelativePx'])<4.


def verify(root,doc):
    validate(doc)
    assert doc['file']==doc['code']+'-Sakhir.step'
    assert digest(root/doc['file'])==doc['sha256']
    assert all(digest(root/k)==v for k,v in doc['origin'].items())
    row=read(root/'Checks'/(doc['code']+'-Complete.json'))
    assert site(row)==doc['site'] and row['solids']==doc['original']
    for k,v in row['source'].items():
        assert digest(root/k)==v,k


def run(root,work,code,trial,refresh=False):
    import os
    target=code+'-Sakhir'
    dest=root/(target+'.step')
    receipt=root/'Checks'/(target+'.json')
    output=work.parent/'shared/exchange'/(target+'.pending.step')
    mark=receipt.with_suffix('.pending')
    assert all(not p.is_symlink() and p.resolve()==p for p in (dest,receipt,mark,output))
    assert not mark.exists() and not output.exists() and dest.exists()==receipt.exists()
    snapshots={}
    if receipt.is_file():
        old=read(receipt)
        if not refresh or old['authors']==authors():
            verify(root,old)
            print('Checked',code,flush=True)
            return
        folder=work.parent/'shared'/'v1_baseline'
        for path in (dest,receipt):
            before=folder/(code+'-BeforeDuctSakhir'+path.suffix)
            assert before.is_file() and before.resolve()==before and before.samefile(path)
            snapshots[path]=before
        assert old['sha256']==digest(dest) and old['code']==code
        for name,sha in old['authors'].items():
            if name!='forebody_sakhir_fit.py':
                assert authors()[name]==sha
    try:
        with output.open('xb'):
            pass
        data=produce(root,work,output,code)
        if snapshots and code=='RB22':
            # No geometry change is permissible on the non-Haas kit.
            assert data['photo']==old['photo']
            for r,q in zip(data['items'],old['items'],strict=True):
                assert r['net']==q['net'] and r['id']==q['id']
                assert abs(r['volume']-q['volume'])<.002
            data['sha256']=old['sha256']
        if trial:
            return
        with mark.open('x',encoding='utf8') as f:
            json.dump(data,f,ensure_ascii=False,indent=1,allow_nan=False)
        assert read(mark)==data
        if snapshots:
            assert all(p.samefile(q)for p,q in snapshots.items())
        else:
            assert not dest.exists() and not receipt.exists()
        changed=not snapshots or code!='RB22'
        if changed:
            output.replace(dest)
        try:
            verify(root,data)
            mark.replace(receipt)
        except BaseException:
            if changed and digest(dest)==data['sha256']:
                if snapshots:
                    os.link(snapshots[dest],output)
                    output.replace(dest)
                else:
                    dest.rename(output)
            raise
    finally:
        for tmp in (output,mark):
            if tmp.is_file() and tmp.resolve()==tmp and not tmp.is_symlink():
                tmp.unlink()


if __name__ == '__main__':
    from argparse import ArgumentParser
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('work',type=Path)
    parser.add_argument('--trial',action='store_true')
    parser.add_argument('--refresh-duct',action='store_true',help='Update the existing kit from its pre-inlet snapshot')
    options=parser.parse_args()
    setup(options.root)
    for car_code in SPEC:
        run(options.root.resolve(),options.work.resolve(),car_code,options.trial,options.refresh_duct)
