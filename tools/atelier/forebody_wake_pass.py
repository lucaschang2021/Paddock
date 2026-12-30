"""Fit the signed RB22 CAD rails to the current five-scene master."""
from pathlib import Path
import os,sys,json
import bpy
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import forebody_wake_bind as wake
from forebody_transfer_pass import ed,safe,before,addlink,recover


def check_plan(plan,modify=False):
    code='RB22'
    if modify:plan,pool=wake.create(ed.root)
    else:pool={ob[wake.INDEX]:ob for ob in bpy.data.objects if not ob.library and wake.INDEX in ob}
    assert len(pool)==18 and all(not q.users_collection and q.hide_render for q in pool.values())
    assert all(q.data.has_custom_normals for q in pool.values())
    totals={};cache=[]
    for i in range(1,6):
        sc=bpy.data.scenes[ed.title(code,i)]
        ed.show(sc)
        if modify:
            totals[str(i)]=wake.mount(sc,plan,pool,ed.replace,i==5)
            if i!=5:wake.printing(sc,cache)
        else:
            totals[str(i)]=wake.examine(sc,plan,i==5)
            if i!=5:wake.proof(sc)
        print('Rail',i,totals[str(i)],flush=True)
    ed.show(bpy.data.scenes[ed.title(code,1)])
    return plan,totals


def run(mode):
    code='RB22'
    assert mode in ('test','publish','verify','restore')
    dest=safe(ed.path(code))
    stamp=safe(ed.receipt(code))
    pending=safe(ed.root/'.RB22-Rail.pending.blend')
    entry=safe(stamp.with_suffix('.pending'))
    assert not pending.exists()and not entry.exists()
    prev=ed.read(stamp)
    assert prev['code']==code and prev['sha256']==ed.digest(dest)
    if mode=='restore':
        rec=prev['rail']
        assert ed.read(before/stamp.name)['sha256']==rec['parent']
        assert ed.digest(before/stamp.name)==rec['record']
        assert ed.digest(before/dest.name)==rec['parent']
        recover(pending,dest,rec['parent'])
        recover(entry,stamp,rec['record'])
        print('Restored baseline',code)
        return
    _,reg,guide,nose,signature=ed.inventory(code)
    assert signature==prev['sources']
    checks=ed.digest(ed.CHECKS/'RB22-Wake.json')
    authors=wake.authors()
    if 'rail' in prev:
        rec=prev['rail']
        assert checks==rec['checks']and authors==rec['authors']
        assert rec['parent']==ed.digest(before/dest.name)and rec['record']==ed.digest(before/stamp.name)
        assert ed.digest(ed.root/'RB22-Wake.step')==rec['plan']['source']
        ed.run('verify',code)
        assert check_plan(rec['plan'])[1]==rec['groups']
        print('Verified RB22',flush=True)
        return
    assert mode!='verify'
    old=addlink(dest)
    note=addlink(stamp)
    archive=ed.digest(note)
    bpy.ops.wm.open_mainfile(filepath=str(dest),load_ui=False,use_scripts=False)
    plan,groups=check_plan(None,True)
    assert ed.inspect(code,reg,guide,nose)==prev['scenes']
    if mode=='test':return
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(pending)
            bpy.ops.wm.open_mainfile(filepath=str(pending),load_ui=False,use_scripts=False)
            if all(l.filepath.startswith('//')for l in bpy.data.libraries if not l.parent):break
        else:raise ValueError('Relative links lost')
        assert check_plan(plan)[1]==groups
        assert ed.inspect(code,reg,guide,nose)==prev['scenes']
        assert ed.inventory(code)[-1]==signature
        assert ed.digest(old)==ed.digest(dest)==prev['sha256']
        assert archive==ed.digest(stamp)==ed.digest(note)
        assert ed.digest(ed.root/'RB22-Wake.step')==plan['source']and wake.authors()==authors
        assert ed.digest(ed.CHECKS/'RB22-Wake.json')==checks
        rec=dict(plan=plan,parent=prev['sha256'],record=archive,authors=authors,
                 groups=groups,checks=checks)
        finished=dict(prev,sha256=ed.digest(pending),rail=rec)
        with entry.open('x',encoding='utf8')as out:
            json.dump(finished,out,ensure_ascii=False,allow_nan=False,indent=1)
        assert ed.read(entry)==finished
        os.replace(pending,dest)
        try:os.replace(entry,stamp)
        except BaseException:
            recover(pending,dest,rec['parent'])
            raise
        assert ed.digest(dest)==ed.read(stamp)['sha256']
        print('Reopened rail',code,dest.stat().st_size,flush=True)
    finally:
        for p in (pending,entry):
            if p.is_file() and safe(p):p.unlink()


if __name__=='__main__':
    assert __debug__
    run(ed.args[2])
