"""Install accepted control-ring changes, one car at a time.

Call 'consider' first, then 'manufacture' and 'coat'. Read back the
unchanged base and the candidate independently, and publish the candidate
only on a successful readback. The checked status travels with each car.
"""
from pathlib import Path
from argparse import ArgumentParser
import os,gc
import numpy as np
os.environ.setdefault('ATELIER_SERIES','track')
from forebody_correction import setting,CROWN,BLADE
from forebody_mould import use
from forebody_panels import panel_arrays,sparse
from forebody_release import (read,save,code,hashfile,dimensions,connections,
    GRID,Binary,colours,GROUPS,shared,specific,export,panels,packing,reuse_images,model_file)
from forebody_livery import cut
from track_glb_check import film_from_metal
from PIL import Image
import glb


def signed(root,c,checks):
    ident=code(c)
    proposal=read(checks/(ident+'-revision.json'))
    assert list(proposal['blade'])==list(BLADE[ident])
    assert {int(k):v for k,v in proposal['crown'].items()}==CROWN.get(ident,{})
    prior=read(root/'Inspection.json')[ident]
    candidate=proposal['inspection']
    assert candidate['model']==c.code and candidate['team']==c.id
    assert prior['sweep']==candidate['sweep'] and candidate['sweep']['newContacts']==0
    assert all(candidate['sight'][k]==prior['sight'][k]for k in ('misses','blocked','intrusionPx'))
    return proposal


def edits(c,profile):
    # The base libraries have the approved panel layout, *without* the
    # separate inboard camera kit. Capture only changes relative to it.
    with setting('first'):
        old=panel_arrays(c,'volume')
    with setting('fitted'):
        next_version=panel_arrays(c,'volume')
    data=sparse(old,next_version)
    tags=[key for key in data if key.count('_')==1]
    groups={k.split('_')[1].split('-')[0] for k in tags}
    expected={'0','1','6'} if c.id=='aston_martin' else {'0','6'}
    from forebody_apron import enabled
    if enabled(c):expected.add('1')
    # Only the Aston keel moves the central flap housing and its linkage.
    assert groups==expected,(code(c),groups,tags)
    for k in tags:
        # The W17 deflectors slide along the crown. Their chord and
        # clearances are exercised separately in the assembly check.
        distance=.059 if c.id=='mercedes' and k.endswith('_6-0') else .030
        if enabled(c) and k.endswith('_1-0'):distance=.113
        assert len(data[k]) and np.max(abs(data[k][:,4:7]-data[k][:,1:4]))<distance
    path=profile/(code(c)+'-correction.npz')
    assert not path.is_symlink()
    np.savez_compressed(path,**data)
    return dict(file=path.name,digest=hashfile(path),panels={k:len(data[k])for k in tags})


def consider(c,root,temp,study,profile):
    ident=code(c)
    proposal=signed(root,c,study)
    details=edits(c,profile)
    q=read(root/'Dimensions.json')[ident]
    a=read(root/'Surfaces.json')[ident]
    assert q['sha256']==hashfile(root/(ident+'.step'))
    assert a['sha256']==hashfile(root/(ident+'.glb'))
    base={k:read(root/(k+'.json'))[ident] for k in
          ('Assembly','Inspection','Sections','Connections','Dimensions','Surfaces','Circuit','Optics')}
    current=read(study/(ident+'-installed.json'))
    assert hashfile(root/(ident+'.blend'))==current['sha256']
    base['installed']=current
    for name in ('studio','circuit-final','daylight-final','metered','clay','instrument-details'):
        path=study/(ident+'-'+name+'.json')
        if path.is_file():base[name]=read(path)
    # Save short metadata, never duplicate an asset to create the log.
    anchor=study/(ident+'-before.json')
    if anchor.is_file():
        old=read(anchor)
        for k in ('Assembly','Inspection','Surfaces','Dimensions'):assert old[k]==base[k]
    save(anchor,base)
    details['acceptance']=hashfile(study/(ident+'-revision.json'))
    save(study/(ident+'-accepted.json'),details)
    print('Local correction',ident,details['panels'],flush=True)


def validate(c,root,study,profile):
    ident=code(c)
    saved=read(study/(ident+'-accepted.json'))
    assert hashfile(profile/saved['file'])==saved['digest']
    assert saved['acceptance']==hashfile(study/(ident+'-revision.json'))
    return signed(root,c,study)


def capture(c,root,temp,study,profile):
    """Capture receipts for the earlier lighting proofs, once, before replacement.

    CAD manufacture can finish in parallel to Cycles. Do not reuse live
    structural manifests here. They now refer to a later edition.
    """
    ident=code(c)
    validate(c,root,study,profile)
    anchor=study/(ident+'-before.json')
    base=read(anchor)
    assert hashfile(root/(ident+'.blend'))==base['installed']['sha256']
    assert read(root/'Dimensions.json')[ident]['sha256']==read(study/(ident+'-revised-Dimensions.json'))['row']['sha256']
    if 'studio' not in base:
        assert ident=='A526'
        assert not (root/(ident+'-Studio.blend')).exists()
        return
    assert hashfile(root/(ident+'-Studio.blend'))==base['studio']['sha256']
    for key in ('studio','circuit-final','daylight-final','metered','instrument-details'):
        current=read(study/(ident+'-'+key+'.json'))
        if key in base:assert current==base[key]
        base[key]=current
        if key.endswith('-final'):
            assert current['sha256']==hashfile(study.parent/'audit'/current['file'])
    assert base['metered']['sha256']==base['daylight-final']['sha256']
    save(anchor,base)
    print('First generation recorded',ident,base['metered']['now'],flush=True)


def slot(root,c,field,row):
    book=root/(field+'.json')
    old=read(book)
    if isinstance(old,list):old[GRID.index(c)]=row
    else:old[code(c)]=row
    save(book,old)


def claim(root,temp,c,suffix,record,study):
    ident=code(c)
    name=ident+suffix
    host=root/name
    staged=temp/name
    assert root.resolve()!=temp.resolve() and not host.is_symlink()and not staged.is_symlink()
    assert not staged.exists(),staged
    old=read(study/(ident+'-before.json'))[record]
    assert hashfile(host)==old['sha256'],host
    return host,staged,old


def install(c,root,stage,path,prior,record,study):
    ident=code(c)
    assert not stage.is_symlink()and not path.is_symlink()
    assert stage.name==path.name and path.parent==root
    assert hashfile(path)==prior['sha256'] and hashfile(stage)==record['row']['sha256']
    assert record['row']['sha256']!=prior['sha256']
    record['prior']=prior['sha256']
    label=record['mode']
    receipt=study/(ident+'-revised-'+label+'.json')
    save(receipt,record)
    stage.replace(path)
    assert hashfile(path)==record['row']['sha256']
    slot(root,c,label,record['row'])
    if label=='Dimensions':
        slot(root,c,'Grid',record['manifest'])
        slot(root,c,'Connections',record['contact'])
        slot(root,c,'Inspection',record['geometry'])


def manufacture(c,root,temp,study,profile):
    proposal=validate(c,root,study,profile)
    name=code(c)
    path,stage,old=claim(root,temp,c,'.step','Dimensions',study)
    raw=shared()+specific(c)
    try:
        link=connections(c,raw)
        assert link['componentCount']==1 and link['connected']==old['solids']
        inventory=export(c,temp)
        row=dimensions(c,raw,inventory,stage)
        assert inventory==read(root/'Grid.json')[GRID.index(c)]
        for key in ('solids','wheelbase','width','length','height'):
            assert abs(row[key]-old[key])<.001,(name,key,row[key],old[key])
        record=dict(mode='Dimensions',row=row,contact=link,manifest=inventory,geometry=proposal['inspection'])
        install(c,root,stage,path,old,record,study)
        print('STEP readback',name,row['solids'],'connected',row['width'],flush=True)
    finally:
        if stage.is_file() and not stage.is_symlink() and stage.parent==temp:stage.unlink()

def coat(c,root,temp,study,profile):
    ident=code(c)
    proposal=validate(c,root,study,profile)
    path,stage,old=claim(root,temp,c,'.glb','Surfaces',study)
    assert read(root/'Inspection.json')[ident]==proposal['inspection']
    extras=colours(c.id)['mixes']
    try:
        with glb.bake_space(profile,temp.parent/'cache'/'bake')as bake:
            try:
                items=list(panels(c))
                packing(c,items,8192)
                glb.bake(bake,GRID.index(c),items,8192,c,[])
                cut(path,ident+'-correction',bake,profile,study)
                patch=read(study/(ident+'-correction-transfer.json'))
                if 'circuit-film' in old['paintSHA256']:
                    with Image.open(bake/'circuit-rm.png')as im:
                        film=film_from_metal(im)
                        film.save(bake/'circuit-film.png',compress_level=6)
                result=Binary(c,extras)
                inks=reuse_images(c,result,path,circuit=bake)
                assert patch['pressed']==[inks[z] for z in ('circuit','circuit-rm')]
                assert all(v==inks[k] for k,v in old['paintSHA256'].items()
                           if k not in ('circuit','circuit-rm','circuit-film'))
                for i in range(len(GROUPS)):
                    result.group(c,i,[p for p in items if p.group==i])
                result.save(stage)
                del items,result
            finally:
                glb.release_maps(bake)
        gc.collect()
        record=model_file(c,shared()+specific(c),stage,proposal['inspection']['sight'])
        record['paintSHA256']=inks
        assert record['triangles']==old['triangles']and record['variants']==5
        report=dict(mode='Surfaces',row=record,transfer=patch)
        install(c,root,stage,path,old,report,study)
        print('Delivered GLB',ident,'triangles',record['triangles'],'colour',patch['pixels'],flush=True)
    finally:
        if stage.is_file() and not stage.is_symlink() and stage.parent==temp:stage.unlink()


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('fore',type=Path)
    p.add_argument('workspace',type=Path)
    p.add_argument('command',choices=('consider','manufacture','coat','capture'))
    p.add_argument('cars',nargs='+')
    o=p.parse_args()
    lookup={code(c):c for c in GRID}
    home=o.fore.resolve()
    base=o.workspace.resolve()
    temp=base/'shared'
    study=base/'latest/checks'
    profile=base/'latest/profile'
    assert __debug__ and all(t.is_dir() and not t.is_symlink()for t in (temp,study,profile,home))
    assert home.drive==temp.drive and home!=temp
    with setting('fitted'),use('equipped'):
        for k in o.cars:
            print(o.command,k,flush=True)
            globals()[o.command](lookup[k],home,temp,study,profile)
            gc.collect()
