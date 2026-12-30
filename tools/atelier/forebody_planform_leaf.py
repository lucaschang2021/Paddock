"""Archive one additional coating view, never a second mesh or a copy of the baseline."""
from pathlib import Path
from PIL import Image,ImageChops
import numpy as np
import os,sys,json
from forebody_joint_plate import publish
from forebody_planform_sheet import digest


def put(work,data):
    assert work==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    c,k=data['code'],data['key']
    assert c in ('MAC-26','R26','A526') and k in ('1','2','5','6','Side','Shoulder')
    f=work/'profile/Nose-Film.png'
    name=c+'-Film-'+k
    target=work/'audit'/(name+'.webp')
    stamp=work/'checks'/(name+'.json')
    temp=stamp.with_suffix('.pending')
    for p in (f,target,stamp,temp):assert not p.is_symlink() and p.resolve()==p
    read=lambda t:json.loads(t.read_bytes())
    assert not temp.exists() and digest(f)==data['frame']
    size=tuple(data['pose'][a]for a in ('width','height'))
    with Image.open(f)as raw:
        assert raw.size==size and raw.format=='PNG'
        im=raw.convert('RGB')
        assert np.array(im).std()>8
    if data['mode']=='print':
        pair=work/'audit'/(c+'-Nose-'+k+'.webp')
        report=read(work/'checks'/(c+'-Nose-'+k+'.json'))
        assert report['sha256']==digest(pair) and report['pose']==data['pose']
        data['reference']=report['sha256']
        with Image.open(pair)as raw:
            assert raw.size==(size[0]*2,size[1])
            ref=raw.crop((size[0],0,size[0]*2,size[1])).convert('RGB')
            diff=np.asarray(ImageChops.difference(im,ref)).max(2)
            data['changed']=int((diff>40).sum())
            assert data['changed']>100
    assert stamp.exists()==target.exists()
    prior=None
    if stamp.exists():
        old=read(stamp)
        prior=old['sha256']
        assert old['mode']=='draft' and old['code']==c and old['key']==k and prior==digest(target)
    data['sha256']=publish(target,im,expected=prior)
    with temp.open('x',encoding='utf8')as stream:
        json.dump(data,stream,indent=1,allow_nan=False)
    assert read(temp)==data and digest(target)==data['sha256']
    temp.replace(stamp)
    assert digest(f)==data['frame']
    f.unlink()


if __name__=='__main__':
    put(Path(sys.argv[1]).resolve(),json.load(sys.stdin))
