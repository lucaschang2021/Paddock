"""Camera-bar registration independent of tip, collar and screw coordinates.

Three views. Constrain each by the unmodified housing only, then measure
the three tips. Keep the earlier two-end registration as a separate test.
Coordinates are native photograph pixels. This is not a metrology claim.
"""
from pathlib import Path
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import least_squares
from forebody_wall_fit import digest,read
from forebody_radio import HOUSING, IDS
from track_projection import project

HERE=Path(__file__).resolve().parent
FRAMES={'bra':('gp-audi-4.webp',(1220,53,1575,199)),
        'barca':('gp-barcelona-0.webp',(1758,182,1980,306)),
        'bahrain':('bahrain-06-audi.webp',(1216,392,1400,486))}
SOURCES={
    "gp-audi-4.webp": "02acc20aa71ac5bb5e8fec9c4f91f444f34d085071a2c5f03921309f5749bc0e",
    "gp-barcelona-0.webp": "865fcf118b85377b01cd37e7ff7d0aa9fa59c240e4069750119b21c547b264d6",
    "bahrain-06-audi.webp": "70873ba575158443adaec49005603a4babeb7046836d1e97c9bbcd082b9ac304"
}
OUTLINE={
 'bra':[[1267,144],[1268,160],[1276,169],[1287,172],[1310,170],[1345,166],[1371,164],[1440,156],[1470,153],[1500,150],[1524,148],[1533,141],[1532,121],[1526,110],[1512,109],[1486,112],[1473,113],[1415,118],[1396,120],[1336,126],[1305,130],[1282,133]],
 'barca':[[1777,265],[1778,258],[1783,256],[1800,251],[1820,245],[1848,238],[1867,232],[1902,222],[1925,215],[1937,214],[1952,216],[1970,221],[1960,229],[1949,235],[1932,241],[1909,247],[1837,263],[1819,269],[1796,277],[1787,276],[1780,273]],
 'bahrain':[[1237,451],[1237,462],[1240,476],[1268,475],[1294,472],[1300,472],[1332,468],[1357,465],[1392,462],[1396,456],[1395,437],[1393,431],[1369,432],[1353,433],[1326,435],[1302,438],[1278,440],[1254,443],[1238,446]]}

TIPS={'bra':[[1359,93],[1441,84],[1379,100]],
      'barca':[[1831.5,219],[1879.,206],[1890,215]],
      'bahrain':[[1285.5,426.5],[1339.5,421.5],[1315,416.5]]}
BASES=[[1287.2,447.6],[1339.9,442.4]]


def register(key,row,vertices):
    # Use one similarity for both states. The incoming lens retains the
    # angle and perspective from the full car, including wheel parallax.
    def prj(v):
        return project(row['lens'],v)*row['scale']
    x=prj(vertices)
    centre=x.mean(0)
    edges=ConvexHull(x-centre).equations
    marks=np.array(OUTLINE[key],float)
    def residual(params):
        s,p,q,r=params
        uv=(marks-centre)@np.array([[s,r],[-r,s]])+np.array([p,q])
        return np.r_[(uv@edges[:,:2].T+edges[:,2]).max(1),r*38.]
    fit=least_squares(residual,[1.,*(centre-marks.mean(0)),0.],loss='soft_l1',f_scale=1.6)
    s,p,q,r=fit.x
    assert fit.success and .91<s<1.10 and abs(r)<.024
    summary=dict(pose=fit.x.round(7).tolist(),centre=centre.round(6).tolist(),
                 points=len(marks),outlineErrorPx=round(float(np.mean(abs(fit.fun[:-1]))),4))
    assert summary['outlineErrorPx']<2.5
    def apply(v):
        return (prj(v)-centre-[p,q])@np.linalg.inv([[s,r],[-r,s]])+centre
    return apply,summary


def survey(work,before,after):
    from sculpt import part_mesh
    from track_mast_check import mounting,stations,front,TARGETS
    ref=work.parent/'shared/reference'
    assert all(digest(ref/k)==h for k,h in SOURCES.items())
    oblique,support=[next(t for t in read(HERE/f) if t['id']=='audi')
                     for f in ('oblique.json','support_views.json')]
    reverse=read(work/'checks/Secondary.json')['cars']['R26']
    assert reverse['file']==FRAMES['barca'][0] and reverse['sha256']==SOURCES[reverse['file']]
    rows={'bra':dict(lens=oblique['lens'],scale=3200./768.),
          'barca':dict(lens=reverse['lens'],scale=3200./reverse['width']),
          'bahrain':dict(lens=support['lens'],scale=2700./support['frame'][0])}
    target=next(k for k in read(TARGETS)['front'] if k['id']=='audi')
    def probes(model):
        parts=[]
        for i in (HOUSING,*IDS):
            v,f=part_mesh(model[i])
            v=v[:,:3]
            parts.append((model[i],(v,f),(np.rint(v*8)/8,f)))
        return parts,stations(parts,1)
    old,p=probes(before)
    new,q=probes(after)
    assert np.array_equal(old[0][1][0],new[0][1][0])
    tips=front(oblique,target,q)
    cap=front(oblique,target,p)
    assert tips['tipErrorPx']<cap['tipErrorPx'] and abs(tips['spreadPx']-tips['targetPx'])<3.,tips
    views={}
    for key,row in rows.items():
        observer,proof=register(key,row,old[0][1][0])
        proof.update(row)
        for label,t in (('before',p),('after',q)):
            pos=observer(t['tips'])
            err=np.linalg.norm(pos-np.array(TIPS[key]),axis=-1)
            record=proof[label]=dict(tips=pos.round(4).tolist(),errorsPx=err.round(4).tolist(),
                                     meanPx=round(float(err.mean()),4))
            if key=='bahrain':
                base=observer(t['bases'][:2])
                record['basePx']=round(float(np.linalg.norm(base-BASES,axis=-1).mean()),4)
        assert proof['after']['meanPx']<proof['before']['meanPx'],proof
        if key=='bahrain':
            assert proof['after']['basePx']<proof['before']['basePx'],proof
        views[key]=proof
    return dict(sources=SOURCES,views=views,caps=[cap,tips],contacts=mounting(new,1),
                packedContacts=mounting(new,2),tipsMM=q['tips'].round(3).tolist(),
                basesMM=q['bases'].round(3).tolist())
