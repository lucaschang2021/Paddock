"""Two independent SF-26 inlet silhouettes on native pixels.

Left/right reads are confined to the visible inner return. Dynamic range
was expanded to distinguish the lip from the dark cavity. The sampling
curve passes through the rolled leading edge, not the rear floor. Absolute
positions and widths are recorded separately. No scale or yaw fit to the
car in either image. Even array indices guide the shape, odd indices only
measure its interpolation. These are observations, not manufacturing data.
"""
import json
from pathlib import Path

import numpy as np

from geometry import sample
from forebody_sf_arch import arch, WIDTH
from forebody_vf_survey import limits
from forebody_wall_fit import read, digest
from track_projection import project

HERE=Path(__file__).resolve().parent
FILES=('bahrain-00-ferrari.webp','MoreViews/japanF-5.webp')
CROWN=((1916.,384.),(1865.,369.))
ROWS=(
    ((390,1897,1936),(395,1892,1942),(400,1889,1946),(405,1886,1948),
     (410,1884,1949.5),(415,1883,1950),(420,1882,1951),(425,1881,1952),
     (430,1880,1953),(435,1879,1955),(440,1877,1957),(445,1876,1958),
     (450,1875,1959),(455,1875,1960),(460,1876,1960),(465,1881,1959)),
    ((372,1845,1885),(376,1839,1893),(380,1833,1899),(385,1829,1904),
     (390,1826,1907),(395,1822,1909),(400,1820,1910),(405,1818,1911),
     (410,1815,1912),(415,1814,1913),(420,1812,1914),(425,1810,1915),
     (430,1807,1915),(435,1805,1916),(440,1803,1916),(445,1801,1916),
     (450,1799,1917)),
)


def poses(work):
    main,=[r for r in read(HERE/'oblique.json') if r['id']=='ferrari']
    oblique=read(work/'checks/Secondary.json')['cars']['SF-26']
    assert oblique['file']==FILES[1] and oblique['size']==[3200,1800]
    primary=np.array(main['lens'],float)
    secondary=np.array(oblique['lens'],float)
    primary[4:]*=3200/768
    secondary[4:]*=3200/oblique['width']
    return primary,secondary


def inspect(part,pose,i,ring=17):
    skin=sample(part)[0]
    assert ring in (15,16,17) and skin.shape==(46,72,3)
    assert int(skin[:,:,0].mean(1).argmin())==17
    outline=project(pose,skin[ring])
    offset=outline[18]-CROWN[i]
    target=np.asarray(ROWS[i])
    x=np.array([limits(outline-offset,y) for y in target[:,0]])
    raw=x+offset[0]
    # Ignore lateral translation, but retain the actual drift and both
    # measured edges in the report to expose lens or camera errors.
    difference=(np.diff(x,axis=1)[:,0]-np.diff(target[:,1:],axis=1)[:,0])*.5
    return dict(drift=offset.tolist(), edges=x.tolist(), uncentredX=raw.tolist(),
                errors=difference.tolist(), mean=float(abs(difference).mean()),
                holdout=float(abs(difference[1::2]).mean()), peak=float(abs(difference).max()))


def fit(old,work):
    """Optional reproduction of the regularised half-width fit."""
    from scipy.optimize import least_squares
    views=poses(work)
    initial=np.array([-14.,-17.,-20.,-24.,-25.,-15.,1.,8.,14.,16.,11.])
    def residual(x):
        values=np.r_[0.,x,0.]
        p=arch(old,values)
        errors=[np.array(inspect(p,t,i)['errors'])[::2] for i,t in enumerate(views)]
        return np.r_[*errors,np.diff(values,n=2)*.09,(x-initial)*.072]
    result=least_squares(residual,initial,loss='soft_l1',f_scale=1.75,diff_step=.001,max_nfev=80)
    assert np.max(abs(result.x-WIDTH[1:-1]))<.012
    return result.x


def assess(old,new,work):
    result=[]
    for i,view in enumerate(poses(work)):
        name=FILES[i]
        row=dict(file=name,sha256=digest(work.parent/'shared/reference'/name),
                 lens=view.tolist(), crown=list(CROWN[i]), picks=ROWS[i])
        for curve in (17,16,15):
            a,b=[inspect(p,view,i,curve) for p in (old,new)]
            if curve==17:
                assert np.allclose(a['drift'],b['drift'],atol=1.e-6)
                assert b['mean']<.55 and b['holdout']<.55 and b['peak']<1.25
            for key in ('mean','holdout'):
                assert b[key]<a[key]*.25,(key,curve,b[key],a[key])
            row[str(curve)]=dict(before=a,after=b)
        result.append(row)
    return result
