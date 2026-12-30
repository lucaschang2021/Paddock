"""Pair unmodified front-wing frames from the native test, offline only."""
from pathlib import Path
from io import BytesIO
import json,sys,os,hashlib
import numpy as np
from PIL import Image
from forebody_ios_gallery import index,get,digest,read,put

ROOT=Path(__file__).resolve().parents[2]
FLEET=('R26','MAC-26','A526')
# Keep all buttons and text outside the registered metal picture.
RECT=(0,553,1206,1190)


def differences(a,b,code):
    diff=abs(np.asarray(a,dtype='i2')-np.asarray(b,dtype='i2')).max(2)
    y,x=np.nonzero(diff>32)
    assert len(x)>140,(code,len(x))
    count=int((diff>32).sum())
    bounds=[int(z)for z in (x.min(),y.min(),x.max()+1,y.max()+1)]
    # Include the same camera framing in both exports. Leave fine
    # antialiasing changes alone and use side strips as stable witnesses.
    def count_box(rect):
        x,y,r,h=rect
        return int((diff[y:h,x:r]>32).sum())
    h=diff.shape[0]
    sides=[(0,0,84,h),(1122,0,1206,h)]
    controls=[count_box(r)for r in sides]
    print('Photo check',code,'sites',count,'bounds',bounds,'edges',controls,flush=True)
    return dict(total=count,bounds=bounds,control=controls,probes=sides,threshold=32)


def check(root,work,info):
    assert info['device']=='iPhone 17 Pro simulator'
    assert list(info['pairs'])==list(FLEET)
    for c,row in info['pairs'].items():
        path=work/'audit'/(c+'-Nose-Metal.webp')
        assembly=read(root/'Checks'/(c+'-PlanformDrive.json'))
        assert assembly['sha256']==row['model']==digest(ROOT/'Paddock/Resources/Track'/(c+'-Nose.fit'))
        assert assembly['net']==row['net']==read(root/'Checks'/(c+'-Planform.json'))['net']
        assert path.name==row['file'] and digest(path)==row['sha256']
        with Image.open(path) as ref:
            assert ref.size==(2412,RECT[3]-RECT[1]) and ref.format=='WEBP'
            ref.verify()


def run(root,work,number,commit,mode):
    assert work==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    assert root.name=='Forebody' and mode in ('probe','publish','verify')
    ledger=work/'checks/NativeNoses.json'
    assert not ledger.is_symlink()
    if mode=='verify':
        info=read(ledger)
        assert info['run']==number and info['commit']==commit
        check(root,work,info)
        print('Verified six native captures',number,commit[:9])
        return
    screens=work/'preview/Metal/screens'
    entries=index(screens)
    info=dict(run=number,commit=commit,manifest=digest(screens/'manifest.json'),
              device='iPhone 17 Pro simulator',rect=RECT,pairs={})
    saved=read(ledger) if ledger.exists() else None
    frames={}
    for c in FLEET:
        a,first=get(entries,c+'-Race-Nose')
        b,second=get(entries,c+'-Show-Nose')
        assert first!=second
        before,after=(x.crop(RECT) for x in (a,b))
        metrics=differences(before,after,c)
        width,height=before.size
        pixels=Image.new('RGB',(2*width,height))
        pixels.paste(before,(0,0));pixels.paste(after,(width,0))
        stream=BytesIO()
        pixels.save(stream,'WEBP',lossless=True,method=4)
        stream.seek(0)
        with Image.open(stream) as loaded:
            assert np.array_equal(np.asarray(loaded.convert('RGB')),np.asarray(pixels))
        design=read(root/'Checks'/(c+'-PlanformDrive.json'))
        assert design['sha256']==digest(ROOT/'Paddock/Resources/Track'/(c+'-Nose.fit'))
        path=work/'audit'/(c+'-Nose-Metal.webp')
        if path.exists():assert saved and digest(path)==saved['pairs'][c]['sha256']
        assert path.resolve()==path and not path.is_symlink()
        frames[path]=stream.getvalue()
        info['pairs'][c]=dict(file=path.name,width=width,height=height,model=design['sha256'],
                 net=design['net'],sha256=hashlib.sha256(frames[path]).hexdigest(),
                 first=first,second=second,metrics=metrics)
    if mode=='probe':return
    for sample in info['pairs'].values():
        m=sample['metrics']
        assert sum(m['control'])<max(72,m['total']*.095),(sample['file'],m)
    for path,frame in frames.items():put(path,frame)
    check(root,work,info)
    put(ledger,(json.dumps(info,indent=2)+'\n').encode('utf8'))
    run(root,work,number,commit,'verify')


if __name__=='__main__':
    assert __debug__
    run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),int(sys.argv[3]),sys.argv[4],sys.argv[5])
