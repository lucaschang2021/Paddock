"""Fit the later racing script without rebaking or changing the Halo master."""
from pathlib import Path
import json,sys,os
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bpy
from forebody_nose_pass import ed,safe,original,snapshot,authors
import forebody_script_bind as line

code=line.CODE
previous=ed.work.parent/'shared'/'v1_baseline'


def prior(p):
    assert previous.resolve()==previous and previous.is_dir()and not previous.is_symlink()
    q=previous/safe(p).name.replace('-Surface.', '-Lettering.')
    assert not q.is_symlink()and q.resolve()==q
    return q


def validate(retained):
    t=retained['tip']
    assert t['authors']==authors(code)
    assert ed.digest(original(ed.path(code)))==t['parent']
    assert ed.digest(original(ed.receipt(code)))==t['record']
    manifest=ed.read(original(ed.receipt(code)))
    expected=(t['plan'],t['groups'],t['cowl'],t['screen'],t['brow'],t['under'])
    after=snapshot(code,manifest,t['plan'],collar=t['cowl'],screen=t['screen'],crown=t['brow'],under=t['under'])
    assert after==expected


def script(mode):
    assert mode in ('trial','publish','verify','restore') and __debug__
    path,receipt=map(safe,(ed.path(code),ed.receipt(code)))
    data=ed.read(receipt)
    assert data['code']==code and data['sha256']==ed.digest(path)
    incoming=ed.digest(receipt)
    a=safe(ed.root/'.MAC-26-Script.pending.blend')
    b=safe(receipt.with_suffix('.pending'))
    assert not a.exists()and not b.exists()
    def revert(dst,part,checksum):
        base=prior(dst)
        assert not part.exists()and ed.digest(base)==checksum
        os.link(base,part)
        os.replace(part,dst)
        assert ed.digest(dst)==checksum
    files=line.authors()
    def check():
        validate(data)
        assert all(not q.is_missing for q in bpy.data.libraries)
        assert all(q.filepath.startswith('//')for q in bpy.data.libraries if not q.parent)
        assert line.TAG not in bpy.data.scenes[ed.title(code,5)]
        return {str(i):line.inspect(bpy.data.scenes[ed.title(code,i)]) for i in range(1,5)}
    if 'scriptLine'in data:
        s=data['scriptLine']
        assert s['parent']==ed.digest(prior(path)) and s['record']==ed.digest(prior(receipt))
        if mode=='restore':
            revert(path,a,s['parent'])
            revert(receipt,b,s['record'])
            print('Restored previous script and receipt',flush=True)
            return
        assert s['authors']==files
        bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
        assert check()==s['groups']
        print('Verified connected shoulder script',flush=True)
        return
    assert mode in ('trial','publish')
    for f in (path,receipt):
        if not prior(f).exists():os.link(f,prior(f))
        assert prior(f).samefile(f)
    bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
    # The nose transfer is byte-identical. Its parent atlas now carries
    # the racing line on two separate charts. Keep the new provenance.
    atlas=ed.read(ed.work/'checks'/'DrivePigments.json')['cars'][code]['file']
    assert atlas==ed.read(ed.CHECKS/'DrivePigments.json')['cars'][code]['file']
    old={r['plate']for k,v in data['tip']['groups'].items()if k!='5'for r in v['dye']}
    assert len(old)==1
    found=0
    for im in bpy.data.images:
        if im.library or im.get('Print SHA')!=data['tip']['transfer']:continue
        assert im['Substrate']in old
        im['Substrate']=atlas
        found+=1
    assert found
    for k,v in data['tip']['groups'].items():
        if k!='5':
            for row in v['dye']:row['plate']=atlas
    rows={}
    for i in range(1,5):
        scene=bpy.data.scenes[ed.title(code,i)]
        assert line.TAG not in scene
        rows[str(i)]=line.install(scene)
    assert all(rows['1']==t for t in rows.values())
    ed.show(bpy.data.scenes[ed.title(code,1)])
    try:
        for _ in range(3):
            ed.relative()
            ed.save_staged(a)
            bpy.ops.wm.open_mainfile(filepath=str(a),load_ui=False,use_scripts=False)
            if all(q.filepath.startswith('//')for q in bpy.data.libraries if not q.parent):break
        else:raise ValueError('Relative library')
        assert check()==rows
        assert ed.digest(path)==ed.digest(prior(path))==data['sha256']
        assert ed.digest(receipt)==ed.digest(prior(receipt))==incoming
        if mode=='trial':
            print('Reopened lettering trial',rows['1'],flush=True)
            return
        s=dict(parent=data['sha256'],record=incoming,authors=files,groups=rows,driver=ed.digest(Path(__file__)))
        result=dict(data,scriptLine=s,sha256=ed.digest(a))
        with b.open('x',encoding='utf8')as sink:
            json.dump(result,sink,indent=1,ensure_ascii=False,allow_nan=False)
        assert ed.read(b)==result
        os.replace(a,path)
        try:os.replace(b,receipt)
        except BaseException:
            revert(path,a,s['parent'])
            raise
        assert ed.digest(path)==ed.read(receipt)['sha256']
        print('Reopened after double-sided transfer',code,rows['1'],flush=True)
    finally:
        for tmp in (a,b):
            if safe(tmp).is_file():tmp.unlink()


if __name__=='__main__':
    mode,=ed.args[2:]
    script(mode)
