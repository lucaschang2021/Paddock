"""Read marked pavement in the measured cameras. Private originals stay local.

The samples are a remeasurement of the same photographs used to place the
marks, not an independent validation of the cars or photometric calibration.
"""
from hashlib import sha256
from itertools import product
from pathlib import Path
import argparse
import json
import numpy as np
from PIL import Image

from track_projection import project

HERE=Path(__file__).resolve().parent
CARS=dict(zip(('A526','VCARB-03','W17','VF-26','MAC-26'),
              ('alpine','rb','mercedes','haas','cadillac')))
# Reference-only sample intervals relative to the normal of the painted
# lane, in metres. Exclude the thin seam, curb edges and very distant tiles.
BANDS={'W17':(1.54,2.211,.037),'VCARB-03':(1.217,1.919,-.038),
       'VF-26':(1.92,2.602,-.069),'MAC-26':(1.058,1.718,-.0073)}


def digest(p):return sha256(p.read_bytes()).hexdigest()


def pixels(code,view):
    """Conservative vehicle exclusion: reject the projected 3-D envelope."""
    from scipy.spatial import ConvexHull
    pose=view['lens']
    # Keep the wheel/floor silhouette separate from the much narrower
    # engine cover. All blinds are deliberately oversized in millimetres.
    boxes=((-2750.,-1870.,425.,962.),(-1980.,-1090.,774.,1000.),
           (-1265.,1510.,826.,926.),(-965.,1620.,1170.,382.),
           (1230.,2210.,776.,1003.),(1790.,2640.,1070.,696.))
    if code=='A526':
        x,y=np.meshgrid(np.arange(.65,1.9,.006),np.arange(-3.,4.5,.012))
    else:
        a,b,m=BANDS[code]
        x,y=np.meshgrid(np.arange(-10.,12.,.02),np.arange(a,b,.02))
        y+=m*x
    pts=np.c_[x.ravel(),np.full(x.size,.00355),-y.ravel()]
    uv=project(pose,pts*1000.)
    frame=np.asarray(view['frame'])
    camera=(uv.min(axis=1)>2)&((frame-uv).min(axis=1)>2)
    clear=np.ones(len(uv),dtype=bool)
    for start,end,h,w in boxes:
        outer=np.array(list(product((start,end),(-40.,h),(-w,w))))
        border=ConvexHull(project(pose,outer)).equations
        clear&=(uv@border[:,:2].T+border[:,2]).max(axis=1)>1.8
    sample=uv[camera&clear]/frame[0]
    assert len(sample)>150
    return sample


def read(p,uv):
    with Image.open(p) as im:
        x,y=np.rint(uv*im.width).astype(int).T
        return np.asarray(im.convert('RGB'))[y,x].astype(float)


def score(code,a,b):
    def hue(c):
        r,g,v=c.T
        return np.where((r>124)&(r>1.72*g)&(r>1.46*v),1,
                        np.where((g>154)&(r>156)&(v>151),2,0))
    if code=='A526':
        grey=np.array([.2126,.7152,.0722])
        p,q=a@grey,b@grey
        return dict(samples=len(a),greyMAE=round(float(np.abs(p-q).mean()),2),
                    correlation=round(float(np.corrcoef(p,q)[0,1]),4))
    u,v=hue(a),hue(b)
    # Every valid reference location stays in the denominator, including
    # places where the model shows an unpainted surface or a shadow.
    used=u!=0
    assert used.sum()>150
    return dict(samples=int(used.sum()),red=int((u==1).sum()),white=int((u==2).sum()),
                matched=int(np.sum(u[used]==v[used])),
                percent=round(float(100*np.mean(u[used]==v[used])),2))


def readings(track,ref,override=None,codes=None):
    views={r['id']:r for r in json.loads((HERE/'support_views.json').read_bytes())}
    source=json.loads((HERE.parents[1]/'assets_ref/index.json').read_bytes())['teams']
    rows={}
    for code,team in CARS.items():
        if codes and code not in codes:continue
        view=views[team]
        photo=ref/view['file']
        record,=[p for p in source[team]['photographs'] if p['usage']=='support']
        assert digest(photo)==record['sha256']
        render=(override or track/'Studio')/(code+'-survey.png')
        rp=json.loads(render.with_suffix('.json').read_bytes())
        assert digest(render)==rp['png']
        uv=pixels(code,view)
        metric=score(code,read(photo,uv),read(render,uv))
        rows[code]=dict(reference=digest(photo),render=rp['png'],**metric)
        print(code,metric,flush=True)
    return rows


# Local appearance checks. Fixed rectangles are in 960-wide frame coordinates.
# Wheel fields are projected annuli, not masks extracted from either image.
# Perspective, spokes and blur can carry ink outside a field. The numbers
# do not measure the physical area, compound or composition of the tyre.
SURFACES={**CARS,'MCL40':'mclaren','FW48':'williams'}
SILVER=[(256,464),(269,444),(284,424),(297,405),(309,390),(322,371)]
APERTURE=[(454,76,525,95),(461,95,516,116),(431,116,469,131),(508,116,547,131)]


def texture(code,path,camera):
    from grid import GRID
    from track_projection import lens
    with Image.open(path) as im:
        img=np.array(im.convert('RGB').resize((960,round(960*im.height/im.width)),
                                              Image.Resampling.LANCZOS),dtype=np.float32)
    red,green,blue=img.transpose(2,0,1)
    grey=.2126*red+.7152*green+.0722*blue
    def quant(a):
        return np.percentile(a,[28.,79.]).round(3).tolist()
    if code=='W17':
        return {'silver':sum([quant(grey[y-6:y+7,x-5:x+6]) for x,y in SILVER],[])}
    if code=='MCL40':
        return {'airbox':sum([quant(grey[v:b,u:a]) for u,v,a,b in APERTURE],[])}
    if code=='MAC-26':
        greenish=(green-red>22)&(green-blue>18)&(green>68)
        return {'tracer':[int(greenish[222:].sum())]}
    car=next(c for c in GRID if c.id==camera['id'])
    params=camera['lens']
    sign=-np.sign(np.sin(np.deg2rad(params[0])))
    # Tangent plane of the near-side wheel. Correct for the two camber
    # settings and perspective rather than fitting ellipses to the result.
    v,u=np.indices(grey.shape)
    points=np.stack([u.ravel()+.5,v.ravel()+.5],axis=1)*camera['frame'][0]/960
    centre,frame,back,d,scale,c=lens(params)
    eye=centre+back*d
    rays=(points-c)@frame/scale-back*d
    rows={'hub':[],'rim':[],'rubber':[]}
    if code in ('VCARB-03','VF-26'):rows['yellow']=[]
    for x,y,z,camber in [(car.front,353.,924.,2.85),(1745.,355.,912.,1.35)]:
        p=np.array([x,y,sign*z])
        angle=np.deg2rad(camber)
        normal=np.array([0.,np.sin(angle),sign*np.cos(angle)])
        t=((p-eye)@normal)/(rays@normal)
        radius=np.linalg.norm(eye-p+t[:,None]*rays,axis=1).reshape(grey.shape)
        for key,a,b in [('hub',0.,55.),('rim',70.,155.),('rubber',253.,339.)]:
            rows[key].extend(quant(grey[(radius>=a)&(radius<b)]))
        if 'yellow' in rows:
            yellow=(np.minimum(red,green)-blue>36.)&(radius>218.)&(radius<392.)
            rows['yellow'].append(int(yellow.sum()))
    return rows


def local_texture(track,ref,override=None,codes=None):
    views={r['id']:r for r in json.loads((HERE/'support_views.json').read_bytes())}
    teams=json.loads((HERE.parents[1]/'assets_ref/index.json').read_bytes())['teams']
    rows={}
    for code,team in SURFACES.items():
        if codes and code not in codes:continue
        view=views[team]
        photo=ref/view['file']
        record,=[p for p in teams[team]['photographs'] if p['usage']=='support']
        assert digest(photo)==record['sha256']
        master=(override or track/'Studio')/(code+'-survey.png')
        rp=json.loads(master.with_suffix('.json').read_bytes())
        assert digest(master)==rp['png']
        a,b=[texture(code,p,view) for p in (photo,master)]
        mae={k:round(float(np.abs(np.subtract(a[k],b[k])).mean()),4) for k in a}
        rows[code]=dict(reference=record['sha256'],render=rp['png'],photo=a,model=b,mae=mae)
        print(code,mae,flush=True)
    return rows


def report(track,ref,baseline=None,record=False):
    path=track/'Checks/SurveyMarks.json'
    if record:
        assert baseline and baseline.is_file()
        prev=json.loads(baseline.read_bytes())
        prior=prev.pop('surfaces')
    else:
        saved=json.loads(path.read_bytes())
        prev=saved['before']
        prior=saved['surfaces']['before']
    active=readings(track,ref)
    for code in CARS:
        a,b=prev[code],active[code]
        assert a['reference']==b['reference'] and a['samples']==b['samples'] and a['render']!=b['render']
        if code=='A526':
            assert b['greyMAE']<a['greyMAE'] and b['correlation']>a['correlation']
        else:
            assert b['white']==a['white'] and b['red']==a['red']
            assert b['percent']>a['percent']
    current=local_texture(track,ref)
    assert set(current)==set(prior)==set(SURFACES)
    for code in SURFACES:
        a,b=prior[code],current[code]
        assert a['reference']==b['reference'] and a['photo']==b['photo'] and a['render']!=b['render']
    data=dict(schema=2,before=prev,after=active,surfaces=dict(before=prior,after=current),source={p:digest(HERE/p) for p in
             ('survey_marks.py','grid.py','track_projection.py','support_views.json','track_test_surface.py')})
    if not record:
        assert data==json.loads(path.read_bytes())
        return
    scratch=path.with_suffix('.pending')
    scratch.write_text(json.dumps(data,indent=2)+'\n',encoding='utf8')
    scratch.replace(path)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('track',type=Path)
    parser.add_argument('reference',type=Path)
    parser.add_argument('--record',type=Path,help='Baseline readings with matching photograph digests')
    args=parser.parse_args()
    report(args.track,args.reference,args.record,bool(args.record))
