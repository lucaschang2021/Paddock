"""One removable centre cover. Measure the halo outline with the locked
side camera and a local edge trace in the original, uncropped transfer.
These are fit residuals, not an independent validation or a mm tolerance.
"""
import sys
from pathlib import Path
import forebody_under as under
from forebody_brow_fit import (BOW,POST,LIP,TOOL,KIT,CARS,
                                read,save,check,build,mounted,reimport,export,digest,spacing,fingerprint)
from forebody_brow_fit import verify as verify_brow
from dataclasses import replace
import numpy as np
from track_root_check import SIDES,lens,HALO,RAIL,bounds,REFERENCE,reading
from geometry import sample
from forebody_brow import apply_to
from forebody_under import NAME
START={'W17':6,'SF-26':4,'MCL40':-2,'RB22':1,'AMR26':-3,'A526':-1,'FW48':-1,
       'VCARB-03':-1,'VF-26':-1,'R26':-3,'MAC-26':4}


def observe(c,initial,edited,cover,ref):
    from PIL import Image
    from hashlib import sha256
    code=c.code.replace(' ','-')
    s=SIDES[c.id]
    uv,d,*_=lens(c,s)
    x,y=s['points'][7]
    y+=(s['row']-1)*s['frame'][1]
    image=ref/('test-%d.jpg'%s['plate'])
    cols=START[code]+np.arange(7)
    with Image.open(image)as f:
        assert f.width==s['frame'][0]
        lo=16 if code=='W17' else 13
        box=(x+int(cols[0]),y+lo,x+int(cols[-1])+1,y+23)
        trace=np.asarray(f.crop(box).convert('L'),float)
    # Dark edge to lighter background, sampling the window below the rail.
    vertical=np.diff(trace,axis=0)
    peaks=np.argmax(vertical,axis=0)
    strength=vertical.max(0)
    assert strength.min()>=40.
    idx=np.arange(len(vertical))[:,None]
    weights=np.clip(vertical,0.,None)*(abs(idx-peaks)<=1)
    expected=np.round(lo+.5+np.sum(idx*weights,axis=0)/np.sum(weights,axis=0),3)
    assert np.ptp(expected)<2.2
    refx=REFERENCE['bowX']
    guide=REFERENCE['cars'][code]['edge']
    def stats(part):
        bundle=[sample(p)[0]@uv.T+d-s['points'][7]for p in part if p.name in HALO|{RAIL,NAME}]
        edges=[bounds(bundle,np.array(q))[i]for i,q in enumerate(refx)]
        bottom=bounds(bundle,cols)[1]
        return dict(halo=reading(np.concatenate(edges),sum(guide,[])),housing=reading(bottom,expected))
    return dict(before=stats(initial),arch=stats(edited),after=stats(edited+[cover]),
                file=image.name,row=s['row'],sha256=sha256(image.read_bytes()).hexdigest(),
                roi=list(box),lower=expected.tolist(),contrast=strength.tolist())

CASE=dict(study='Under-rail detail',modules={0:'Centre housing'})
IMAGES={'test-1.jpg':'5263f2d7c12a2e7e911727f67e7069e113230b958c24fb91105915cfaee2ef09',
        'test-2.jpg':'177938c739288adfb9824caffacf376b45332df2e0db9e02b68be0fef0f2528d'}


def writers():
    return {p.name:digest(p)for p in
            (Path(__file__),Path(under.__file__),Path(__file__).with_name('bahrain.json'),
             Path(__file__).with_name('forebody_points.json'),Path(__file__).with_name('track_root_check.py'))}


def links(root,code,tools=None):
    result={}
    for suffix,layer in (('Mount',KIT),('Brow',TOOL)):
        receipt=root/'Checks'/(code+'-'+suffix+'.json')
        row=read(receipt)
        if suffix=='Brow':verify_brow(row,code,root)
        step=root/(code+'-'+suffix+'.step')
        assert row['code']==code and row['file']==step.name and row['sha256']==digest(step)
        result[step.name]=row['sha256']
        result['Checks/'+receipt.name]=digest(receipt)
        if tools is not None:
            solids=reimport(step,CARS[code],row['items'],**layer)
            for o in row['items']:
                if o['part']in (BOW,POST,LIP):tools[o['part']]=solids[o['local']]
    return result


def interference(solid,objects):
    from forebody_arch import overlap
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    def intersect(a,b):
        return overlap(BRepBuilderAPI_Copy(a).Shape(),BRepBuilderAPI_Copy(b).Shape())
    result={tag:[intersect(solid,other),intersect(other,solid)]for tag,other in objects.items()}
    assert len(result)==3 and max(max(v)for v in result.values())<.001
    return result


def verify(d,code,root):
    assert d['code']==code and d['authors']==writers()
    assert d['file']==code+'-Under.step'and d['sha256']==digest(root/d['file'])
    assert links(root,code)==d['sources']
    q,=d['items']
    assert q['part']==NAME and q['group']==6 and q['material']==0
    assert q['id']==q['local']+683 and not q['replace']and len(q['net'])==64
    assert 6000.<q['volume']<45000. and q['reopenVolumeDelta']<.002
    assert .35<d['seat'][POST]<.8 and min(d['seat'][LIP],d['seat'][BOW])>.4
    assert len(d['overlap'])==3 and max(max(v)for v in d['overlap'].values())<.001
    score(d['evidence'])


def score(m):
    assert IMAGES[m['file']]==m['sha256'] and len(m['lower'])==7 and min(m['contrast'])>=40.
    before=m['before']
    after=m['after']
    assert after['housing']['meanPx']<min(.25,before['housing']['meanPx'])
    assert max(map(abs,after['housing']['deltaPx']))<.83
    assert after['halo']['readings']==before['halo']['readings']>=19
    assert after['halo']['meanPx']<.52
    for block in (before,after):
        errors=block['halo']['deltaPx']+block['housing']['deltaPx']
        block['combinedMeanPx']=round(float(np.mean(np.abs(errors))),5)
    assert after['combinedMeanPx']<before['combinedMeanPx']


def issue(root,ref,code,trial=False):
    asset=root/(code+'-Under.step')
    stamp=root/'Checks'/(asset.stem+'.json')
    temp=asset.with_suffix('.pending.step')
    assert root.name=='Forebody'and all(q.resolve()==q and not q.is_symlink()for q in (temp,stamp,asset))
    if stamp.exists()or asset.exists():
        old=read(stamp)
        verify(old,code,root)
        return old
    assert not temp.exists()
    tools={}
    authors=writers()
    src=links(root,code,tools)
    c,initial=mounted(code)
    fitted=apply_to(code,initial)
    beam,post=[next(p for p in fitted if p.name==k)for k in (BOW,POST)]
    cover=under.make(code,beam,post)
    evaluation=observe(c,initial,fitted,replace(cover,data=(cover.data[0],12,4)),ref)
    score(evaluation)
    j=len(initial)+{'AMR26':14,'R26':17}.get(code,16)
    shell=build(cover,0.)
    check(shell)
    packet=dict(work={j:shell},parts={j:cover},modes={j:(0,0)},original=j)
    try:
        entries=export(temp,c,packet,**CASE)
        solid=reimport(temp,c,entries,**CASE)[j]
        check(solid)
        entries[0]['net']=fingerprint(cover.data[0])
        gaps={name:round(spacing(solid,obj),6)for name,obj in tools.items()}
        result=dict(code=code,file=asset.name,sha256=digest(temp),sources=src,authors=authors,
                    items=entries,seat=gaps,evidence=evaluation,overlap=interference(solid,tools))
        assert .35<gaps[POST]<.8 and min(gaps[BOW],gaps[LIP])>.4,(code,gaps)
        assert writers()==authors and links(root,code)==src
        if not trial:
            assert not stamp.exists() and not asset.exists()
            temp.rename(asset)
            try:
                verify(result,code,root)
                save(stamp,result)
            except BaseException:
                if not stamp.exists()and digest(asset)==result['sha256']:asset.rename(temp)
                raise
        return result
    finally:
        if temp.is_file()and temp.resolve().parent==root and not temp.is_symlink():temp.unlink()


if __name__=='__main__':
    assert __debug__
    for key in sys.argv[3:]:
        if key=='--trial':continue
        doc=issue(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),key,'--trial'in sys.argv)
        print('Cover',key,doc['seat'][POST],doc['evidence']['after']['housing']['meanPx'],flush=True)
