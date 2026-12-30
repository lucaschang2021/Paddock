"""Replace the six cockpit mouldings in all five scenes, then reopen.

The previous art release stays in the single rolling snapshot set. All
writes use a sibling staging file. Never edit a shared inode in place.
This pass also installs the small tailored covers and their transfer layer.
"""
from pathlib import Path
import json,os,sys,traceback
import bpy
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from forebody_transfer_pass import ed,before,safe
import forebody_bridge as ink
import forebody_liner_bind as lining
import forebody_sill_bind as saddle
from forebody_stencil import check as earlier
import forebody_wake_bind as wake

SOURCE=Path(__file__).resolve().parent


def authors():
    names=('forebody_liner_pass.py','forebody_liner_packet.py','forebody_liner_bind.py',
           'forebody_sill_packet.py','forebody_sill_fit.py','forebody_sill_bind.py',
           'forebody_cheek.py','forebody_cheek.json','forebody_bridge.json',
           'forebody_bridge.py','forebody_bridge_art.py','BridgePrint.png')
    return {n:ed.digest(SOURCE/n)for n in names}


def version(item):
    assert safe(item)and '-Surface.'in item.name
    return safe(before/item.name.replace('-Surface.','-Press.'))


def retain(item):
    dest=version(item)
    if not dest.exists():os.link(item,dest)
    assert dest.stat().st_size==item.stat().st_size and ed.digest(dest)==ed.digest(item)
    return dest


def restore(target,tmp,sha):
    src=version(target)
    assert src.is_file() and ed.digest(src)==sha and not tmp.exists()and safe(tmp)
    os.link(src,tmp)
    os.replace(tmp,target)
    assert ed.digest(target)==sha


def check_assets(code,plan,sill):
    for tag,data in (('Inlay',plan),('Sill',sill)):
        if not data:
            assert code=='AMR26'and tag=='Sill'
            continue
        base=code+'-'+tag
        assert data['code']==code
        assert data['source']==ed.digest(ed.root/(base+'.step'))
        assert data['checks']==ed.digest(ed.CHECKS/(base+'.json'))


def inspect(code,reg,guide,nose,prev,plan=None,sill=None,modify=False):
    if modify:
        plan,liners=lining.create(ed.root,code)
        sill,pool=saddle.create(ed.root,code)
    else:
        liners={o[lining.INDEX]:o for o in bpy.data.objects if not o.library and lining.INDEX in o}
    assert len(liners)==6 and all(not o.users_collection and o.hide_render for o in liners.values())
    assert all(o.data.has_custom_normals for o in liners.values())
    check_assets(code,plan,sill)
    if 'registerFilm'in prev and (modify or code!='AMR26'):
        for i in range(1,5):
            assert earlier(bpy.data.scenes[ed.title(code,i)],code)==prev['registerFilm']['groups'][str(i)]
    cache={}
    records={}
    for i in range(1,6):
        sc=bpy.data.scenes[ed.title(code,i)]
        ed.show(sc)
        if modify:
            body=lining.mount(sc,plan,liners,ed.replace,i==5)
            lip=saddle.install(sc,sill,pool,i==5)
        else:
            body=lining.inspect(sc,plan,i==5)
            lip=saddle.examine(sc,sill,i==5)
        labels=[]
        if i!=5:
            if 'rail'in prev:wake.proof(sc)
            labels=ink.mount(sc,code,cache)if modify else ink.proof(sc,code)
        if 'rail'in prev:assert wake.examine(sc,prev['rail']['plan'],i==5)==prev['rail']['groups'][str(i)]
        records[str(i)]=dict(inlay=body,saddle=lip,marks=labels)
        print('Cockpit',code,i,body,lip,labels,flush=True)
    assert all(o.users for o in liners.values())
    result=ed.inspect(code,reg,guide,nose)
    expected=json.loads(json.dumps(prev['scenes']))
    for k,block in expected.items():
        block['objects']+=2 if sill else 0
        if code!='MCL40':continue
        for q in sill['jobs']:
            if q['part']!=saddle.SHELL:continue
            if k=='5':
                key=str(q['id'])
                assert result[k]['clay']['source'][key]==q['triangles']
                block['clay']['source'][key]=q['triangles']
            else:
                key=str(q['group'])+'-paint'
                s=result[k]['seats'][key]
                assert s['inserted']==q['triangles']and s['custom']
                block['seats'][key]=s
    assert expected==result,[(k,t)for k,v in result.items()for t,q in v.items()if expected[k][t]!=q]
    ed.show(bpy.data.scenes[ed.title(code,1)])
    return plan,sill,records,result


def run(mode,code):
    assert mode in ('test','publish','verify','restore')and code in ink.CARS
    dest=safe(ed.path(code))
    stamp=safe(ed.receipt(code))
    pending=safe(ed.root/('.'+code+'-Trim.pending.blend'))
    entry=safe(stamp.with_suffix('.pending'))
    assert not pending.exists()and not entry.exists()
    current=ed.read(stamp)
    assert current['code']==code and ed.digest(dest)==current['sha256']
    if mode=='restore':
        rec=current['trim']
        assert ed.read(version(stamp))['sha256']==rec['parent']
        assert ed.digest(version(stamp))==rec['record']
        restore(dest,pending,rec['parent'])
        restore(stamp,entry,rec['record'])
        print('Restored prior release',code,flush=True)
        return
    _,reg,guide,nose,source=ed.inventory(code)
    assert source==current['sources']
    checks=authors()
    if 'trim'in current:
        rec=current['trim']
        assert rec['parent']==ed.digest(version(dest)) and rec['record']==ed.digest(version(stamp))
        assert rec['authors']==checks and rec['recipe']==ink.signature()
        prev=ed.read(version(stamp))
        bpy.ops.wm.open_mainfile(filepath=str(dest),load_ui=False,use_scripts=False)
        inspected=inspect(code,reg,guide,nose,prev,rec['plan'],rec['sill'])
        assert inspected[2:]==(rec['groups'],current['scenes'])
        print('Verified cockpit release',code,flush=True)
        return
    assert mode!='verify'
    old,backup=retain(dest),retain(stamp)
    archive=ed.digest(backup)
    bpy.ops.wm.open_mainfile(filepath=str(dest),load_ui=False,use_scripts=False)
    sequence=inspect(code,reg,guide,nose,current,modify=True)
    plan,sill,groups,scenes=sequence
    if mode=='test':return
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(pending)
            bpy.ops.wm.open_mainfile(filepath=str(pending),load_ui=False,use_scripts=False)
            if all(l.filepath.startswith('//')for l in bpy.data.libraries if not l.parent):break
        else:raise ValueError('Absolute links in saved copy')
        assert inspect(code,reg,guide,nose,current,plan,sill)==sequence
        assert not any(im.is_missing for im in bpy.data.images if im.users and im.source=='FILE')
        assert ed.inventory(code)[-1]==source and checks==authors()
        assert ed.digest(old)==ed.digest(dest)==current['sha256']
        assert archive==ed.digest(stamp)==ed.digest(backup)
        rec=dict(parent=current['sha256'],record=archive,authors=checks,plan=plan,sill=sill,
                 groups=groups,recipe=ink.signature(),arch=ink.CARS[code])
        data=dict(current,scenes=scenes,trim=rec,sha256=ed.digest(pending))
        with entry.open('x',encoding='utf8')as out:
            json.dump(data,out,indent=1,ensure_ascii=False,allow_nan=False)
        assert data==ed.read(entry)
        os.replace(pending,dest)
        try:os.replace(entry,stamp)
        except BaseException:
            restore(dest,pending,rec['parent'])
            raise
        assert ed.digest(dest)==ed.read(stamp)['sha256']
        print('Reopened trim',code,dest.stat().st_size,flush=True)
    finally:
        for p in (pending,entry):
            if p.is_file()and safe(p):p.unlink()


if __name__=='__main__':
    mode,*cars=ed.args[2:]
    assert __debug__ and len(set(cars))==len(cars)>0
    failed=[]
    for code in cars:
        try:run(mode,code)
        except Exception:
            traceback.print_exc()
            failed.append(code)
    if failed:raise ValueError(('Needs inspection',failed))
