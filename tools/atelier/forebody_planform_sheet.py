"""Record a complete, full-resolution A/B pair and remove its two work frames."""
import os,sys,json
from pathlib import Path
from hashlib import sha256
import numpy as np
from PIL import Image,ImageChops,ImageOps
from forebody_joint_plate import publish
def digest(p):return sha256(p.read_bytes()).hexdigest()


def receipt(base,data):
    assert base==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    assert data['code'] in ('A526','R26','MAC-26')
    tag=data['code']+'-Nose-'+data['label']
    assert Path(tag).name==tag and tag.isascii() and '..' not in tag
    frame=base/'profile'
    target=base/'audit'/(tag+'.webp')
    checks=base/'checks'/(tag+'.json')
    assert not target.is_symlink() and not checks.is_symlink()
    assert target.is_file()==checks.is_file()
    previous=None
    if checks.exists():
        old=json.loads(checks.read_bytes())
        previous=old['sha256']
        assert digest(target)==previous
        assert old['code']==data['code'] and old['label']==data['label']
        assert old['quality']=='draft' or data['quality']=='print'
    w,h=(data['pose'][field]for field in ('width','height'))
    imgs=[]
    cleanup={}
    for i,row in enumerate(data['frames']):
        assert i in (0,1)
        path=frame/('Nose-'+str(i)+'.png')
        note=path.with_suffix('.json')
        assert path.name==row['file'] and digest(path)==row['digest'] and digest(note)==row['note']
        info=json.loads(note.read_bytes())
        assert info['digest']==digest(path) and info['recipe']['pose']==data['pose']
        assert info['recipe']['source']==data['source'] and info['recipe']['variant']==i
        with Image.open(path)as src:
            assert src.size==(w,h) and src.format=='PNG'
            img=src.convert('RGB')
            a=np.asarray(img)
            assert a.std()>8 and a.max()>110
            imgs.append(img)
        cleanup.update({path:row['digest'],note:row['note']})
    assert len(imgs)==2
    diff=np.asarray(ImageChops.difference(*imgs)).max(axis=2)
    density=float((diff>20).mean())
    assert density>.00012,(tag,density)
    data.update(difference=density,layout=[2*w,h])
    sheet=Image.new('RGB',(w*2,h))
    for i,s in enumerate(imgs):sheet.paste(s,(w*i,0))
    pending=checks.with_suffix('.pending')
    assert not pending.exists() and not pending.is_symlink()
    data['sha256']=publish(target,sheet,expected=previous)
    with pending.open('x',encoding='utf8')as handle:
        json.dump(data,handle,allow_nan=False,indent=1)
    assert json.loads(pending.read_bytes())==data
    pending.replace(checks)
    assert digest(target)==data['sha256']
    for p,sig in cleanup.items():
        assert p.resolve()==p and p.parent==frame and digest(p)==sig
        p.unlink()
    print('Cleared two frames',tag,round(100*density,3),flush=True)


if __name__=='__main__':
    assert __debug__
    receipt(Path(sys.argv[1]).resolve(),json.load(sys.stdin))
