"""Assemble and reopen a full, editable CAD car from the delivered STEP layers.

Input is the actual AP214 solids on disk. No tessellation, meshing, third
party downloads or duplicate stock cars. Keep at most one active export.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import os
import sys

for key,value in (('SERIES','track'),('FOREBODY','equipped'),('SECTION_PASS','fitted'),('RETURN','fitted')):
    os.environ['ATELIER_'+key]=value

from OCP.TopAbs import TopAbs_SOLID
from OCP.TopLoc import TopLoc_Location
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from assembly import GROUPS,shared,specific
from grid import GRID
from step import (TDocStd_Document,TCollection_ExtendedString,XCAFDoc_DocumentTool,
                  name,colour,XCAFDoc_ColorGen,STEPCAFControl_Writer,IFSelect_RetDone,shapes)
from verify import open_assembly,reimport
from forebody_rear_package import (reimport as read_changes,STUDY as REAR_STUDY,
                                   MODULES as REAR_MODULES)
from forebody_rim_package import META as RIM_META

CARS={c.code.replace(' ','-'):c for c in GRID}
FRONT=('Forebody shell','Wing and vane','Lower Halo')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path,record):
    temp=path.with_suffix('.pending')
    if path.is_symlink() or temp.is_symlink() or temp.exists():
        raise FileExistsError(path)
    temp.write_text(json.dumps(record,allow_nan=False,indent=1)+'\n',encoding='utf8')
    temp.replace(path)


def identity(parts):
    numbers=Counter()
    for p in parts:
        numbers[p.name]+=1
        yield GROUPS[p.group],f'{p.name} {numbers[p.name]:02d}'


def labels(path,car):
    doc,tree,_,groups,children=open_assembly(path,car)
    index={}
    for title,branch in groups.items():
        for label,target in children(branch).items():
            obj,=shapes(tree.GetShape_s(target),TopAbs_SOLID)
            index[(title,label)]=obj
    return index


def changes(folder,code,parts):
    checked=folder/'Checks'
    fitted=read(checked/'Fits.json')[code]
    base=folder/(code+'.step')
    assets={base.name:digest(base)}
    assert assets[base.name]==fitted['asset']
    changed={}
    visible={}
    total=len(parts)
    extra=[]
    for suffix in ['Rim','Front','Rear']:
        note=checked/(code+'-'+suffix+'.json')
        if suffix=='Front' and code not in ('AMR26','W17','RB22','MCL40'):continue
        row=read(note)
        if suffix=='Front':
            assert row['baseline']==assets[base.name]
            row=row['step']
            meta=dict(study='Front details',modules={t['sg']:FRONT[t['sg']] for t in row['items']})
        elif suffix=='Rear':
            assert row['count']==total+12
            meta=dict(study=REAR_STUDY,modules=REAR_MODULES)
        else:meta=RIM_META
        path=folder/(code+'-'+suffix+'.step')
        assert row['file']==path.name and digest(path)==row['sha256']
        assets[path.name]=row['sha256']
        loaded=read_changes(path,CARS[code],row['items'],**meta)
        for item in sorted(row['items'],key=lambda t:t['id']):
            i=item['id']
            assert i not in changed and i not in fitted['cut']
            if item['replace']:
                assert 0<=i<total
                p=parts[i]
                assert (p.name,p.group,p.material)==(item['part'],item['group'],item['material']),(i,p.name)
            else:
                assert suffix=='Rear' and i==total+len(extra)
                extra.append(SimpleNamespace(name=item['part'],group=item['group'],material=item['material']))
            changed[i]=loaded[item['local']]
            visible[i]=item['volume']
    assert len(extra)==12
    return assets,changed,visible,extra


def cockpit_layers(folder,code,parts,assets,changed,visible):
    """Install tagged solids by index. Never stack a new solid on its stock."""
    import forebody_arch as head
    import forebody_hardware as feet
    import forebody_socket_fit as seat
    record={}
    processed=set()
    prefix=len(shared())
    for tag,author,options in [('Arc',head,head.ARC),('Mount',feet,feet.KIT),('Sockets',seat,seat.POCKET)]:
        note=folder/'Checks'/(code+'-'+tag+'.json')
        row=read(note)
        assert row['code']==code and row['method']==digest(Path(author.__file__))
        if tag!='Arc':
            libdir=Path(author.__file__).parent
            assert row['libs'] and all(Path(k).name==k and digest(libdir/k)==h
                                        for k,h in row['libs'].items())
        if tag=='Mount':
            assert len(row['items'])==7 and row['seat']['cover']>.10
            assert len(row['contact'])==12 and len(row['seat']['ends'])==2
        assert all(assets[k]==v for k,v in row['source'].items())
        path=folder/(code+'-'+tag+'.step')
        assert row['file']==path.name and row['sha256']==digest(path)
        if tag=='Sockets':
            assert row['maxIntersection']<=.001 and row['radialReliefMM']==.18
            interface=row['pairs']
        else:
            assert max(t['after'] for t in row['contact'])<=.001
            interface=len(row['contact'])
        tags={r['sg'] for r in row['items']}
        modules={k:v for k,v in options['modules'].items()if k in tags}
        assert set(modules)==tags
        bodies=read_changes(path,CARS[code],row['items'],study=options['study'],modules=modules)
        indices=[]
        for r in row['items']:
            i=r['id']
            assert r['replace'] and i not in processed and 0<=i<len(parts)
            assert r['local']==i-prefix
            p=parts[i]
            assert (p.name,p.group,p.material)==(r['part'],r['group'],r['material'])
            processed.add(i)
            if i in changed:indices.append(i)
            changed[i]=bodies[r['local']]
            visible[i]=r['volume']
        record[tag]=dict(parts=len(bodies),checked=interface,overrides=indices)
        assets[path.name]=row['sha256']
        assets['Checks/'+note.name]=digest(note)
    return record


def nose_layer(folder,code,parts,assets,changed,visible):
    """One measured shell per eligible car, absolute against the stock datum."""
    from forebody_caps import authors,source
    plans=read(Path(__file__).with_name('forebody_cap_profiles.json'))
    note=folder/'Checks'/(code+'-Cap.json')
    if code in ('SF-26','VCARB-03'):
        from forebody_intakes import signatures
        assert 'survey'in plans[code]
        writers=signatures()
    else:writers=authors()
    cap=read(note)
    assert cap['code']==code and cap['plan']==plans[code]
    assert cap['authors']==writers and cap['source']==source(folder,code)
    assert cap['checks']['travel']['poses']==25
    row=cap['step']
    item,=row['items']
    i=item['id']
    assert item['replace'] and item['local']==0 and item['sg']==0
    assert (parts[i].name,parts[i].group,parts[i].material)==(item['part'],item['group'],item['material'])
    assert item['part']=='Survival cell and nose'
    assert item['baseline']==plans[code]['parent'] and item['net']!=item['baseline']
    parent=code+'-Front.step'
    assert (i in changed)==(parent in cap['source'])
    if i in changed:
        before=read(folder/'Checks'/(code+'-Front.json'))['step']
        prev,=[t for t in before['items'] if t['id']==i]
        assert prev['net']==item['baseline'] and assets[parent]==before['sha256']
    path=folder/(code+'-Cap.step')
    assert row['file']==path.name and digest(path)==row['sha256']
    bodies=read_changes(path,CARS[code],row['items'],study='Front details',modules={0:FRONT[0]})
    changed[i]=bodies[0]
    visible[i]=item['volume']
    for k,h in cap['source'].items():
        assert k not in assets or assets[k]==h
        assets[k]=h
    assets[path.name]=row['sha256']
    assets['Checks/'+note.name]=digest(note)
    return dict(replaced=True,id=i,net=item['net'],parent=item['baseline'],
                poses=cap['checks']['travel']['poses'],sections=len(item['sections']))


def vane_layer(folder,code,parts,files,swaps,targets):
    if code!='RB22':return
    from forebody_wake_cut import data,GROUPS as rig
    record=data(folder)
    assert files['RB22.step']==record['source']
    layer=folder/record['file']
    seen=read_changes(layer,CARS[code],record['items'],**rig)
    assert len(seen)==18 and record['contacts']['maxOverlap']<.001
    for row in record['items']:
        i=row['id']
        assert row['replace'] and i not in swaps
        assert parts[i].name==row['part']and parts[i].group==row['group']==7
        assert parts[i].material==row['material']
        swaps[i]=seen[row['local']]
        targets[i]=row['volume']
    files[record['file']]=record['sha256']
    files['Checks/RB22-Wake.json']=digest(folder/'Checks/RB22-Wake.json')


def trim_layers(folder,code,parts,files,swaps,targets):
    """Seat the interior panels before adding the removable upper shroud.

    Respect negative local indices of the shared headrest liners. The
    McLaren upper skin is replaced, not displayed underneath its new lid.
    The tall Aston Martin shoulder has no additional outer shroud.
    """
    import forebody_inlay as trim
    import forebody_sill_fit as saddle
    from forebody_cheek import SHELL,NAME,ROWS
    result={}
    steps=[('Inlay',trim.CUTS)]
    if code in ROWS:steps.append(('Sill',saddle.TOOL))
    else:assert code=='AMR26'
    prefix=len(shared())
    for tag,options in steps:
        path=folder/(code+'-'+tag+'.step')
        note=folder/'Checks'/(path.stem+'.json')
        rec=read(note)
        assert rec['code']==code and rec['file']==path.name
        assert digest(path)==rec['sha256'] and all(files[k]==v for k,v in rec['source'].items())
        if tag=='Inlay':
            assert trim.signed(rec) and rec['source']==trim.sources(folder,code)
            assert len(rec['items'])==6 and rec['pairs']==24
            assert Counter(r['part']for r in rec['items'])=={k:2 for k in trim.NAMES}
        else:saddle.verify(rec,code,folder)
        assert sum(len(r['after'])for r in rec['items'])==rec['pairs']
        assert max(v for r in rec['items']for v in r['after'].values())==rec['maxIntersection']<=.001
        bodies=read_changes(path,CARS[code],rec['items'],**options)
        assert len(bodies)==len(rec['items'])
        overridden=[]
        for r in rec['items']:
            i=r['id']
            assert r['local']==i-prefix and i>=0
            if r['replace']:
                assert i in swaps and i not in overridden and (tag=='Inlay' or r['part']==SHELL)
                overridden.append(i)
            else:
                assert tag=='Sill'and i==len(parts)and i not in swaps
                parts.append(SimpleNamespace(name=NAME,group=6,material=11))
            p=parts[i]
            assert (p.name,p.group,p.material)==(r['part'],r['group'],r['material'])
            swaps[i]=bodies[r['local']]
            targets[i]=r['volume']
        files[path.name]=rec['sha256']
        files['Checks/'+note.name]=digest(note)
        result[tag]=dict(parts=len(bodies),checked=rec['pairs'],overrides=overridden)
    return result


def pylons(folder,parts,files,swaps,targets,nose):
    """Replace the five SF-26 parts. The machined tip uses the exact
    earlier nose STEP, including the pre-existing upper cockpit seats."""
    import forebody_stays_fit as sf
    note=folder/'Checks'/'SF-26-Pylons.json'
    rec=read(note)
    sf.verify(folder,rec)
    assert all(files[name]==h for name,h in rec['source'].items())
    path=folder/rec['file']
    stock=read_changes(path,CARS[sf.NAME],rec['items'],**sf.KIT)
    assert len(stock)==5
    for item in rec['items']:
        i=item['id']
        assert (i in swaps)==(i==683)
        if i==683:assert item['baseline']==nose['net']
        else:assert sf.fingerprint(parts[i].data[0])==item['baseline']
        p=parts[i]
        assert (p.name,p.group,p.material)==(item['part'],item['group'],item['material'])
        swaps[i]=stock[item['local']]
        targets[i]=item['volume']
    files[path.name]=rec['sha256']
    files['Checks/'+note.name]=digest(note)
    return dict(parts=len(stock),overrides=[683],aperture=rec['designMM'],
                poses=rec['validation']['travel']['poses'],edgeMAE=rec['photo']['after']['mae'])


def cowl_layer(root,code,parts,files,swaps,targets):
    from forebody_cowl_fit import verify,TOOL,NAME
    note=root/'Checks'/(code+'-Cowl.json')
    record=read(note)
    verify(record,code,root)
    assert all(files[key]==v for key,v in record['source'].items())
    path=root/record['file']
    faces=read_changes(path,CARS[code],record['items'],**TOOL)
    for r in record['items']:
        i=r['id']
        assert i==len(parts)and i not in swaps and r['part']==NAME
        assert r['local']==i-len(shared())
        parts.append(SimpleNamespace(name=NAME,group=6,material=11))
        swaps[i]=faces[r['local']]
        targets[i]=r['volume']
    files[path.name]=record['sha256']
    files['Checks/'+note.name]=digest(note)
    if code=='VF-26' and ((root/'VF-26-Apron.step').exists() or (root/'Checks/VF-26-Apron.json').exists()):
        from forebody_vf_fit import verify as validate_apron, TOOL as APRON
        note=root/'Checks'/(code+'-Apron.json')
        panel=read(note)
        validate_apron(panel,root)
        assert all(files[k]==v for k,v in panel['source'].items())
        path=root/panel['file']
        faces=read_changes(path,CARS[code],panel['items'],**APRON)
        for r,old in zip(panel['items'],record['items'],strict=True):
            i=r['id']
            assert i==old['id'] and i in swaps and r['net']!=old['net']
            swaps[i]=faces[r['local']]
            targets[i]=r['volume']
        files[path.name]=panel['sha256']
        files['Checks/'+note.name]=digest(note)
    # The original fit remains in the assembly history. Report its
    # replacement separately so the before/after gaps remain comparable.
    return dict(parts=2,pairs=record['pairs'],sightMM=min(q['sightMM']for q in record['items']),
                bodyMM=[r['spacingMM']['0']for r in record['items']])


def brow_layer(folder,code,parts,files,swaps,targets):
    from forebody_brow_fit import verify,TOOL
    note=folder/'Checks'/(code+'-Brow.json')
    record=read(note)
    verify(record,code,folder)
    assert all(files[k]==v for k,v in record['source'].items())
    path=folder/record['file']
    batch=read_changes(path,CARS[code],record['items'],**TOOL)
    for row in record['items']:
        i=row['id']
        assert i in swaps and i in targets and parts[i].name==row['part']
        assert abs(targets[i]/row['stock']-1.)<.00001
        swaps[i]=batch[row['local']]
        targets[i]=row['volume']
    files[path.name]=record['sha256']
    files['Checks/'+note.name]=digest(note)
    return dict(replaced=[r['id']for r in record['items']],contacts=len(record['contact']),
                fairingMM3=record['items'][1]['volume'],columnMM3=record['items'][0]['volume'])


def under_layer(root,code,parts,files,swaps,targets):
    from forebody_under_fit import CASE,NAME,verify
    note=root/'Checks'/(code+'-Under.json')
    record=read(note)
    verify(record,code,root)
    assert all(files[k]==h for k,h in record['sources'].items())
    step=root/record['file']
    fitted=read_changes(step,CARS[code],record['items'],**CASE)
    item,=record['items']
    i=item['id']
    assert i==len(parts) and i not in swaps and item['local']==i-len(shared())
    parts.append(SimpleNamespace(name=NAME,group=6,material=0))
    swaps[i]=fitted[item['local']]
    targets[i]=item['volume']
    files[step.name]=record['sha256']
    files['Checks/'+note.name]=digest(note)
    return dict(id=i,seatMM=record['seat'],volumeMM3=item['volume'])


def fairing_layer(root,code,parts,files,swaps,targets):
    """Replace the former hood in place, retaining the post, rail and housing."""
    from forebody_fairing_fit import LIP,TOOL,verify
    note=root/'Checks'/(code+'-Fairing.json')
    record=read(note)
    verify(record,code,root)
    assert all(files[k]==h for k,h in record['sources'].items())
    item,=record['items']
    step=root/record['file']
    i=item['id']
    assert i in swaps and i in targets and i-len(shared())==item['local']
    assert parts[i].name==LIP and parts[i].group==6 and parts[i].material==item['material']
    original,=[r for r in read(root/'Checks'/(code+'-Brow.json'))['items']if r['id']==i]
    assert targets[i]==original['volume'] and original['net']==item['parent']
    batch=read_changes(step,CARS[code],record['items'],**TOOL)
    assert set(batch)=={item['local']}
    swaps[i]=batch[item['local']]
    targets[i]=item['volume']
    files[step.name]=record['sha256']
    files['Checks/'+note.name]=digest(note)
    return dict(id=i,priorMM3=original['volume'],volumeMM3=item['volume'],
                centreDegrees=record['profile']['centreDegrees'])


def mesh_screen(root,parts,files,swaps,targets):
    from forebody_screen_fit import CODE,KIT,NAME,verify
    note=root/'Checks/R26-Screen.json'
    screen=read(note)
    verify(screen,root)
    assert all(files[k]==h for k,h in screen['source'].items())
    path=root/screen['file']
    fitted=read_changes(path,CARS[CODE],screen['items'],**KIT)
    for item in screen['items']:
        i=item['id']
        assert i not in swaps and item['local']==i-len(shared())
        if item['replace']:
            assert parts[i].name==NAME
        else:
            assert i==len(parts)
            parts.append(SimpleNamespace(name=NAME,group=0,material=6))
        swaps[i]=fitted[item['local']]
        targets[i]=item['volume']
    files[path.name]=screen['sha256']
    files['Checks/'+note.name]=digest(note)
    return dict(parts=5,replaced=4,centresMM=[r['centreMM']for r in screen['items']],
                evidence=screen['evidence'])


def wall_layer(folder,code,parts,files,swaps,targets,nose):
    from forebody_wall_fit import validated
    from forebody_front_package import fingerprint
    row=validated(folder,code)
    proof=folder/'Checks'/(code+'-Wall.json')
    deck=row['step']
    batch=deck['items']
    source=folder/deck['file']
    prior={}
    if (folder/(code+'-Front.step')).is_file():
        initial=read(folder/'Checks'/(code+'-Front.json'))
        prior={e['id']:e['net']for e in initial['step']['items']}
    fresh=read_changes(source,CARS[code],batch,study='Front details',
                       modules={e['sg']:FRONT[e['sg']] for e in batch})
    for part in batch:
        i=part['id']
        p=parts[i]
        assert part['replace'] and (p.name,p.group,p.material)==(part['part'],part['group'],part['material'])
        if part['sg']==0:
            assert code=='A526' and i==nose['id'] and nose['net']==part['baseline']
            nose.update(capNet=nose['net'],net=part['net'],sections=len(part['sections']))
        else:
            assert part['sg']==1 and p.name=='Front endplate'
            assert (i in swaps)==(i in prior)
            assert part['baseline']==prior.get(i,fingerprint(p.data[0]))
        swaps[i]=fresh[part['local']]
        targets[i]=part['volume']
    assert [e['part'] for e in batch].count('Front endplate')==2
    files[source.name]=deck['sha256']
    files['Checks/'+proof.name]=digest(proof)
    return dict(parts=len(batch),ids=[e['id'] for e in batch],poses=row['travel']['poses'])


def flick_layer(folder,code,parts,files,swaps,targets):
    from forebody_flick_fit import verify,CASE
    from forebody_flick import SHOE,VANE
    from forebody_front_package import fingerprint
    row=verify(folder,code)
    assert all(files.get(k)==h for k,h in row['sources'].items())
    proof=folder/'Checks'/(code+'-Flick.json')
    batch=row['items']
    prior={}
    if (folder/(code+'-Front.step')).is_file():
        guide=read(folder/'Checks'/(code+'-Front.json'))
        prior={r['id']:r['net']for r in guide['step']['items']}
    shapes=read_changes(folder/row['file'],CARS[code],batch,**CASE)
    for e in batch:
        i=e['id']
        if e['replace']:
            p=parts[i]
            assert (p.name,p.group,p.material)==(e['part'],e['group'],e['material'])
            assert (i in swaps)==(i in prior)
            assert prior.get(i,fingerprint(p.data[0]))==e['baseline'],(code,i)
        else:
            assert code=='VF-26' and i==len(parts) and e['part']==SHOE
            assert parts[e['seat']+len(shared())].name==VANE
            parts.append(SimpleNamespace(name=SHOE,group=1,material=0))
        swaps[i]=shapes[e['local']]
        targets[i]=e['volume']
    assert sum(e['part']==VANE for e in batch)==2
    files[row['file']]=row['sha256']
    files['Checks/'+proof.name]=digest(proof)
    return dict(ids=[e['id']for e in batch],poses=row['travel']['poses'],
                roots=len(row['witness']['mesh']['roots']))


def front_bridge(folder,parts,files,swaps,targets):
    """Retain the installed shell, both shoulders and all actuator pivots."""
    import forebody_bridge_fit as fit
    from forebody_front_package import fingerprint
    note=folder/'Checks'/'MCL40-Bridge.json'
    row=read(note)
    fit.verify(folder,row)
    assert all(files[k]==v for k,v in row['source'].items())
    source=folder/row['file']
    solids=read_changes(source,CARS[fit.CODE],row['items'],**fit.KIT)
    assert len(solids)==5
    for item in row['items']:
        i=item['id']
        assert i not in swaps and item['replace']
        part=parts[i]
        assert (part.name,part.group,part.material)==(item['part'],item['group'],item['material'])
        assert fingerprint(part.data[0])==item['baseline']
        swaps[i]=solids[item['local']]
        targets[i]=item['volume']
    files[source.name]=row['sha256']
    files['Checks/'+note.name]=digest(note)
    return dict(parts=len(solids),ids=[t['id'] for t in row['items']],
                poses=row['validation']['travel']['poses'],
                clearance=row['validation']['flap']['minimumMM'])


def board_layer(folder,code,parts,files,swaps,targets):
    from forebody_board_fit import verify,options
    from forebody_front_package import fingerprint
    from forebody_wake import revised
    note=folder/'Checks'/(code+'-Board.json')
    record=read(note)
    verify(folder,record)
    assert all(files[k]==v for k,v in record['origin'].items())
    files['Checks/'+note.name]=digest(note)
    minimum=min(min(row['lowerBounds']) for row in record['controls'].values())
    if code=='W17':
        assert not record['items']
        return dict(ids=[],margin=minimum)
    solids=read_changes(folder/record['file'],CARS[code],record['items'],**options(code))
    start=len(shared())
    base=revised(CARS[code],parts[start:])
    prior={556,561,567,572} if code=='RB22' else set()
    for row in record['items']:
        i,j=row['id'],row['local']
        assert i==j+start and row['replace']
        assert (i in swaps)==(j in prior)
        assert parts[i].name==row['part'] and parts[i].group==row['group']==7
        assert parts[i].material==row['material']
        assert fingerprint(base[j].data[0])==row['baseline']
        swaps[i]=solids[j]
        targets[i]=row['volume']
    files[record['file']]=record['sha256']
    return dict(ids=[r['id']for r in record['items']],margin=minimum)


def engine_cover(root, code, parts, assets, fitted, targets):
    """Install three re-machined skins, each in place of its prior socket."""
    from forebody_mantle_fit import CODE, KIT, verify
    from forebody_front_package import fingerprint
    assert code == CODE
    key = 'Checks/W17-Mantle.json'
    report = read(root/key)
    verify(root, report)
    for name, sha in report['origin'].items():
        assert assets.setdefault(name, sha)==sha
    solids = read_changes(root/report['file'], CARS[code], report['items'], **KIT)
    for row in report['items']:
        i, j = row['id'], row['local']
        assert i == len(shared())+j and row['replace'] and i in fitted
        assert parts[i].name == row['part'] and parts[i].group == row['group']
        assert fingerprint(parts[i].data[0]) == row['baseline']
        assert abs(targets[i]-row['predecessor']) < .00001
        targets[i] = row['volume']
        fitted[i] = solids[j]
    assets[report['file']] = report['sha256']
    assets[key] = digest(root/key)
    return dict(ids=[r['id'] for r in report['items']], shaftChecks=len(report['shafts']),
                seatChecks=sum(len(r['after']) for r in report['items']))


def shoulder_returns(root,code,parts,files,swaps,targets):
    from forebody_rb_fit import CODE, KIT, verify
    from forebody_rb_flank import PANELS, stamp
    assert code==CODE
    ledger='Checks/RB22-Inlet.json'
    report=read(root/ledger)
    verify(root,report)
    for name,sha in report['origin'].items():
        assert files.setdefault(name,sha)==sha
    fitted=read_changes(root/report['file'],CARS[code],report['items'],**KIT)
    for row in report['items']:
        i,j=row['id'],row['local']
        assert i==len(shared())+j and row['replace']
        assert parts[i].name==row['part'] and parts[i].group==row['group']
        assert stamp(parts[i])==row['parent']
        if j in PANELS:
            assert i in swaps and abs(targets[i]-row['predecessor'])<.00001
        else:
            assert i not in swaps
        swaps[i]=fitted[j]
        targets[i]=row['volume']
    files[report['file']]=report['sha256']
    files[ledger]=digest(root/ledger)
    return dict(ids=[r['id'] for r in report['items']],contacts=len(report['contacts']),
                wallProbes=sum(r['passage']['wallProbes'] for r in report['items'] if r['local'] in PANELS))


def inlet_returns(root,code,parts,files,swaps,targets):
    from forebody_inlet_fit import CODE, TOOL, verify
    from forebody_front_package import fingerprint
    assert code==CODE
    name='Checks/'+code+'-Inlet.json'
    report=read(root/name)
    verify(report,root)
    assert report['source']==files[code+'.step']
    fitted=read_changes(root/report['file'],CARS[code],report['items'],**TOOL)
    for row in report['items']:
        i,j=row['id'],row['local']
        assert i==len(shared())+j and row['replace'] and i not in swaps
        assert parts[i].name==row['part'] and parts[i].group==row['group']
        assert fingerprint(parts[i].data[0])==row['parent']
        swaps[i]=fitted[j]
        targets[i]=row['volume']
    files[report['file']]=report['sha256']
    files[name]=digest(root/name)
    return dict(ids=[r['id'] for r in report['items']],contacts=len(report['contacts']),
                wallProbes=sum(r['after']['wallProbes'] for r in report['items']))


def aerials(root,code,parts,files,swaps,targets):
    from forebody_w17_aerial import LABEL,FIRST,OLD
    from forebody_w17_fit import verify,KIT,stamp
    assert code=='W17' and len(parts)==len(shared())+FIRST
    ledger='Checks/'+LABEL+'.json'
    report=read(root/ledger)
    verify(root,report)
    assert all(files[k]==v for k,v in report['origin'].items())
    fitted=read_changes(root/report['file'],CARS[code],report['items'],**KIT)
    for row in report['items']:
        i,j=row['id'],row['local']
        assert i==len(shared())+j and i not in swaps
        if j in OLD:
            assert stamp(parts[i])==row['parent'] and parts[i].name==row['part']
            assert parts[i].group==5 and parts[i].material==6
        else:
            assert not row['replace'] and i==len(parts)
            parts.append(SimpleNamespace(name=row['part'],group=5,material=6))
        swaps[i]=fitted[j]
        targets[i]=row['volume']
    files[report['file']]=report['sha256']
    files[ledger]=digest(root/ledger)
    return dict(ids=[r['id'] for r in report['items']],interfaces=len(report['contacts']),
                seated=sum(p['intersectionMM3']>0 for p in report['contacts']))


def telemetry(root,code,parts,files,swaps,targets,*,side_arm=False):
    if side_arm:
        from forebody_pickup_fit import CODE, KIT, verify
        ledger='Checks/R26-Pickup.json'
    elif code=='R26':
        from forebody_radio_fit import CODE, KIT, verify
        ledger='Checks/R26-Radio.json'
    else:
        from forebody_tcam_fit import CODE, KIT, verify
        ledger='Checks/A526-Tower.json'
    from forebody_tcam import stamp
    assert code==CODE
    report=read(root/ledger)
    verify(root,report)
    assert report['origin'][code+'.step']==files[code+'.step']
    fitted=read_changes(root/report['file'],CARS[code],report['items'],**KIT)
    for row in report['items']:
        i,j=row['id'],row['local']
        assert i==len(shared())+j and row['replace'] and i not in swaps
        assert parts[i].name==row['part'] and parts[i].group==row['group']
        assert stamp(parts[i])==row['parent']
        swaps[i]=fitted[j]
        targets[i]=row['volume']
    files[report['file']]=report['sha256']
    files[ledger]=digest(root/ledger)
    group=dict(ids=[r['id'] for r in report['items']],contacts=len(report['contacts']))
    if side_arm:
        group['machining']=report['countersinks']
    else:
        group['heightsMM']=report['heightsMM']
    return group


def struts(root,code,parts,files,swaps,targets):
    from forebody_vcarb_fit import CODE, KIT, verify
    from forebody_vcarb_arch import identity as stamp
    assert code==CODE
    ledger='Checks/VCARB-03-Struts.json'
    report=read(root/ledger)
    verify(root,report)
    for n,h in report['origin'].items():
        assert files.setdefault(n,h)==h
    fitted=read_changes(root/report['file'],CARS[code],report['items'],**KIT)
    for row in report['items']:
        i,j=row['id'],row['local']
        assert i==len(shared())+j and row['replace'] and i not in swaps
        assert parts[i].name==row['part'] and parts[i].group==row['group']
        assert stamp(parts[i])==row['parent']
        swaps[i]=fitted[j]
        targets[i]=row['volume']
    files[report['file']]=report['sha256']
    files[ledger]=digest(root/ledger)
    return dict(ids=[r['id'] for r in report['items']],contacts=len(report['contacts']),
                clearance=report['flap']['minimumMM'])


def service(root,code,parts,files,swaps,targets):
    """Change only the already socketed rails. Add the two service kits last."""
    from forebody_vcarb_panel import RAILS,FIRST
    from forebody_vcarb_panel_fit import KIT,LABEL,verify
    from forebody_rear_package import volume
    assert code=='VCARB-03' and len(parts)==len(shared())+FIRST
    ledger='Checks/'+LABEL+'.json'
    row=read(root/ledger)
    verify(root,row)
    assert all(files[k]==h for k,h in row['origin'].items())
    cases=read_changes(root/row['file'],CARS[code],row['items'],**KIT)
    for rec in row['items']:
        local,i=rec['local'],rec['id']
        if rec['replace']:
            assert local in RAILS and i in swaps and parts[i].name==rec['part']
            assert parts[i].group==rec['group'] and parts[i].material==rec['material']
            first=FIRST+RAILS.index(local)*4
            seats=sum(q['removed']for q in row['seats']if first<=q['local']<first+2)
            assert abs(volume(swaps[i])-volume(cases[local])-seats)<.05
        else:
            assert i==len(parts) and i not in swaps
            parts.append(SimpleNamespace(name=rec['part'],group=rec['group'],material=rec['material']))
        swaps[i]=cases[local]
        targets[i]=rec['volume']
    files[row['file']]=row['sha256']
    files[ledger]=digest(root/ledger)
    return dict(ids=[r['id']for r in row['items']],pairs=len(row['pairs']),
                seated=sum(t['seat']for t in row['pairs']),maximum=row['trace']['maxPX'])


def duct(root,parts,files,swaps,targets):
    from forebody_vf_throat import FIRST,LIP,CODE
    from forebody_throat_fit import KIT,verify
    from forebody_tcam import stamp
    assert len(parts)==len(shared())+FIRST
    name='Checks/VF-26-Duct.json'
    doc=read(root/name)
    verify(root,doc)
    assert not doc['tabs'] and doc['origin']==files[CODE+'.step']
    fitted=read_changes(root/doc['file'],CARS[CODE],doc['items'],**KIT)
    for row in doc['items']:
        i,j=row['id'],row['local']
        assert i==len(shared())+j and i not in swaps
        if row['replace']:
            assert j==LIP and row['parent']==stamp(parts[i])
            assert row['part']==parts[i].name and parts[i].group==5
        else:
            assert i==len(parts) and row['material']==0
            parts.append(SimpleNamespace(name=row['part'],group=5,material=0))
        swaps[i]=fitted[j]
        targets[i]=row['volume']
    files[doc['file']]=doc['sha256']
    files[name]=digest(root/name)
    return dict(ids=[r['id']for r in doc['items']],tabs=False,clearance=doc['clearance'],
                screws=doc['cameraScrews'],widthMAE=doc['session']['after']['widthMAE'])


def assemble(root,code,out):
    car=CARS[code]
    parts=shared()+specific(car)
    src=labels(root/(code+'.step'),car)
    assert set(src)==set(identity(parts)) and len(src)==len(parts)
    files,swaps,targets,extra=changes(root,code,parts)
    cockpit=cockpit_layers(root,code,parts,files,swaps,targets)
    nose=nose_layer(root,code,parts,files,swaps,targets)
    vane_layer(root,code,parts,files,swaps,targets)
    nose['board']=board_layer(root,code,parts,files,swaps,targets)
    if code=='VF-26' and ((root/'VF-26-Inlet.step').exists() or (root/'Checks/VF-26-Inlet.json').exists()):
        cockpit['Inlet']=inlet_returns(root,code,parts,files,swaps,targets)
    parts+=extra
    cockpit.update(trim_layers(root,code,parts,files,swaps,targets))
    if code=='SF-26':nose['bridge']=pylons(root,parts,files,swaps,targets,nose)
    cockpit['Cowl']=cowl_layer(root,code,parts,files,swaps,targets)
    if code+'-Apron.step' in files:
        revised=read(root/'Checks'/(code+'-Apron.json'))
        cockpit['Apron']=dict(ids=[r['id'] for r in revised['items']], pairs=revised['pairs'],
                             sightMM=min(r['sightMM']for r in revised['items']),
                             bodyMM=[r['spacingMM']['0']for r in revised['items']])
    cockpit['Brow']=brow_layer(root,code,parts,files,swaps,targets)
    if code=='R26':nose['screen']=mesh_screen(root,parts,files,swaps,targets)
    cockpit['Under']=under_layer(root,code,parts,files,swaps,targets)
    cockpit['Fairing']=fairing_layer(root,code,parts,files,swaps,targets)
    if code=='RB22' and ((root/'RB22-Inlet.step').exists() or (root/'Checks/RB22-Inlet.json').exists()):
        cockpit['Inlet']=shoulder_returns(root,code,parts,files,swaps,targets)
    if code=='W17' and ((root/'W17-Mantle.step').exists() or (root/'Checks/W17-Mantle.json').exists()):
        cockpit['Mantle']=engine_cover(root,code,parts,files,swaps,targets)
    nose['wall']=wall_layer(root,code,parts,files,swaps,targets,nose)
    if code=='MCL40' and ((root/'MCL40-Bridge.step').exists() or
                          (root/'Checks'/'MCL40-Bridge.json').exists()):
        nose['bridge']=front_bridge(root,parts,files,swaps,targets)
    from forebody_flick import STATIONS
    if code in STATIONS:
        nose['winglets']=flick_layer(root,code,parts,files,swaps,targets)
    if code=='A526' and ((root/'A526-Datum.step').exists() or
                         (root/'Checks'/'A526-Datum.json').exists()):
        from forebody_photograph import setup
        setup(root)
        from forebody_datum_fit import install
        cockpit['Datum']=install(root,parts,files,swaps,targets,nose)
    if code=='A526' and ((root/'A526-Tower.step').exists() or (root/'Checks/A526-Tower.json').exists()):
        assert 'Datum' in cockpit
        cockpit['Tower']=telemetry(root,code,parts,files,swaps,targets)
    if code=='A526' and ((root/'A526-Chin.step').exists() or (root/'Checks/A526-Chin.json').exists()):
        assert 'Datum' in cockpit
        from forebody_chin_fit import install as seat_terminal
        nose['chinFit']=seat_terminal(root,parts,files,swaps,targets,nose)
    if code=='A526' and ((root/'A526-Web.step').exists() or (root/'Checks/A526-Web.json').exists()):
        assert 'chinFit' in nose
        from forebody_web_fit import install as mount_webs
        nose['web']=mount_webs(root,parts,files,swaps,targets,nose)
        if (root/'A526-Spoon.step').exists() or (root/'Checks/A526-Spoon.json').exists():
            from forebody_spoon_fit import install as leading
            nose['spoon']=leading(root,parts,files,swaps,targets,nose)
        if (root/'A526-Studs.step').exists() or (root/'Checks/A526-Studs.json').exists():
            from forebody_stud_fit import install as relief
            nose['studs']=relief(root,parts,files,swaps,targets,nose)
    if code=='R26' and ((root/'R26-Radio.step').exists() or (root/'Checks/R26-Radio.json').exists()):
        cockpit['Radio']=telemetry(root,code,parts,files,swaps,targets)
    if code=='R26' and ((root/'R26-Pickup.step').exists() or (root/'Checks/R26-Pickup.json').exists()):
        assert 'Radio' in cockpit
        cockpit['Pickup']=telemetry(root,code,parts,files,swaps,targets,side_arm=True)
    if code=='VCARB-03' and ((root/'VCARB-03-Struts.step').exists() or
                             (root/'Checks/VCARB-03-Struts.json').exists()):
        cockpit['Struts']=struts(root,code,parts,files,swaps,targets)
    if code=='VCARB-03' and ((root/'VCARB-03-Service.step').exists() or
                             (root/'Checks/VCARB-03-Service.json').exists()):
        assert 'Struts' in cockpit
        cockpit['Service']=service(root,code,parts,files,swaps,targets)
    if code=='W17' and ((root/'W17-Aerials.step').exists() or
                         (root/'Checks/W17-Aerials.json').exists()):
        cockpit['Aerials']=aerials(root,code,parts,files,swaps,targets)
    if code=='VF-26' and ((root/'VF-26-Duct.step').exists() or
                           (root/'Checks/VF-26-Duct.json').exists()):
        cockpit['Duct']=duct(root,parts,files,swaps,targets)
    if code in ('SF-26','MAC-26','VCARB-03','FW48','MCL40') and ((root/(code+'-Induction.step')).exists() or
            (root/'Checks'/(code+'-Induction.json')).exists()):
        if code=='SF-26':
            from forebody_sf_fit import install as fit_arch
            # The lower cowling has a rear rocker pocket. The top seat was
            # cut against the unpocketed shell. Check that interface on the
            # actual pocketed part in the reopened assembly below.
            from forebody_sf_arch import LIP,SEATS
            assert set(swaps).intersection(i+683 for i in (*SEATS,LIP))=={193+683}
            update={}
            cockpit['Induction']=fit_arch(root,parts,files,update,targets)
            assert set(update)=={LIP+683} and set(update).isdisjoint(swaps)
            swaps.update(update)
            if (root/'SF-26-Vanes.step').exists() or (root/'Checks/SF-26-Vanes.json').exists():
                from forebody_sf_vane_fit import install as fit_vanes
                cockpit['Vanes']=fit_vanes(root,parts,files,swaps,targets)
                assert cockpit['Vanes']['net']==cockpit['Induction']['net']
        else:
            from forebody_opening_fit import install as fit_opening
            cockpit['Induction']=fit_opening(root,code,parts,files,swaps,targets)
            if code=='FW48' and ((root/'FW48-Vanes.step').exists() or
                                 (root/'Checks/FW48-Vanes.json').exists()):
                from forebody_fw_vane_fit import install as fit_vanes
                cockpit['Vanes']=fit_vanes(root,parts,files,swaps,targets)
                assert set(cockpit['Vanes']['ids']).intersection(cockpit['Induction']['ids'])=={865}
    if code in ('SF-26','VCARB-03'):
        from forebody_variant_fit import TAGS,install as fit_roll
        key=TAGS[code]
        mark=code+'-'+key
        if (root/(mark+'.step')).exists() or (root/'Checks'/(mark+'.json')).exists():
            assert 'Induction' in cockpit and (code!='SF-26' or 'Vanes' in cockpit)
            cockpit[key]=fit_roll(root,code,parts,files,swaps,targets)
            if key=='Span':
                assert cockpit[key]['net']==cockpit['Vanes']['net']
                assert set(cockpit[key]['ids']).intersection(cockpit['Vanes']['ids'])=={877}
            else:
                assert cockpit[key]['ids']==cockpit['Induction']['ids']
    if code=='AMR26' and ((root/'AMR26-Flags.step').exists() or
                          (root/'Checks/AMR26-Flags.json').exists()):
        from forebody_amr_flag_fit import install as fit_flags
        cockpit['Flags']=fit_flags(root,parts,files,swaps,targets)
        assert cockpit['Flags']['ids']==[947,948,949,950]
    doc=TDocStd_Document(TCollection_ExtendedString('XmlXCAF'))
    tree=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    coats=XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    main=name(tree.NewShape(),f'Paddock - {car.team} {car.code} - exterior study')
    origin=TopLoc_Location()
    groups={}
    for title in GROUPS:
        groups[title]=name(tree.NewShape(),title)
        name(tree.AddComponent(main,groups[title],origin),title)
    for i,(p,key) in enumerate(zip(parts,identity(parts),strict=True)):
        group,title=key
        solid=swaps[i] if i in swaps else src[key]
        obj=name(tree.AddShape(solid,False),title)
        coats.SetColor(obj,colour(car,p.material,p),XCAFDoc_ColorGen)
        name(tree.AddComponent(groups[group],obj,origin),title)
    tree.UpdateAssemblies()
    writer=STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    if not writer.Transfer(doc) or writer.Write(str(out))!=IFSelect_RetDone:
        raise RuntimeError('Could not write '+str(out))
    return files,parts,targets,cockpit,nose


def check_crown(pieces):
    """Measure each interface on pristine reopened faces, in both orders.

    A regular OCC common can increase the input edge tolerances. Fitting
    the post to the shell used to change a later camera check on the R26.
    No shape or tolerance from one operation may feed the next pair.
    """
    from forebody_arch import RAIL,LEG,HOOD,SHELL,BODY,mass,shapes
    from OCP.BRep import BRep_Tool
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.collections import List_TopoDS_Shape
    from OCP.TopoDS import TopoDS
    from OCP.TopAbs import TopAbs_EDGE

    def tolerances():
        return {k:tuple(BRep_Tool.Tolerance_s(TopoDS.Edge(e))for e in shapes(q,TopAbs_EDGE))
                for k,q in pieces.items()}

    def argument(solid):
        group=List_TopoDS_Shape()
        group.Append(BRepBuilderAPI_Copy(solid).Shape())
        return group

    def common(first,second):
        tool=BRepAlgoAPI_Common()
        tool.SetNonDestructive(True)
        tool.SetArguments(argument(first))
        tool.SetTools(argument(second))
        tool.Build()
        if not tool.IsDone():raise ValueError('Crown common failed')
        return sum(mass(s)for s in shapes(tool.Shape(),TopAbs_SOLID))

    before=tolerances()
    report=[]
    for a,b in ((HOOD,LEG),(HOOD,RAIL),(LEG,RAIL),(LEG,SHELL),(LEG,BODY)):
        left,right=pieces[a],pieces[b]
        d=BRepExtrema_DistShapeShape(left,right)
        assert d.IsDone()
        forward=common(left,right)
        reverse=common(right,left)
        assert max(forward,reverse)<.001,(a,b,forward,reverse)
        if b!=BODY:assert d.Value()<.005,(a,b,d.Value())
        report.append(dict(pair=[a,b],forward=forward,reverse=reverse,gap=d.Value()))
    assert before==tolerances()
    return report


def validate(code,out,files,parts,targets):
    car=CARS[code]
    records,bounds=reimport(out,car,parts)
    # Re-read the written file and check changed items by numeric ID, not
    # just by the number of solids. AP214 identifiers are reallocated.
    final=labels(out,car)
    index=list(identity(parts))
    assert set(final)==set(index)
    error=0.
    ids={}
    for i,expected in targets.items():
        measure=GProp_GProps()
        BRepGProp.VolumeProperties_s(final[index[i]],measure,1.e-8,True,False)
        diff=abs(measure.Mass()-expected)
        assert diff<max(.002,.000002*expected),(code,i,diff)
        ids[i]=index[i]
        error=max(error,diff)
    contacts=[float(q[6])for q in records if q[2].startswith('Slick ')]
    assert len(contacts)==4 and max(map(abs,contacts))<=.001,contacts
    assert bounds[4]<=1900. and bounds[6]<=3400.
    added=len(parts)-len(shared())-len(specific(car))
    service_count=8 if code=='VCARB-03' and 'VCARB-03-Service.step' in files else 0
    if code=='W17' and 'W17-Aerials.step' in files:service_count=2
    if code=='A526' and 'A526-Studs.step' in files:service_count=6
    if code=='VF-26' and 'VF-26-Duct.step' in files:
        service_count=2
        from forebody_throat_fit import seating
        first=len(parts)-2
        witnesses,span=seating([final[index[j]]for j in (first,first+1)],final[index[893]])
        assert span>6. and all(w['overlap']<.0001 for w in witnesses)
    assert added=={'AMR26':15,'R26':18,'VF-26':19}.get(code,17)+service_count
    # Check the actual reopened assembly as well as the isolated stock.
    # This includes the original, unreplaced optical window.
    from forebody_cowl_fit import NAME,PROTECT,spacing
    seals=[j for j,p in enumerate(parts)if p.name==NAME]
    keep=[j for j,p in enumerate(parts)if p.name in PROTECT]
    assert len(seals)==2 and len(keep)==6
    clear=[spacing(final[index[i]],final[index[j]])for i in seals for j in keep]
    assert min(clear)>.04 and max(clear)<600.
    from forebody_arch import RAIL,LEG,HOOD,SHELL,BODY
    pieces={p.name:final[index[j]]for j,p in enumerate(parts)if p.name in (RAIL,LEG,HOOD,SHELL,BODY)}
    from forebody_under import NAME as UNDERSIDE
    base,=(i for i,p in enumerate(parts)if p.name==UNDERSIDE)
    assert base==len(parts)-service_count-(3 if code=='VF-26' else 1)
    caps=[]
    if code=='VF-26':
        from forebody_flick import SHOE,VANE
        for j in (base+1,base+2):
            assert parts[j].name==SHOE
            gap=min(spacing(final[index[j]],final[index[k]])for k,p in enumerate(parts)if p.name==VANE)
            assert .12<gap<.39
            caps.append(gap)
    under={k:spacing(final[index[base]],pieces[k])for k in (LEG,RAIL,HOOD)}
    assert .35<under[LEG]<.8 and min(under[RAIL],under[HOOD])>.4
    inspection=check_crown(pieces)
    seams=[(max(row['forward'],row['reverse']),row['gap'])for row in inspection[:-1]]
    assert len(seams)==4 and max(t[1]for t in seams)<.005
    if code=='R26':
        from forebody_screen import NAME as VANE
        blades=[final[index[i]]for i,p in enumerate(parts)if p.name==VANE]
        assert len(blades)==5
        assert all(.14<spacing(p,final[index[683]])<.31 for p in blades)
        assert min(spacing(p,q)for j,p in enumerate(blades)for q in blades[j+1:])>4.
    supplemental={}
    if code+'-Induction.step' in files:
        if code=='SF-26':
            from forebody_sf_fit import interfaces
            from forebody_sf_arch import LIP,SEATS
            joins=interfaces(final[index[LIP+683]],{j:final[index[j+683]] for j in SEATS})
            supplemental['inductionSeats']=joins
        else:
            from forebody_opening_fit import ids as opening_ids,outside,interfaces
            witness=opening_ids(code)+outside(code)
            report=interfaces(code,{j:final[index[j+683]] for j in witness})
            supplemental['inductionSeats']=report['seats']
            supplemental['inductionClearance']=report['clearance']
    if code=='AMR26' and 'AMR26-Flags.step' in files:
        from forebody_amr_flag_fit import interfaces as flag_seats,LIP as FLAG_SEAT,IDS as FLAGS
        supplemental['flagSeats']=flag_seats({i:final[index[683+i]]for i in (FLAG_SEAT,*FLAGS)})
    if code=='A526' and 'A526-Chin.step' in files:
        from forebody_chin_fit import check_seats
        from forebody_chin import CUTS
        witnesses=set(CUTS).union(*(set(r) for r in CUTS.values()))
        supplemental['chinSeats']=check_seats({i:final[index[i+683]] for i in witnesses})
    if code=='A526' and 'A526-Studs.step' in files:
        from forebody_stud_fit import seats as button_seats
        from forebody_stud import LOCAL as HEADS
        supplemental['studSeats']=button_seats({j:final[index[j+683]]for j in (0,*HEADS)})
    if code=='A526' and 'A526-Web.step' in files:
        from forebody_web_fit import interfaces as mount_pairs
        from forebody_web import IDS as MOUNTS
        supplemental['webSeats']=mount_pairs({i:final[index[i+683]]for i in (*MOUNTS,0,964)})
    return dict(code=code,source=files,solids=len(records),groups=len(GROUPS),**supplemental,
                width=float(bounds[4]),wheelbase=float(bounds[6]),contact=contacts,
                maxVolumeDeltaMM3=error,inserted=added,installed=ids,cowlClearanceMM=min(clear),
                coverClearanceMM=under,wingletGapMM=caps,crownChecks=inspection,crownPairs=len(seams),maxCrownGapMM=max(t[1]for t in seams),
                maxCrownOverlapMM3=max(t[0]for t in seams),
                script=digest(Path(__file__)),bytes=out.stat().st_size,sha256=digest(out))


def process(root,work,code,active=False):
    if not __debug__ or not root.is_dir() or not work.is_dir() or work.is_symlink():
        raise ValueError('Use an existing local directory and assertions')
    candidate=work/'Fitting.pending.step'
    target=work/'Installed.step'
    manifest=work/'Active.json'
    if active and (target.is_symlink() or manifest.is_symlink()):
        raise ValueError('No links in the export directory')
    baseline=None
    if active and target.exists():
        baseline=read(manifest)['sha256']
        if digest(target)!=baseline:raise ValueError('Export edited. Preserve your file first.')
        prior=read(manifest)
        layer=(code!='A526' or ('A526-Datum.step' in prior['source'])==
               ((root/'A526-Datum.step').exists() or (root/'Checks'/'A526-Datum.json').exists()))
        if code=='R26':
            layer=('R26-Radio.step' in prior['source'])==(
                (root/'R26-Radio.step').exists() or (root/'Checks/R26-Radio.json').exists())
            layer=layer and ('R26-Pickup.step' in prior['source'])==(
                (root/'R26-Pickup.step').exists() or (root/'Checks/R26-Pickup.json').exists())
        if code=='A526':
            layer=layer and ('A526-Chin.step' in prior['source'])==(
                (root/'A526-Chin.step').exists() or (root/'Checks/A526-Chin.json').exists())
            layer=layer and ('A526-Web.step' in prior['source'])==(
                (root/'A526-Web.step').exists() or (root/'Checks/A526-Web.json').exists())
            layer=layer and ('A526-Spoon.step' in prior['source'])==(
                (root/'A526-Spoon.step').exists() or (root/'Checks/A526-Spoon.json').exists())
            layer=layer and ('A526-Studs.step' in prior['source'])==(
                (root/'A526-Studs.step').exists() or (root/'Checks/A526-Studs.json').exists())
            layer=layer and ('A526-Tower.step' in prior['source'])==(
                (root/'A526-Tower.step').exists() or (root/'Checks/A526-Tower.json').exists())
        if code=='VCARB-03':
            layer=('VCARB-03-Struts.step' in prior['source'])==(
                (root/'VCARB-03-Struts.step').exists() or (root/'Checks/VCARB-03-Struts.json').exists())
            layer=layer and ('VCARB-03-Service.step' in prior['source'])==(
                (root/'VCARB-03-Service.step').exists() or (root/'Checks/VCARB-03-Service.json').exists())
        if code=='MCL40':
            layer=('MCL40-Bridge.step' in prior['source'])==(
                (root/'MCL40-Bridge.step').exists() or (root/'Checks'/'MCL40-Bridge.json').exists())
        if code=='W17':
            layer=('W17-Mantle.step' in prior['source'])==(
                (root/'W17-Mantle.step').exists() or (root/'Checks/W17-Mantle.json').exists())
        if code=='VF-26':
            layer=all((code+'-'+k+'.step' in prior['source'])==(
                (root/(code+'-'+k+'.step')).exists() or (root/'Checks'/(code+'-'+k+'.json')).exists())
                for k in ('Apron','Inlet','Duct'))
        if code=='RB22':
            layer=('RB22-Inlet.step' in prior['source'])==(
                (root/'RB22-Inlet.step').exists() or (root/'Checks/RB22-Inlet.json').exists())
        if code=='W17':
            layer=('W17-Aerials.step' in prior['source'])==(
                (root/'W17-Aerials.step').exists() or (root/'Checks/W17-Aerials.json').exists())
        if code in ('SF-26','MAC-26','VCARB-03','FW48','MCL40'):
            layer=layer and (code+'-Induction.step' in prior['source'])==(
                (root/(code+'-Induction.step')).exists() or (root/'Checks'/(code+'-Induction.json')).exists())
        if code in ('SF-26','FW48'):
            layer=layer and (code+'-Vanes.step' in prior['source'])==(
                (root/(code+'-Vanes.step')).exists() or (root/'Checks'/(code+'-Vanes.json')).exists())
        if code in ('SF-26','VCARB-03'):
            from forebody_variant_fit import TAGS
            mark=code+'-'+TAGS[code]
            layer=layer and (mark+'.step' in prior['source'])==(
                (root/(mark+'.step')).exists() or (root/'Checks'/(mark+'.json')).exists())
        if code=='AMR26':
            layer=layer and ('AMR26-Flags.step' in prior['source'])==(
                (root/'AMR26-Flags.step').exists() or (root/'Checks/AMR26-Flags.json').exists())
        if layer and prior['code']==code and prior['script']==digest(Path(__file__)) and all(
                digest(root/k)==value for k,value in prior['source'].items()):
            print('Current',code,target,flush=True)
            return prior
    # Exclusive creation also serializes the single rolling export. Keep the
    # user's earlier file until the whole round-trip has passed.
    with candidate.open('xb'):pass
    try:
        print('Assemble',code,flush=True)
        files,parts,targets,cockpit,nose=assemble(root,code,candidate)
        print('Reopen',code,len(parts),'parts',flush=True)
        report=validate(code,candidate,files,parts,targets)
        report['cockpit']=cockpit
        report['nose']=nose
        for k,v in files.items():assert v==digest(root/k)
        if active:
            if target.is_symlink() or ((digest(target) if target.exists() else None)!=baseline):
                raise ValueError('Active file changed while fitting')
            candidate.replace(target)
            save(manifest,report)
        snap=root/'Checks'/(code+'-Complete.json')
        save(snap,report)
        print('Checked',code,report['solids'],report['width'],report['wheelbase'],len(targets),flush=True)
        return report
    finally:
        if candidate.is_file() and not candidate.is_symlink():candidate.unlink()


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('work',type=Path)
    parser.add_argument('code',choices=CARS)
    parser.add_argument('--audit',action='store_true',help='Check and discard the temporary assembly')
    args=parser.parse_args()
    process(args.root,args.work,args.code,not args.audit)
