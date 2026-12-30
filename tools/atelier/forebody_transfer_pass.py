"""Register removable paint details on the local surface masters.

The registered geometry, white model and linked parents are immutable.
A single prior version lives on the same drive. Hard link before saving
and replace by rename, never write through a link. The old version can be
restored in seconds by running with 'restore' and an explicit car list.
"""
from pathlib import Path
import json,os,sys
import bpy
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import forebody_surface as ed
import forebody_stencil as film

before=ed.work.parent/'shared'/'v1_baseline'
assert before.is_dir() and not before.is_symlink() and before.resolve()==before


def safe(p):
    assert not p.is_symlink() and p.parent.resolve() in (ed.root,ed.CHECKS,before)
    return p


def addlink(item):
    p=safe(before/item.name)
    if not p.exists():
        os.link(item,p)
    assert p.stat().st_size==item.stat().st_size and ed.digest(p)==ed.digest(item)
    return p


def recover(tmp,target,expected):
    assert not tmp.exists() and safe(tmp)
    p=safe(before/target.name)
    assert p.is_file() and ed.digest(p)==expected
    os.link(p,tmp)
    os.replace(tmp,target)
    assert ed.digest(target)==expected


def groups(code,modify):
    totals={}
    cache={}
    for i in range(1,5):
        sc=bpy.data.scenes[ed.title(code,i)]
        assert sc['Panel lacquer']==ed.enamel.identity()
        if modify:
            film.apply(sc,code,cache)
        totals[str(i)]=film.check(sc,code)
        for ob in sc.objects:
            if 'Original finish' not in ob:continue
            m=ob.active_material
            if film.TAG not in m:continue
            q,=[n for n in m.node_tree.nodes if n.label==film.TAG]
            f=q.inputs['Transfer']
            f.default_value=0.
            assert not f.is_linked and f.default_value==0.
            f.default_value=1.
    assert film.TAG not in bpy.data.scenes[ed.title(code,5)]
    return totals


def run(code,mode):
    assert code in film.CARS and mode in ('test','publish','verify','restore')
    dest=safe(ed.path(code))
    stamp=safe(ed.receipt(code))
    pending=safe(ed.root/('.'+code+'-Register.pending.blend'))
    entry=safe(stamp.with_suffix('.pending'))
    assert not pending.exists() and not entry.exists()
    prev=ed.read(stamp)
    assert prev['code']==code and ed.digest(dest)==prev['sha256']
    if mode=='restore':
        rec=prev['registerFilm']
        proof=before/stamp.name
        prior=ed.read(proof)
        assert ed.digest(proof)==rec['record'] and prior['sha256']==rec['parent']
        assert ed.digest(before/dest.name)==rec['parent']
        recover(pending,dest,rec['parent'])
        recover(entry,stamp,rec['record'])
        print('Restored',code,flush=True)
        return
    _,reg,guide,nose,signature=ed.inventory(code)
    assert prev['sources']==signature
    if not film.sections(code):
        ed.run('verify',code)
        return
    source=ed.work.parent/'shared'/'reference'/film.CARS[code]['photo']
    photograph=ed.digest(source)
    if 'registerFilm' in prev:
        record=prev['registerFilm']
        assert record['recipe']==film.identity() and record['reference']==photograph
        assert record['parent']==ed.digest(before/dest.name)
        assert record['record']==ed.digest(before/stamp.name)
        ed.run('verify',code)
        assert record['groups']==groups(code,False)
        print('Checked ink',code,flush=True)
        return
    assert mode!='verify'
    old=addlink(dest)
    note=addlink(stamp)
    archive=ed.digest(note)
    bpy.ops.wm.open_mainfile(filepath=str(dest),load_ui=False,use_scripts=False)
    assert all(sc.camera for sc in bpy.data.scenes if not sc.library)
    totals=groups(code,True)
    print('Secondary film',code,totals,flush=True)
    assert prev['scenes']==ed.inspect(code,reg,guide,nose)
    if mode=='test':return
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(pending)
            bpy.ops.wm.open_mainfile(filepath=str(pending),load_ui=False,use_scripts=False)
            if all(l.filepath.startswith('//')for l in bpy.data.libraries if not l.parent):break
        else:raise ValueError('Relative links changed')
        assert ed.inspect(code,reg,guide,nose)==prev['scenes']
        assert groups(code,False)==totals
        assert ed.inventory(code)[-1]==signature
        assert ed.digest(old)==ed.digest(dest)==prev['sha256']
        assert archive==ed.digest(stamp)==ed.digest(note)
        record=dict(parent=prev['sha256'],record=archive,recipe=film.identity(),reference=photograph,
                    groups=totals,script=ed.digest(Path(__file__)),annotation=film.CARS[code])
        finished=dict(prev,sha256=ed.digest(pending),registerFilm=record)
        with entry.open('x',encoding='utf8')as out:
            json.dump(finished,out,ensure_ascii=False,allow_nan=False,indent=1)
        assert ed.read(entry)==finished
        os.replace(pending,dest)
        try:os.replace(entry,stamp)
        except BaseException:
            recover(pending,dest,record['parent'])
            raise
        assert ed.digest(dest)==ed.read(stamp)['sha256']
        print('Reopened film',code,dest.stat().st_size,flush=True)
    finally:
        for p in (pending,entry):
            if p.is_file() and safe(p):p.unlink()


if __name__=='__main__':
    mode,*cars=ed.args[2:]
    assert __debug__ and len(set(cars))==len(cars)>0
    for code in cars:run(code,mode)
