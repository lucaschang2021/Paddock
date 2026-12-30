"""Read-only survey in native camera pixels of the fitted exhibition cars.

Separate true paired silhouette columns from one-sided visible edges. Do
not convert an oblique chord in pixels into a physical vertical dimension.
The source mark sets are signed off independently of any trial surface.
"""
from argparse import ArgumentParser
from pathlib import Path
from hashlib import sha256
from contextlib import redirect_stdout
import sys,os,json,io
import numpy as np
from PIL import Image

def setup(root):
    sys.path.insert(0,str(root/'Source'))
    import tip_sweep, nose_grid_b, alpine_probe
    # nose_grid_b also supports surveying the early unfitted grid.
    os.environ.update(ATELIER_FOREBODY='equipped',ATELIER_SECTION_PASS='fitted',
                      ATELIER_RETURN='fitted')

def rounded(v):
    x=np.asarray(v,float)
    if x.ndim:return [rounded(t)for t in x]
    return round(float(x),4) if np.isfinite(x) else None

def measure(error):
    q=np.asarray(error,float)
    q=q[np.isfinite(q)]
    if q.size==0:return None
    return dict(n=len(q),mae=rounded(abs(q).mean()),bias=rounded(q.mean()),delta=rounded(q))

def mounted(code):
    from forebody_front_package import CARS,use,revision,specific
    c=CARS[code]
    from forebody_correction import setting
    with setting('fitted'), use('equipped'):
        return c,revision(c,specific(c))

def native(c,code,part):
    import tip_sweep as s
    if code not in s.l.SIDES:return {}
    obs=(s.t.observation(c,code,False) if code in s.t.CODES else s.shots(c,code))
    rays=s.t.evaluate(s.t.panel(part),obs)
    return {k:dict(crest=measure(r['upperResidual']),thickness=measure(r.get('nominal',[])),
                   x=rounded(r.get('columns',[])),registrationX=rounded(r['xBias']))
                   for k,r in rays.items()}

def cap(part):
    from geometry import periodic,axial
    net=part.data[0]
    a=axial(len(net),36)[0]
    a=a[a@net[:,0,0]<net[:,0,0].min()+430.]
    return periodic(32,4)[0]@(a@net.reshape(len(net),-1)).reshape(len(a),32,3)

def oblique(c,code,v):
    import nose_grid_b as b
    result={}
    for key,name,front,xx,tol in b.places:
        if code!=key:continue
        theta=None if name=='test-2.jpg' else (b.launch()if name=='test-3.jpg'else b.camera(code,name))[0]
        uv,sign=b.projection(c,theta)
        px=sign*(xx+.5-front)
        tip,z=b.edges(v,uv,sign,px)
        photo=b.observe(code,name,xx,b.raw_columns(code,name,xx))
        n=8 if name=='test-3.jpg'else 3
        gap=(sign*uv(b.mount(c))[:,0]).min()-tip-px[np.isfinite(photo[:,1])].max()
        assert gap>0,(code,name,'pylon',gap)
        reg=(z[:n,1]-photo[:n,1]).mean()
        good=np.isfinite(photo).all(axis=1)
        err=z[:,:2]-photo
        result[name]=dict(crest=measure(err[:,0]-reg),lower=measure(err[:,1]-reg),
             thickness=measure(err[:,1]-err[:,0]),x=rounded(xx[good]),registrationY=rounded(reg),
             clearance=rounded(gap),tolerance=tol,section=rounded(z[good,2:]))
    for key,name,cx,cy,offsets,start,end in b.front_views:
        if code!=key:continue
        if name==b.alternate[code]['file']:pose=b.camera(code,name)[0]
        else:
            pose=np.array(b.oblique[c.id],float)
            pose[4:]*=3200/768
        uv,sign=b.projection(c,pose)
        q=b.frames(c,b.nose_rows(c,b.PROFILES[c.id]))[0]
        z=(q[:,1].min()+q[:,1].max())*.5+b.TIP_PORTS[c.id][3]
        o=uv(np.array([[q[0,0],z,0.]]))[0]
        x=sign*(o[0]+np.array(offsets))-(sign*uv(v.reshape(-1,3))[:,0]).min()
        _,h=b.edges(v,uv,sign,x)
        with Image.open(b.ref/name)as im:
            def read(dx):
                a=np.asarray(im.crop((cx+dx-2,cy+start,cx+dx+3,cy+end)),float)
                return int(start+np.diff(a.mean((1,2))).argmax()+1)
            measured=np.array([read(dx) for dx in offsets])
        result[name]=dict(aperture=measure(h[:,1]-o[1]-measured),x=offsets,
                           registration=rounded(o-[cx,cy]),section=rounded(h[:,3]))
    return result

def alpine(c,v,part):
    from alpine_probe import Fit,lip,EDGE,SIDE,bounds,project
    err=np.array(lip(c,SIDE,part.data[0])['outlinePx'])-EDGE[c.id]
    d={'profile':dict(crest=measure(err[0]),lower=measure(err[1]),thickness=measure((err[1]-err[0])[:3]))}
    pose=Fit(c).pose
    # Same GP4 registration as the earlier independently sampled 768 px plate.
    xy=(project(pose,v.reshape(-1,3)).reshape(*v.shape[:2],2)+[22.05,-6.18])/.24
    bottom=bounds([xy],np.arange(1215,1315,10))[1]
    low=np.array([1309,1310.6,1313.1,1316.3,1319.3,1321.5,1324.1,1326.6,1328.9,1332.2])
    d['gp4']=dict(lower=measure(bottom-low))
    return d

def review(c,ps):
    from track_root_check import survey,REFERENCE,NOSE,SECTIONS
    from tip_pair_study import exterior
    from geometry import periodic
    code=c.code.replace(' ','-')
    r=survey(c,ps,REFERENCE['cars'][code])
    p,=[p for p in ps if p.name==NOSE]
    r['sections']=SECTIONS
    ds=np.array([5.,10.,15.,25.,35.,50.,70.,90.,120.,160.,235.,300.,400.,600.,815.,990.])
    mesh=periodic(32,8)[0]@exterior(p.data[0],ds)[0]
    r['lip']=dict(station=rounded(ds),depth=rounded(np.ptp(mesh[:,:,1],axis=1)),width=rounded(np.ptp(mesh[:,:,2],axis=1)))
    r['net']=sha256(p.data[0].tobytes()).hexdigest()
    v=cap(p)
    r['views']=native(c,code,p)|oblique(c,code,v)
    if code=='A526':r['views'].update(alpine(c,v,p))
    return r

def main():
    a=ArgumentParser()
    a.add_argument('root',type=Path)
    a.add_argument('study',type=Path)
    a.add_argument('codes',nargs='+')
    opt=a.parse_args()
    setup(opt.root)
    memo=opt.study/'Photographs.json'
    h=sha256(Path(__file__).read_bytes()).hexdigest()
    assert not memo.is_symlink()
    out=json.loads(memo.read_bytes())if memo.exists()else {}
    if out.get('method')!=h:out=dict(method=h,measurements={})
    for code in opt.codes:
        print('Survey',code,flush=True)
        with redirect_stdout(io.StringIO()):
            c,ps=mounted(code)
            record=review(c,ps)
        out['measurements'][code]=record
        tmp=memo.with_suffix('.pending')
        assert not tmp.is_symlink()
        tmp.write_text(json.dumps(out,allow_nan=False,indent=1),encoding='utf8')
        tmp.replace(memo)
        print('Measured',code,record['upper']['meanPx'],record['halo']['meanPx'],
              {k:v['thickness']['mae'] for k,v in record['views'].items() if v.get('thickness')},flush=True)

if __name__=='__main__':main()
