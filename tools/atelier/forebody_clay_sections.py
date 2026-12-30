"""Make transient clay stencils at the signed density of each parent's skin."""
from dataclasses import replace
from pathlib import Path
import sys,os,json
from forebody_photograph import setup,mounted
from forebody_caps import get,white_packet,revised,digest
from forebody_checks import static_pairs,travel
from forebody_front_package import fingerprint
from forebody_step_join import save


def denser(piece,factor):
    q,n,m=piece.data
    return replace(piece,data=(q,int(n*factor),int(m*factor)))


def bake(root,work,code):
    meta=get(root/'Checks'/(code+'-Cap.json'))
    assert meta['code']==code
    c,before=mounted(code)
    prev=root/'Checks'/(code+'-Sampling.json')
    factor=1.
    if prev.is_file():
        base=get(prev)
        assert base['source']==meta['source'][code+'-Front.step']
        factor=base['rows']['0']['scale']
    if 'survey' in meta['plan']:
        from forebody_intakes import revise
        after=revise(code,before,meta['plan'])
    else:
        after,i=revised(code,before,meta['plan']['moves'])
        assert i==0
    job,=meta['step']['items']
    assert fingerprint(before[0].data[0])==job['baseline']
    assert fingerprint(after[0].data[0])==job['net']
    before[0]=denser(before[0],factor)
    stock=after[0]
    goal=meta['checks']
    out=work/'profile'/(code+'-cap-white.npz')
    stamp=work/'checks'/(code+'-Clay-sample.json')
    assert not out.is_symlink() and not stamp.is_symlink()
    if (root/(code+'-Surface.blend')).exists():
        raise FileExistsError('Studio already built')
    for k in dict.fromkeys([factor,1.]):
        after[0]=denser(stock,k)
        if k!=1.:
            pairs,count=static_pairs(c,after,[0])
            if sorted(pairs)!=goal['contacts']:continue
            if travel(c,after)!=goal['travel']:continue
        try:white_packet(c,before,after,0,out)
        except (ValueError,AssertionError,ArithmeticError):
            if k==1.:raise
            continue
        save(stamp,dict(code=code,fromScale=factor,scale=k,net=job['net'],packet=digest(out),
                        travel=goal['travel']['poses'],script=digest(Path(__file__))))
        print('Matched',code,factor,k,flush=True)
        return
    raise ValueError('No matching skin sampling for '+code)


if __name__=='__main__':
    root,work=map(Path,sys.argv[1:3])
    assert __debug__ and root.name=='Forebody' and work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    setup(root)
    for code in sys.argv[3:]:bake(root,work,code)
