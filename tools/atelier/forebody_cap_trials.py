"""Constrained frontal-section comparison. No CAD, scene, or photo writes.

Use real, simultaneously visible edges for depth. Hold alternating stations
out and measure them again after a bounded fit. Recheck the actual spline,
not the linearized estimate. The return lip and both lands stay fixed.
"""
from pathlib import Path
import os,sys,json
from argparse import ArgumentParser
from hashlib import sha256
from dataclasses import replace
from contextlib import redirect_stdout
import io
import numpy as np
from scipy.optimize import lsq_linear
from forebody_photograph import rounded,mounted,setup,cap

# External station indices only. The first seven rows of a returned
# aperture are internal, never part of the fit. Limits are on displacements
# of spline poles, not measured dimensions.
WINDOWS={
 'A526':([1,2,3],[1,2,3],[1.4,5.,6.,1.,2.,4.5]),
 'W17':([8,9,10,11],[8,9,10],[1.6,3.,5.,4.,1.6,3.,3.]),
 'RB22':([1,2,3],[1,2],[1.5,4.,4.,1.,2.]),
 'MCL40':([8,9,10,11],[8,9],[1.5,5.,5.,3.,1.,2.]),
 'AMR26':([8,9,10,11],[8,9,10],[2.,6.,8.,4.,1.5,5.,6.]),
 'FW48':([1,2,3,4],[1,2],[1.8,6.,6.,5.,1.25,2.75]),
 'VF-26':([1,2,3,4],[1,2,3],[1.6,6.,6.,5.,1.25,3.5,5.]),
 'MAC-26':([1,2,3,4],[1,2],[2.,6.,6.,5.,1.25,2.5]),
 'R26':([8,9,10],[8,9],[1.5,4.,5.,1.,2.]),
}
def displace(body,code,deltas):
    from forebody_mould import cubic_station
    controls=body.data[0].copy()
    top,bottom,limit=WINDOWS[code]
    assert len(deltas)==len(top)+len(bottom)==len(limit)
    assert (abs(np.array(deltas))<=np.array(limit)+.001).all()
    for n,(i,a) in enumerate(zip(top+bottom,deltas)):
        y=controls[i,:,1]
        w=np.maximum((y-y[0])*(1. if n<len(top) else -1.),0.)
        y+=a*w/cubic_station(w).max()
    old=body.data[0]
    assert np.array_equal(controls[:,:,[0,2]],old[:,:,[0,2]])
    assert np.array_equal(controls[:,::16,:],old[:,::16,:])
    assert np.array_equal(controls[:min(top)],old[:min(top)])
    assert np.array_equal(controls[max(top)+1:],old[max(top)+1:])
    return replace(body,data=(controls,*body.data[1:]))

def alpine_views(c):
    """The two cameras see both edges ahead of the forwardmost pylon.
    Use local tip distance. No correction of the photographed vertical axis."""
    import alpine_probe as a
    case=json.loads((a.SRC/'alternate_views.json').read_bytes())['A526']
    alt=next(r for r in json.loads((a.SRC/'support_views.json').read_bytes()) if r['id']==c.id)
    pose=a.solve(c,case)[0]
    low,high=a.profiles()
    frames=[('gp-alpine-7.webp',pose,3200/512,low),('bahrain-17-alpine.webp',alt['lens'],2700/830,high)]
    from forebody_checks import part_mesh
    pylons=np.vstack([part_mesh(p)[0][:,:3]for p in mounted('A526')[1] if p.name=='Nose pylon'])
    def scan(p):
        v=cap(p)
        out={}
        for key,lens,scale,(deltas,photo,_) in frames:
            xy=a.project(lens,v.reshape(-1,3)).reshape(*v.shape[:2],2)*scale
            xs=xy[:,:,0].max()-deltas
            gap=xs.min()-a.project(lens,pylons)[:,0].max()*scale
            assert gap>0.,(key,gap)
            target=a.bounds([xy],xs)
            out[key]=(np.ptp(target,axis=0)-photo,np.array([]))
        err=np.array(a.lip(c,a.SIDE,p.data[0])['outlinePx'])-a.EDGE[c.id]
        out['profile']=(err[1,:3]-err[0,:3],err[0])
        return out
    return scan

def cameras(c,code):
    if code=='A526':return alpine_views(c)
    import tip_sweep as s, nose_grid_b as b
    if code in s.l.SIDES:
        obs=(s.t.observation(c,code,False)if code in s.t.CODES else s.shots(c,code))
        def scan(p):
            raw=s.t.evaluate(s.t.panel(p),obs)
            return {k:(v.get('nominal',np.array([])),v['upperResidual'])
                    for k,v in raw.items()}
        return scan
    aux={}
    for id,name,x,xx,px in b.places:
        if id!=code:continue
        theta=None if name=='test-2.jpg' else (b.launch()if name=='test-3.jpg'else b.camera(code,name))[0]
        ray,sg=b.projection(c,theta)
        y=b.observe(code,name,xx,b.raw_columns(code,name,xx))
        aux[name]=(ray,sg,sg*(xx+.5-x),y,np.isfinite(y).all(axis=1),8 if name=='test-3.jpg'else 3)
    def scan(p):
        shell=cap(p)
        result={}
        for key,(ray,sg,d,y,good,n)in aux.items():
            _,q=b.edges(shell,ray,sg,d)
            e=q[:,:2]-y
            result[key]=(e[good,1]-e[good,0],e[good,0]-e[:n,1].mean())
        return result
    return scan

def compare(code):
    from forebody_checks import skin
    from track_root_check import REFERENCE,survey
    from tip_sweep import states
    c,ps=mounted(code)
    target=skin(ps)
    scan=cameras(c,code)
    def sample(q):
        values=scan(q)
        result={}
        for key,(d,h)in values.items():
            if len(d):result[key]=np.asarray(d,float)
        return result
    old=sample(target)
    limit=np.array(WINDOWS[code][2])
    assert len(old)>0
    def pred(v):return displace(target,code,v)
    def training(rows):
        return np.concatenate([np.array(d)[::2]/(max(.55,np.abs(old[k][::2]).mean())*np.sqrt(len(d[::2])))
                               for k,d in rows.items()])
    def score(rows):return {k:[np.abs(d).mean(),np.abs(d[1::2]).mean(),np.abs(d).max()]for k,d in rows.items()}
    basis=np.eye(len(limit))*.45
    b=training(old)
    a=np.stack([(training(sample(pred(d)))-training(sample(pred(-d))))/.9 for d in basis],axis=1)
    r0=score(old)
    s0=states(target.data[0])
    df0=survey(c,ps,REFERENCE['cars'][code])['upper']['meanPx']
    i=next(i for i,p in enumerate(ps)if p is target)
    result={'before':{k:rounded(t)for k,t in r0.items()},'reflection':rounded(s0),'upper':df0,
            'source':sha256(target.data[0].tobytes()).hexdigest(),'trials':[]}
    vals=[]
    for smooth in (.075,.235,.55):
        # Recheck a fitted displacement and gradual blends towards stock.
        aa=np.vstack((a,np.diag(np.sqrt(smooth)/limit)))
        vv=lsq_linear(aa,np.r_[-b,np.zeros(len(limit))],bounds=(-limit,limit)).x
        vals+=[(vv*t).round(2) for t in (1.,.75,.5)]
    if code=='MAC-26':vals+=[np.array([0.,n,3.,0.,0.,0.]) for n in (1.,2.,4.,5.)]
    if code=='RB22':vals+=[np.array([0.,n,0.,0.,0.]) for n in (.5,1.,1.5,2.)]
    for d in vals:
        q=pred(d)
        new=sample(q)
        r=score(new)
        g=states(q.data[0])
        ps1=ps.copy();ps1[i]=q
        df=survey(c,ps1,REFERENCE['cars'][code])['upper']['meanPx']
        merit=float(np.mean([np.mean(np.array(r[k][:2])/np.array(r0[k][:2])) for k in r]))
        accepted=all(r[k][0]<r0[k][0]and r[k][1]<=r0[k][1]+.05 for k in r)
        trial=dict(change=rounded(d),views={k:rounded(v)for k,v in r.items()},
                   grade=rounded(merit),screen=bool(accepted and min(g[-2:])>0. and df<df0+.1),
                   upper=df,reflection=rounded(g))
        result['trials'].append(trial)
    result['trials'].sort(key=lambda x:(not x['screen'],x['grade']))
    return result


if __name__=='__main__':
    ap=ArgumentParser()
    ap.add_argument('root',type=Path)
    ap.add_argument('study',type=Path)
    ap.add_argument('codes',nargs='+')
    args=ap.parse_args()
    setup(args.root)
    memo=args.study/'CapTrials.json'
    h=sha256(Path(__file__).read_bytes()).hexdigest()
    assert not memo.is_symlink()
    data=json.loads(memo.read_bytes()) if memo.exists()else {}
    if data.get('method')!=h:data={'method':h}
    for code in args.codes:
        print('Measuring',code,flush=True)
        with redirect_stdout(io.StringIO()):res=compare(code)
        first=res['trials'][0]
        print('Assessed',code,first['screen'],first['grade'],first['change'],flush=True)
        data[code]=res
        tmp=memo.with_suffix('.pending')
        assert not tmp.is_symlink()
        tmp.write_text(json.dumps(data,indent=1,allow_nan=False),encoding='utf8')
        tmp.replace(memo)
