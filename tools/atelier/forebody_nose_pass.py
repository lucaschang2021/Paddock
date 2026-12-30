"""Fit, reopen and if requested release the last local nose treatments.

A hard link retains the exact incoming bytes. All saves target a separate
file in the same directory. Direct edits to linked library files are never
used. 'restore' puts back the prior release and its original receipt.
"""
from pathlib import Path
import json,os,sys,traceback
import bpy
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from forebody_transfer_pass import ed,before,safe
import forebody_liner_pass as seats
import forebody_liner_bind as lining
import forebody_sill_bind as saddle
import forebody_stays_bind as stay
import forebody_cowl_bind as cowl
import forebody_screen_bind as grille
import forebody_nose_finish as film
import forebody_wake_bind as wake
import forebody_bridge as arch
import forebody_brow_bind as brow
import forebody_under_bind as underside
import forebody_brow_paint as wrap
import forebody_reflector_bind as optics


def authors(code):
    files=['forebody_nose_pass.py','forebody_nose_finish.py','forebody_reflector_bind.py']
    files+=['nose_print.py','forebody_cowl_packet.py','forebody_cowl_bind.py']
    files+=['forebody_under.py','forebody_under_fit.py','forebody_under_packet.py','forebody_under_bind.py']
    files+=['forebody_brow.py','forebody_brow_fit.py','forebody_brow_packet.py','forebody_brow_bind.py',
            'forebody_brow_art.py','forebody_brow_lacquer.py','forebody_brow_paint.py','BrowPrint.png']
    if code=='SF-26':
        files+=['forebody_stays.py','forebody_stays_fit.py','forebody_stays_packet.py','forebody_stays_bind.py',
                'CrestPrint.png']
    if code=='R26':
        files+=['forebody_screen.py','forebody_screen_fit.py','forebody_screen_packet.py','forebody_screen_bind.py']
    if code=='W17':files+=['FalconPrint.png']
    if code=='VF-26':files+=['BahrainPrint.png','bahrain_print.py']
    return {key:ed.digest(ed.tree/key)for key in files}


def original(path):
    assert safe(path)and '-Surface.'in path.name
    return safe(before/path.name.replace('-Surface.','-Trim.'))


def link(path):
    dest=original(path)
    if not dest.exists():os.link(path,dest)
    assert ed.digest(dest)==ed.digest(path)
    return dest


def restore(path,temp,sha):
    assert ed.digest(original(path))==sha and not temp.exists() and safe(temp)
    os.link(original(path),temp)
    os.replace(temp,path)
    assert ed.digest(path)==sha


def counts(code,scenes):
    result=json.loads(json.dumps(scenes))
    for key,entry in result.items():
        entry['objects']+=3
        if code=='R26':entry['objects']+=1 if key=='5'else 5
    return result


def snapshot(code,prev,plan=None,change=False,collar=None,screen=None,crown=None,under=None):
    cache={}
    arch_cache={}
    mirror_cache={}
    pool={}
    if change and code=='SF-26':plan,x=stay.packet(ed.root)
    if change:collar,frame=cowl.create(ed.root,code)
    if change and code=='R26':screen,bars=grille.create(ed.root)
    if change:crown=brow.create(ed.root,code)
    brow.verify(ed.root,code,crown)
    if change:under,box=underside.create(ed.root,code)
    underside.verify(ed.root,code,under)
    assert bool(screen)==(code=='R26')
    if screen:grille.verify(ed.root,screen)
    assert collar['code']==code and collar['script']==ed.digest(cowl.SCRIPT)
    assert collar['source']==ed.digest(ed.root/(code+'-Cowl.step'))
    assert collar['checks']==ed.digest(ed.root/'Checks'/(code+'-Cowl.json'))
    summary={}
    expected_scenes=counts(code,prev['scenes'])
    record=prev['trim']
    assert record['authors']==seats.authors()
    seats.check_assets(code,record['plan'],record['sill'])
    for i in range(1,6):
        white=i==5
        sc=bpy.data.scenes[ed.title(code,i)]
        ed.show(sc)
        data=record['groups'][str(i)]
        assert sc.camera and not sc.camera.is_missing
        assert all(not ob.is_missing and not (ob.data and ob.data.is_missing)for ob in sc.objects)
        assert len(sc.objects)==(prev['scenes'] if change else expected_scenes)[str(i)]['objects']
        if change:
            assert lining.inspect(sc,record['plan'],white)==data['inlay']
            if not white:assert arch.proof(sc,code)==data['marks']
        group={'brow':brow.place(sc,crown,white,change)}
        expected=data['inlay'].copy()
        if plan:
            group['parts']=(stay.mount(sc,plan,x,ed.replace,white,pool)if change
                            else stay.examine(sc,plan,white))
            if not white:
                expected['Tub-paint']+=402
                assert group['parts']['683']['facets']==expected['Tub-paint']
        if not white:
            group['glass']=optics.apply(sc,ed.replace,mirror_cache) if change else optics.inspect(sc)
            group['imprint']=wrap.apply(sc,code,arch_cache)if change else wrap.verify(sc,code)
            group['dye']=film.apply(sc,code,ed.root,cache)if change else film.inspect(sc,code)
        group['cowl']=(cowl.mount(sc,collar,frame,blank=white)if change
                       else cowl.inspect(sc,collar,blank=white))
        group['under']=(underside.mount(sc,under,box,white)if change
                            else underside.inspect(sc,under,white))
        if screen:
            group['screen']=(grille.mount(sc,screen,bars,ed.replace,white,pool)if change
                             else grille.inspect(sc,screen,white))
        assert len(sc.objects)==expected_scenes[str(i)]['objects']
        if 'rail'in prev:
            assert wake.examine(sc,prev['rail']['plan'],white)==prev['rail']['groups'][str(i)]
        assert saddle.examine(sc,record['sill'],white)==data['saddle']
        assert lining.inspect(sc,record['plan'],white)==expected
        summary[str(i)]=group
        print('Validated',sc.name,len(sc.objects),flush=True)
    brow.counts(expected_scenes,crown)
    _,reg,guide,nose,source=ed.inventory(code)
    assert source==prev['sources']
    if not plan:
        assert ed.inspect(code,reg,guide,nose)==expected_scenes
    else:
        # The port changes the end closure only. Use the original capsule
        # checks for every untouched panel and the new closure receipts
        # for those attached to the machined nose.
        result=ed.inspect(code,reg,None,None)
        for k,block in result.items():
            assert all(v==expected_scenes[k][t]for t,v in block.items()),(k,list(block))
    assert not any(im.is_missing for im in bpy.data.images if im.users and im.source=='FILE')
    ed.show(bpy.data.scenes[ed.title(code,1)])
    return plan,summary,collar,screen,crown,under


def run(code,action):
    assert action in ('trial','publish','verify','restore')
    target,receipt=safe(ed.path(code)),safe(ed.receipt(code))
    pending=safe(target.parent/('.'+code+'-Nose.pending.blend'))
    entry=safe(receipt.with_suffix('.pending'))
    assert not pending.exists()and not entry.exists()
    current=ed.read(receipt)
    assert current['code']==code and ed.digest(target)==current['sha256']
    prev=current.get('tip')
    if prev is not None:
        assert prev['parent']==ed.digest(original(target)) and prev['record']==ed.digest(original(receipt))
        if action=='restore':
            restore(target,pending,prev['parent'])
            restore(receipt,entry,prev['record'])
            print('Restored original trim',code,flush=True)
            return
        assert prev['authors']==authors(code)
        bpy.ops.wm.open_mainfile(filepath=str(target),load_ui=False,use_scripts=False)
        donor=ed.read(original(receipt))
        assert prev['transfer']==film.TRANSFER[code]==ed.digest(ed.root/(code+'-NosePrint.png'))
        assert snapshot(code,donor,prev['plan'],collar=prev['cowl'],screen=prev['screen'],crown=prev['brow'],under=prev['under'])==(
            prev['plan'],prev['groups'],prev['cowl'],prev['screen'],prev['brow'],prev['under'])
        print('Verified final nose',code,flush=True)
        return
    assert action in ('trial','publish')
    base=link(target)
    parent=link(receipt)
    prior=ed.digest(parent)
    writers=authors(code)
    bpy.ops.wm.open_mainfile(filepath=str(target),load_ui=False,use_scripts=False)
    sequence=snapshot(code,current,change=True)
    plan,groups,collar,screen,crown,under=sequence
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(pending)
            bpy.ops.wm.open_mainfile(filepath=str(pending),load_ui=False,use_scripts=False)
            if all(l.filepath.startswith('//')for l in bpy.data.libraries if not l.parent):break
        else:raise ValueError('Relative link check')
        assert snapshot(code,current,plan,collar=collar,screen=screen,crown=crown,under=under)==sequence
        assert ed.digest(base)==ed.digest(target)==current['sha256']
        assert ed.digest(parent)==ed.digest(receipt)==prior and authors(code)==writers
        if action=='trial':
            print('Trial reopened',code,flush=True)
            return
        tip=dict(parent=current['sha256'],record=prior,plan=plan,groups=groups,cowl=collar,screen=screen,brow=crown,under=under,authors=writers)
        tip['transfer']=ed.digest(ed.root/(code+'-NosePrint.png'))
        assert tip['transfer']==film.TRANSFER[code]
        proposed=dict(current,tip=tip,sha256=ed.digest(pending),scenes=counts(code,current['scenes']))
        brow.counts(proposed['scenes'],crown)
        if plan:
            proposed['scenes']['5']['shell']=ed.edition.normals(
                next(o for o in bpy.data.scenes[ed.title(code,5)].objects if o.get(stay.STAMP)=='683').data)
        with entry.open('x',encoding='utf8')as fp:json.dump(proposed,fp,ensure_ascii=False,allow_nan=False,indent=1)
        assert ed.read(entry)==proposed
        os.replace(pending,target)
        try:os.replace(entry,receipt)
        except BaseException:
            restore(target,pending,tip['parent'])
            raise
        assert ed.digest(target)==ed.read(receipt)['sha256']
        print('Reopened nose',code,target.stat().st_size,flush=True)
    finally:
        for path in (pending,entry):
            if path.is_file()and safe(path):path.unlink()


if __name__=='__main__':
    mode,*codes=ed.args[2:]
    assert __debug__ and codes and len(set(codes))==len(codes)
    failed=[]
    for key in codes:
        assert key in film.SUPPORT
        try:run(key,mode)
        except Exception:
            traceback.print_exc()
            failed.append(key)
    if failed:raise ValueError(('Inspect',failed))
