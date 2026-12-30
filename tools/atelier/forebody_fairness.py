"""Test the same candidates against joints, fairness and held-back data.

The per-camera fit uses alternating columns only. Additional control
motions only restore the original reflection flow and the parent panel.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import io,json
from contextlib import redirect_stdout
import numpy as np
from scipy.optimize import minimize
from forebody_photograph import setup,mounted,rounded
from forebody_cap_trials import displace,cameras,WINDOWS

def search(code):
    from forebody_checks import skin
    from track_root_check import REFERENCE,survey
    from tip_sweep import states
    from tip_pair_study import exterior
    from geometry import periodic
    c,ps=mounted(code)
    p=skin(ps)
    index=next(i for i,t in enumerate(ps)if t is p)
    view=cameras(c,code)
    limit=np.array(WINDOWS[code][2])
    parent=p.data[0]
    ends=np.arange(710.,1201.,30.)
    ref=exterior(parent,ends)[0]
    def change(d):return displace(p,code,d)
    def active(j):
        a=exterior(change(np.eye(len(limit))[j]).data[0],ends)[0]
        return np.abs(a-ref).max()<=.00001
    limit*=np.array([active(i) for i in range(len(limit))])
    act=np.flatnonzero(limit)
    def sample(q):
        pp=ps.copy();pp[index]=q
        surveys=survey(c,pp,REFERENCE['cars'][code])
        return {**{k:d for k,(d,h)in view(q).items()if len(d)},
                'upper':np.asarray(surveys['upper']['deltaPx'])}
    begin=sample(p)
    keys=list(begin)
    def metrics(y):
        return {k:np.array([np.mean(np.abs(d)),np.mean(np.abs(d[1::2])),
                              np.amax(np.abs(d))]) for k,d in y.items()}
    old=metrics(begin)
    origin=states(parent)
    net=lambda small:np.bincount(act,weights=small,minlength=len(limit))
    def trained(v):
        return np.concatenate([a if k=='upper'else a[::2] for k,a in v.items()])
    scales=np.array([1. if k=='upper' else max(.22,np.abs(v[::2]).mean()) for k,v in begin.items()])
    n=np.array([len(v) if k=='upper'else len(v[::2])for k,v in begin.items()])
    m=len(act)
    diff=np.eye(m)*.25
    band=limit[act]
    def linear(i):
        q=change(net(i))
        g=states(q.data[0])
        return trained(sample(q)),g[:4]
    base=trained(begin)
    jac=[];reg=[]
    for delta in diff:
        a,b=linear(delta);u,v=linear(-delta)
        jac.append((a-u)*2.);reg.append((b-v)*2.)
    jac,reg=np.stack(jac,axis=1),np.stack(reg,axis=1)
    fixed=np.maximum(np.abs(origin[:4])*.025,.13)
    probes=[]
    for strength in (.04,.18,.55):
        for crown,weight in ((.75,0.),(4.,.17),(1.,.38),(3.,1.5),(1.5,4.)):
            factor=np.ones(len(keys));factor[-1]=crown
            a=np.repeat(factor/n/scales,n)
            def loss(d):
                e=base+jac@d
                # Pseudo-Huber robust fit. Penalize excessive bends.
                folded=np.maximum(reg@d,0.)/fixed
                return float(a@np.hypot(.16,e)+strength*np.sum((d/band)**2)
                             +weight*(folded@folded))
            result=minimize(loss,np.zeros(m),method='L-BFGS-B',
                            bounds=[(-q,q)for q in band],options={'maxiter':90})
            v=net(result.x)
            for blend in (.4,.7,1.):
                probes.append(tuple(np.round(blend*v,2)))
    # Preserve the pillar lands when the underside reaches a shoe.
    tops=len(WINDOWS[code][0])
    for d in probes[2::6]:
        probes.append(d[:tops]+(0.,)*(len(d)-tops))
        probes.append((0.,)*tops+d[tops:])
    ds=np.array([5.,15.,30.,60.,90.,110.,155.,240.,320.,450.,600.,710.])
    shape=periodic(32,5)[0]
    def thickness(v):return np.ptp((shape@exterior(v,ds)[0])[:,:,1],axis=1)
    thick0=thickness(parent)
    best=[]
    for d in dict.fromkeys(probes):
        q=change(d)
        measures=metrics(sample(q))
        if any(measures[k][0]>=old[k][0]or measures[k][1]>old[k][1]+.001 for k in keys[:-1]):continue
        if measures['upper'][0]>old['upper'][0]+.046:continue
        stats=states(q.data[0])
        if min(stats[-2:])<.08:continue
        more=stats[:5]-origin[:5]
        if more[4]>25 or more[:4].max()>.38:continue
        if abs(exterior(q.data[0],ends)[0]-ref).max()>.00002:continue
        delta=thickness(q.data[0])-thick0
        if delta[ds>=110.].min()<-1.5:continue
        score=np.mean([measures[k][0]/old[k][0]for k in keys[:-1]])
        quality=score+max(.0,more[:4].max())*.34+max(0,more[4])*.004+max(.0,measures['upper'][0]-old['upper'][0])*1.7
        best.append(dict(score=rounded(score),quality=rounded(quality),change=d,
                    flow=rounded(more),thickness=rounded(delta),
                    views={k:rounded(v)for k,v in measures.items()}))
    best.sort(key=lambda r:r['quality'])
    return dict(source=sha256(parent.tobytes()).hexdigest(),attempted=len(set(probes)),limits=limit.tolist(),
                baseline={k:rounded(v)for k,v in old.items()},reflection=rounded(origin),ds=ds.tolist(),
                thickness=rounded(thick0),accepted=len(best),best=best[:6])

if __name__=='__main__':
    a=ArgumentParser()
    a.add_argument('root',type=Path)
    a.add_argument('study',type=Path)
    a.add_argument('codes',nargs='+')
    opts=a.parse_args()
    setup(opts.root)
    memo=opts.study/'Fairness.json'
    assert not memo.is_symlink()
    h=sha256(Path(__file__).read_bytes()).hexdigest()
    data=json.loads(memo.read_bytes()) if memo.exists()else {}
    if data.get('method')!=h:data={'method':h}
    for code in opts.codes:
        print('Measuring',code,flush=True)
        with redirect_stdout(io.StringIO()):res=search(code)
        print('Selected',code,res['accepted'],next((x['change']for x in res['best']),None),flush=True)
        data[code]=res
        tmp=memo.with_suffix('.pending')
        assert not tmp.is_symlink()
        tmp.write_text(json.dumps(data,allow_nan=False,indent=1),encoding='utf8')
        tmp.replace(memo)
