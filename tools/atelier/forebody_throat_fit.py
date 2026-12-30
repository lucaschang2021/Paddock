"""VF-26 paired intake cassettes, kept in the existing car's frame."""
from pathlib import Path
import json

import numpy as np

from forebody_wall_fit import setup, read, digest
from forebody_sakhir_fit import contacts
from forebody_vf_throat import CODE,LIP,IDS,LABEL,FIRST,fit
from forebody_vf_survey import measure,FILES

KIT=dict(study='VF-26 inlet',modules={0:'Bellmouth',1:'Left divider',2:'Right divider'})
TYPES=('Duct','Scoop')


def authors():
    return {s:digest(Path(__file__).with_name(s)) for s in (
        'forebody_throat_fit.py','forebody_vf_throat.py','forebody_vf_survey.py',
        'forebody_rear_package.py','forebody_joint_mesh.py','forebody_service_packet.py',
        'track_rollover.py','step.py','geometry.py','oblique.json','support_views.json')}


def machine(blank,datum):
    from forebody_rear_package import volume
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.TopAbs import TopAbs_SOLID
    from step import shapes,check
    test=BRepAlgoAPI_Cut(blank,datum)
    assert test.IsDone()
    piece,=shapes(test.Shape(),TopAbs_SOLID)
    check(piece)
    fraction=volume(piece)/volume(blank)
    assert .83<fraction<1.,fraction
    return piece,fraction


def seating(ribs,duct):
    # Prove the trimmed faces touch the return at *both* ends, rather than
    # accepting a single common vertex near a corner as evidence of contact.
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.TopAbs import TopAbs_VERTEX
    from OCP.BRep import BRep_Tool
    from OCP.TopoDS import TopoDS
    from step import shapes
    result=[]
    for bit in ribs:
        proof,=contacts(bit,[duct])
        ring=[]
        for v in shapes(bit,TopAbs_VERTEX):
            y=BRep_Tool.Pnt_s(TopoDS.Vertex(v)).Z()
            gap=BRepExtrema_DistShapeShape(v,duct)
            assert gap.IsDone()
            if gap.Value()<.001:
                ring.append(y)
        assert len(ring)>=2 and max(ring)-min(ring)>120.,ring
        result.append(dict(proof,rangeMM=[min(ring),max(ring)]))
    space=BRepExtrema_DistShapeShape(*ribs)
    assert space.IsDone() and space.Value()>6.
    return result,space.Value()


def produce(root, work, tmp, tag):
    from forebody_checks import mesh_verify,validate_solid,static_pairs,number
    from forebody_rear_package import export,reimport
    from forebody_service_packet import finish
    from forebody_machine import CARS,build,specific
    from forebody_tcam import stamp
    from assembly import shared
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape

    car=CARS[CODE]
    pieces=specific(car)
    wide=tag==TYPES[1]
    assert len(pieces)==1076 and len(shared())==683
    changed=fit(pieces,wide=wide)
    coarse=fit(pieces,True,wide)
    before,n=static_pairs(car,pieces,[LIP])
    after,m=static_pairs(car,changed[:-2],[LIP])
    assert not (after-before) and len(before)==4,(before,after)
    start=len(pieces)
    hits,checked=static_pairs(car,changed,[start,start+1])
    assert len(hits)==2 and all('Roll hoop intake' in h for h in hits),hits
    stock=dict(zip(IDS,[changed[LIP],*changed[-2:]],strict=True))
    for q in stock.values():
        validate_solid(car,q)
    compact=dict(zip(IDS,[coarse[LIP],*coarse[-2:]],strict=True))
    inlet=build(stock[LIP],0.)
    pieces3={LIP:inlet}
    retained={}
    for i in IDS[1:]:
        pieces3[i],retained[i]=machine(build(stock[i],0.),inlet)
    packet=dict(work=pieces3,parts=stock,original=FIRST,modes={i:(j,0) for j,i in enumerate(IDS)})
    records=export(tmp,car,packet,**KIT)
    reread=reimport(tmp,car,records,**KIT)
    witnesses,span=seating([reread[i] for i in IDS[1:]],reread[LIP])
    space=[]
    for i in (215,225):
        assert pieces[i].name=='Transmitter cover screw'
        gap=BRepExtrema_DistShapeShape(reread[LIP],build(pieces[i],0.))
        assert gap.IsDone() and gap.Value()>.22
        space.append(gap.Value())
    for j,r in enumerate(records):
        i=r['local']
        r.update(net=stamp(stock[i]),mesh=mesh_verify(stock[i],True),compact=mesh_verify(compact[i],True))
        if i==LIP:
            r['parent']=stamp(pieces[LIP])
        else:
            info,(v,f,_,_)=finish(reread[i],False)
            assert info['fallbackCount']==0 and info['error']<.001
            r.update(seat=witnesses[j-1],retained=retained[i],body=info)
        print(tag,r['title'],round(r['volume'],2),'mm3',r.get('seat',space),flush=True)
    note=measure(pieces[LIP],changed[LIP],changed[-2:],wide)
    photo=work.parent/'shared'/'reference'/note['file']
    note['sha256']=digest(photo)
    print(tag,'width',note['before']['widthMAE'],note['after']['widthMAE'],
          'vanes',note['mean'],'global',note['after']['drift'],flush=True)
    doc=dict(code=CODE,tag=tag,file=CODE+'-'+tag+'.step',sha256=digest(tmp),items=records,
             tabs=wide,origin=digest(root/(CODE+'.step')),authors=authors(),session=note,
             neighbours=sorted(after),mounts=sorted(hits),candidatePairs=n+m+checked,
             clearance=span,cameraScrews=space)
    result=json.loads(json.dumps(doc,default=number,allow_nan=False))
    validate(result)
    return result


def validate(doc):
    wide=doc['tag']==TYPES[1]
    assert doc['tag'] in TYPES and doc['tabs']==wide and doc['code']==CODE
    assert doc['authors']==authors() and doc['file']==CODE+'-'+doc['tag']+'.step'
    assert [r['local']for r in doc['items']]==list(IDS)
    assert doc['clearance']>6. and min(doc['cameraScrews'])>.22
    for r in doc['items']:
        assert r['group']==5 and r['id']==683+r['local']
        assert r['compact']['mobileArea']>0. and r['volume']>0.
        if r['replace']:
            assert r['local']==LIP and r['part']=='Roll hoop intake'
        else:
            assert r['part']==LABEL and r['material']==0
            assert r['seat']['gap']<.001 and r['seat']['overlap']<.0001
            assert np.ptp(r['seat']['rangeMM'])>120. and r['body']['fallbackCount']==0
    report=doc['session']
    assert report['file']==FILES[wide] and len(report['splitterErrors']) in (9,16)
    assert report['after']['widthMAE']<2.1<report['before']['widthMAE']
    assert report['after']['average']<report['before']['average']
    assert report['mean']<(2. if wide else 8.)


def verify(root,doc):
    validate(doc)
    assert digest(root/doc['file'])==doc['sha256']
    assert digest(root/(CODE+'.step'))==doc['origin']


def run(root, work, tag, trial):
    target=CODE+'-'+tag
    dest=root/(target+'.step')
    receipt=root/'Checks'/(target+'.json')
    output=work.parent/'shared/exchange'/(target+'.pending.step')
    mark=receipt.with_suffix('.pending')
    assert all(not p.is_symlink() and p.resolve()==p for p in (dest, receipt, mark, output))
    assert not mark.exists() and not output.exists()
    if receipt.is_file():
        verify(root,read(receipt))
        print('Checked',tag,flush=True)
        return
    assert not dest.exists()
    try:
        with output.open('xb'):
            pass
        data=produce(root,work,output,tag)
        if trial:
            return
        with mark.open('x',encoding='utf8') as f:
            json.dump(data,f,ensure_ascii=False,indent=1,allow_nan=False)
        assert read(mark)==data and not dest.exists()
        output.rename(dest)
        try:
            verify(root,data)
            mark.rename(receipt)
        except BaseException:
            if not receipt.exists() and digest(dest)==data['sha256']:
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
    options=parser.parse_args()
    setup(options.root)
    for tag in TYPES:
        run(options.root.resolve(),options.work.resolve(),tag,options.trial)
