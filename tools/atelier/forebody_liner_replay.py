"""Re-certify unchanged liners against a revised surface tessellator.

Two generators, one set of signed inputs. Compare every vertex, every
index, each custom loop normal and all print UVs byte for byte. Rebind
only the receipt if everything is identical. Never resave a scene here.
"""
from hashlib import sha256
from pathlib import Path
import os,sys,json,runpy
from forebody_liner_packet import packet,CARS,read,digest


FIRST='d88cad78b232337e74892543be01d80b0930569eee93cd4d0a0459f425d2b869'
SCRIPT='forebody_liner_packet.py'
SOURCE=Path(__file__).resolve().parent


def signatures(arrays):
    return {k:[str(v.dtype),list(v.shape),sha256(v.tobytes()).hexdigest()]
            for k,v in arrays.items() if k!='manifest'}


def renew(folder,work,code):
    assert folder.name=='Forebody' and work.name=='paddock_atelier'
    assert code in CARS and code!='R26'
    stamp=folder/'Checks'/(code+'-Surface.json')
    save=work/'prev'/'profile'/(code+'-Trim.json')
    source=work/'shared'/'v1_baseline'/SCRIPT
    author=SOURCE/SCRIPT
    assert digest(source)==FIRST and digest(author)!=FIRST
    tmp=stamp.with_suffix('.recertify')
    for p in (stamp,save,source,tmp,author):
        assert not p.is_symlink() and p.resolve()==p
    assert not tmp.exists()
    before=digest(stamp)
    data=read(stamp)
    assert data['code']==code and data['file']==code+'-Surface.blend'
    scene=folder/data['file']
    assert digest(scene)==data['sha256']
    part=data['trim']
    if part['authors'][SCRIPT]==digest(author):
        assert part['plan']['script']==digest(author)
        assert part['replay']['previous']==digest(save)
        print('Current',code,flush=True)
        return
    assert part['authors'][SCRIPT]==part['plan']['script']==FIRST
    for name,h in part['authors'].items():
        assert Path(name).name==name
        if name!=SCRIPT:assert digest(SOURCE/name)==h,name
    original=runpy.run_path(str(source),run_name='prior_liner_release')
    prior,a=original['packet'](folder,code)
    prior=json.loads(a['manifest'].tobytes())
    assert prior==part['plan']
    ref=signatures(a)
    del a
    current,b=packet(folder,code)
    current=json.loads(b['manifest'].tobytes())
    assert len(ref)>=18 and ref==signatures(b),code
    assert current==dict(prior,script=digest(author))
    if not save.exists():
        os.link(stamp,save)
    assert digest(save)==before and digest(stamp)==before
    part['authors'][SCRIPT]=current['script']
    part['plan']=current
    part['replay']=dict(previous=before,source=FIRST,channels=ref,tool=digest(Path(__file__)))
    try:
        with tmp.open('x',encoding='utf8') as out:
            json.dump(data,out,ensure_ascii=False,indent=1,allow_nan=False)
        assert data==read(tmp) and digest(scene)==data['sha256'] and digest(stamp)==before
        assert digest(author)==current['script']
        os.replace(tmp,stamp)
    finally:
        if tmp.is_file() and not tmp.is_symlink() and tmp.parent==folder/'Checks':tmp.unlink()
    print('Identical',code,len(ref),'arrays',data['sha256'][:12],flush=True)


if __name__=='__main__':
    assert __debug__
    folder,work=map(lambda s:Path(s).resolve(),sys.argv[1:3])
    for key in sys.argv[3:]:
        renew(folder,work,key)
