"""Part-specific nose fairing updates measured on the installed cars.

Each car retains its own reference, earlier assembly and shared GLB buffers.
A new AP214 component replaces the existing skin at the same address. The
sparse glTF is relative to Display, so the parent Front changes are folded
into it. Nothing is applied twice. Staging data are disposable.
"""
from pathlib import Path
from argparse import ArgumentParser
from hashlib import file_digest
from contextlib import redirect_stdout
import json,os,io,sys
import numpy as np
from forebody_photograph import setup,mounted,rounded,measure,review
from forebody_cap_trials import displace,cameras,WINDOWS


def digest(path):
    with path.open('rb')as file:return file_digest(file,'sha256').hexdigest()


def get(path):return json.loads(path.read_bytes())


def source(root,code):
    files=[code+'.step',code+'-Display.gltf']
    front=root/(code+'-Front.step')
    if front.is_file():files.extend([front.name,'Checks/'+code+'-Front.json'])
    return {p:digest(root/p) for p in files}


def authors():
    return {k:digest(Path(__file__).with_name(k))for k in
            ('forebody_caps.py','forebody_cap_trials.py','forebody_photograph.py','forebody_front_package.py')}


def revised(code,items,offsets):
    from forebody_checks import skin,changed_indices
    current=skin(items)
    i,=[j for j,p in enumerate(items)if p is current]
    new=items.copy()
    new[i]=displace(current,code,offsets)
    assert changed_indices(items,new)==[i]
    return new,i


def analysis(c,code,base,new,i):
    from forebody_checks import mesh_verify,bridges,section_report,gauge
    from tip_sweep import states
    from tip_pair_study import exterior
    from geometry import periodic
    with redirect_stdout(io.StringIO()):
        scan=cameras(c,code)
        def measure_car(parts):
            s=parts[i]
            row=review(c,parts)
            row['paired']={k:dict(all=measure(a),alternate=measure(a[1::2]))
                           for k,(a,_)in scan(s).items()if len(a)}
            row['flow']=rounded(states(s.data[0]))
            return row
        a=measure_car(base);b=measure_car(new)
    assert a['halo']==b['halo']
    assert a['net']!=b['net'] and a['paired'].keys()==b['paired'].keys()
    assert a['paired']
    for k,row in b['paired'].items():
        for attr in ('all','alternate'):
            lhs=a['paired'][k][attr];rhs=row[attr]
            assert lhs['n']==rhs['n'] and rhs['mae']<=lhs['mae']+(.0011 if attr=='alternate'else .0),(code,k,attr,rhs,lhs)
    assert b['upper']['meanPx']<=a['upper']['meanPx']+.0461
    flow=np.subtract(b['flow'],a['flow'])
    assert min(b['flow'][-2:])>=.08 and max(flow[:4])<=.381 and flow[4]<=25,(code,flow)
    # Compare complete sections (not only the net control points).
    cuts=np.r_[np.arange(2.,710.,2.),np.arange(710.,1851.,10.)]
    def strips(p):return periodic(32,4)[0]@exterior(p.data[0],cuts)[0]
    x,y=strips(base[i]),strips(new[i])
    delta=y-x
    assert abs(delta[:,:,[0,2]]).max()<1.e-7
    assert abs(delta[cuts>=710.]).max()<.0001
    profile=np.ptp(y[:,:,1],axis=1)-np.ptp(x[:,:,1],axis=1)
    assert profile[cuts>=110.].min()>=-1.5
    envelope=dict(cuts=len(cuts),firstProtected=710.,
                  peak=rounded(abs(delta).max()),longitudinalAndTransverse=rounded(abs(delta[:,:,[0,2]]).max()),
                  deepening=rounded(profile.max()),thinning=rounded(profile.min()))
    part=new[i]
    info=mesh_verify(part,True)
    assert min(info['rawArea'],info['mobileArea'])>0
    bound=section_report(c,part)
    pack=bridges(c,new)
    for q in pack.values():assert q['faces']['zero']==q['faces']['reversed']==0
    for entry in [bound,*[q['limits'] for q in pack.values()]]:
        assert min(entry[k]for k in ('reach','clearanceFront','minimumCover','side','keel','crown'))>.25
    assert bound['radius950']>=20 and bound['radiusXA']>=45
    assert bound['minimumCurvaturePerM']>0 and bound['flankAngleDeg']<.0001
    guide=gauge(c,part)[0]
    assert min(guide[k]for k in ('Full','ground','roof','width','negative'))>0 and guide['radius']>45
    print('Measured',code,{k:[a['paired'][k]['all']['mae'],v['all']['mae']]for k,v in b['paired'].items()},
          envelope,flush=True)
    return dict(before=a,after=b,envelope=envelope,bound=bound,gauge=guide,bridges=pack)


def white_packet(c,before,after,i,out):
    from white_packet import crc_surface,appearance
    from white_audit import assembly
    assert out.parent.name=='profile' and out.name==c.code.replace(' ','-')+'-cap-white.npz'
    result={}
    for tag,model in [('before',before),('now',after)]:
        p=model[i]
        _,xyz,norm,tri,m,*_=assembly(c,parts=[p])
        v,f,n,size,paint,vol=crc_surface(p,xyz,norm,tri,appearance(p,m))
        v[:,0]-=c.front
        for k,a in zip('PFNSMV',(v[:,[0,2,1]]*[.001,-.001,.001],f,
                        n[:,[0,2,1]]*[1.,-1.,1.],size,paint,vol),strict=True):
            result[f'{i}_{tag}_{k}']=np.asarray(a)
    tmp=out.with_suffix('.pending')
    assert not out.is_symlink()and not tmp.is_symlink()and not tmp.exists()
    try:
        with tmp.open('xb')as f:np.savez_compressed(f,**result)
        with np.load(tmp,allow_pickle=False)as z:assert all(np.array_equal(z[k],a)for k,a in result.items())
        tmp.replace(out)
    finally:
        if tmp.is_file()and not tmp.is_symlink():tmp.unlink()
    print('Inspection packet',out.name,out.stat().st_size,flush=True)


def packet(root,stage,mode,code):
    from forebody_front_package import (specific,revision,use,build_module,series,links,fingerprint,convert)
    from forebody_correction import setting
    from forebody_checks import skin
    from forebody_cap_charts import chart
    here=Path(__file__).parent
    book=root/'Checks'/(code+'-Cap.json')
    label=code+'-Cap'
    step=root/(label+'.step')
    scene=root/(label+'.gltf')
    handoff=stage/'profile'/(code+'-cap-white.npz')
    data=stage/'checks'/(code+'-Stations.json')
    sheet=stage/'audit'/(code+'-Stations.webp')
    assert not any(p.is_symlink()for p in (book,step,scene,data,sheet,handoff))
    plan=get(here/'forebody_cap_profiles.json')[code]
    assert code in WINDOWS
    deps=authors()
    files=source(root,code)
    c,base=mounted(code)
    q=skin(base)
    assert fingerprint(q.data[0])==plan['parent']
    new,i=revised(code,base,plan['moves'])
    assert i==0
    if (root/(code+'-Front.step')).is_file():
        prior=get(root/'Checks'/(code+'-Front.json'))['step']
        assert files[prior['file']]==prior['sha256']
        entry,=[t for t in prior['items']if t['local']==i]
        assert entry['net']==plan['parent']
    if book.is_file():
        old=get(book)
        assert old['code']==code and old['plan']==plan and old['authors']==deps
        assert old['source']==files and digest(step)==old['step']['sha256']
        assert digest(scene)==old['display']['sha256']
        assert old['step']['items'][0]['net']==fingerprint(new[i].data[0])
        if mode=='handoff':return white_packet(c,base,new,i,handoff)
        print('Already checked',code,flush=True)
        return
    assert not step.exists()and not scene.exists()
    assert mode!='handoff'
    with setting('fitted'),use('equipped'):stock=specific(c)
    content,display=series(c,code,root,stock,new)
    display['file']=scene.name
    print('Sparse',code,display['bytes'],list(display['patch']),flush=True)
    study=analysis(c,code,base,new,i)
    if mode=='proof':
        return chart(stage,c,code,plan,base[i],new[i],study,display,deps)
    check=get(data)
    normalized=json.loads(json.dumps(study,default=convert,allow_nan=False))
    assert check['code']==code and check['plan']==plan and check['authors']==deps
    assert check['before']==normalized['before'] and check['after']==normalized['after']
    assert check['display']==display['sha256'] and check['sha256']==digest(sheet)
    assert mode=='install'
    targets=[step,scene,book]
    temps=[p.with_name('.'+p.name+'.pending')for p in targets]
    assert not any(p.is_symlink()or p.exists()for p in temps)
    try:
        assembly=links(root,c,code,base,new,[i])
        model=build_module(root,temps[0],c,code,base,new,[i])
        model['file']=step.name
        item,=model['items']
        assert item['net']==fingerprint(new[i].data[0])and item['baseline']==plan['parent']
        lip=study['after']['lip']
        for point in item['sections']:
            if point['setback']in lip['station']:
                n=lip['station'].index(point['setback'])
                assert abs(lip['depth'][n]-point['new'])<.008,(code,point)
        rec=dict(code=code,plan=plan,source=files,authors=deps,checks=assembly,display=display,
                 step=model,shift=-c.front*.001,chart=check['sha256'],study=normalized)
        spec=json.dumps(rec,ensure_ascii=False,allow_nan=False,default=convert,indent=1).encode()
        temps[1].write_bytes(content);temps[2].write_bytes(spec)
        assert get(temps[2])==json.loads(spec)
        assert digest(temps[1])==display['sha256'] and digest(temps[0])==model['sha256']
        assert source(root,code)==files and deps==authors()
        assert not any(p.exists() or p.is_symlink() for p in targets)
        for temp,final in zip(temps,targets,strict=True):temp.rename(final)
        print('Installed',code,item['id'],assembly['travel']['poses'],model['sha256'],flush=True)
    finally:
        for p in temps:
            if p.parent==root and p.is_file()and not p.is_symlink():p.unlink()


if __name__=='__main__':
    a=ArgumentParser(description=__doc__)
    a.add_argument('root',type=Path)
    a.add_argument('latest',type=Path)
    a.add_argument('mode',choices=('install','proof','handoff'))
    a.add_argument('codes',nargs='+',choices=WINDOWS)
    opt=a.parse_args()
    assert __debug__ and opt.root.name=='Forebody'
    assert opt.latest==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    setup(opt.root)
    for code in opt.codes:packet(opt.root,opt.latest,opt.mode,code)
