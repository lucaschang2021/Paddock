"""Locate only the identification strip, barrel and two end faces on group 5."""
from pathlib import Path
import json
import sys
import numpy as np
from forebody_index import read,digest

HERE=Path(__file__).resolve().parent
CODES=('SF-26','MCL40','AMR26','FW48','R26','MAC-26')


def recipe():
    return {p.name:digest(p) for p in (Path(__file__),HERE/'track_fittings.py',HERE/'camera_targets.json')}


def survey(root,work):
    from forebody_wall_fit import setup
    setup(root)
    from grid import GRID
    from glb import panels
    from forebody_panels import arrays, category
    from track_fittings import CAMERAS
    options={q['id']:q for q in read(HERE/'camera_targets.json')['front']}
    # The black Cadillac at Shanghai has no exposed yellow paint break.
    # Use the other car at Sakhir, as in the side reference, for the casing.
    # Native pixels bound this photograph only. Keep its existing wheel pose.
    options['cadillac']=dict(angle='support',width=2699,ends=[1333,441,1466,438])
    gallery=read(HERE.parents[1]/'assets_ref/index.json')['teams']
    data={}
    for car in GRID:
        code=car.code.replace(' ','-')
        if code not in CODES:continue
        case=options[car.id]
        record,=[q for q in gallery[car.id]['photographs'] if q['usage']==case['angle']]
        name=record['file']
        shot=work.parent/'shared'/'reference'/name
        assert digest(shot)==record['sha256']
        lens=HERE/('support_views.json' if case['angle']=='support' else 'oblique.json')
        view,=[r for r in read(lens) if r['id']==car.id]
        assert view['url']==record['url']
        t=np.asarray(view['lens'],dtype='d')
        t[4:]*=case['width']/view.get('frame',[768])[0]
        blocks=[p for p in panels(car) if p.group==5]
        coated=[p for p in blocks if category(p)=='paint']
        idx=[i for i,p in enumerate(coated) if p.mat==29]
        assert idx==list(range(idx[0],idx[0]+3))
        lo=sum(len(p.v) for p in coated[:idx[0]])
        hi=sum(len(p.v) for p in coated[:idx[-1]+1])
        tree=arrays(blocks)
        regions={}
        for k,(p,f) in tree.items():
            if k not in ('5-paint','5-0'):continue
            if k=='5-paint':
                sel=np.arange(lo,hi)
            else:
                sel=np.flatnonzero(p[:,2]>.995)
            assert len(sel)>60
            probe=sel[np.linspace(0,len(sel)-1,15,dtype=int)]
            regions[k]=dict(key=k,dims=[len(p),len(f)],ids=probe.tolist(),xyz=p[probe,:3].tolist())
        pts,tri=tree['5-paint']
        b=CAMERAS[car.id][4]
        span=np.abs(pts[lo:hi,1])
        assert abs(1000*float(span.max())-b)<.00005
        inner=float(span[span>.082].min())
        ring=tri[((tri>=lo)&(tri<hi)).all(1)]
        y=pts[ring,1]
        caps=(abs(y).min(1)>(b-.01)*.001)
        barrel=(abs(y).min(1)>=inner-.0000001)&~caps
        assert caps.sum()==76 and not (barrel&caps).any()
        sides=[int((barrel & (y.mean(1)*sign>0.)).sum()) for sign in (1,-1)]
        assert min(sides)>=800
        item=dict(code=code,authors=recipe(),regions=regions,start=lo,end=hi,count=len(ring),
                  widthMM=b,inner=inner,sides=sides,ends=int(caps.sum()),file=name,photo=digest(shot),
                  view=case['angle'],reference=case['ends'],lens=t.tolist(),calibration=digest(lens))
        data[code]=item
        print(code,lo,hi,len(ring),sides,inner,b,name,flush=True)
    assert tuple(data)==CODES
    path=work/'checks'/'OpticRings.json'
    assert path.resolve()==path and not path.is_symlink()
    tmp=path.with_suffix('.pending')
    assert tmp.resolve()==tmp and not tmp.exists() and not tmp.is_symlink()
    with tmp.open('x',encoding='utf8') as fp:
        json.dump(data,fp,indent=1,allow_nan=False)
    assert read(tmp)==data
    tmp.replace(path)


if __name__=='__main__':
    assert __debug__ and len(sys.argv)==3
    survey(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
