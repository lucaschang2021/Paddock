"""Registration of the R26 one-sided intake arm. No fit to the arm itself.

Fixed points are in original photo pixels. Compare visible outline samples
against the union of projected solids. The two circles are a separate check.
No judgement of hidden hardware or test rake configuration is attempted.
"""
import numpy as np
from scipy.spatial import ConvexHull
from forebody_radio_survey import HERE,FRAMES,SOURCES,register,HOUSING
from forebody_wall_fit import digest,read
from forebody_pickup import IDS,PORTS,END

REAR='gp-audi-6.webp'
TRACK={k:SOURCES[k]for k in ('gp-audi-4.webp','gp-barcelona-0.webp')}
TRACK[REAR]='7ddd6170ac4ad5f697504dd3b1eabae7591aa6bdd02914225e424b909fe00e52'
# Only the edge against the background, away from the occluded root.
OUTLINES={
 'bra':[[1558,249],[1567,248],[1578,247],[1582,246],[1582,241],
        [1584,236],[1588,233],[1597,230],[1608,229],[1616,228],
        [1623,227],[1626,228],[1630,232],[1633,237],[1635,243],
        [1640,247],[1644,252],[1646,261],[1645,270],[1643,276],
        [1639,280],[1629,281],[1613,283],[1598,284],[1580,287],[1564,289]],
 'barca':[[1935,320],[1951,315],[1967,310],[1973,308],[1973,301],
          [1975,297],[1980,294],[1989,292],[1997,289],[2003,287],
          [2008,286],[2012,286],[2016,289],[2018,293],[2016,298],
          [2020,301],[2023,310],[2026,317],[2018,321],[2005,325],
          [1991,329],[1978,333],[1960,338],[1946,343]]}
CENTRES=[[1996.,313.4],[2012.,310.]]


def frames(work):
    oblique=next(t for t in read(HERE/'oblique.json') if t['id']=='audi')
    reverse=read(work/'checks/Secondary.json')['cars']['R26']
    return {'bra':dict(lens=oblique['lens'],scale=3200./768.),
            'barca':dict(lens=reverse['lens'],scale=3200./reverse['width'])}


def errors(sets,points):
    # For any projected member, signed distances to the supporting lines.
    # Multiple members meet at the seat. The closest outer envelope wins.
    vals=[]
    for x in sets:
        e=ConvexHull(x).equations
        vals.append((np.asarray(points)@e[:,:2].T+e[:,2]).max(1))
    a=abs(np.min(vals,axis=0))
    return dict(samples=len(a),meanPx=round(float(a.mean()),4),
                maxPx=round(float(a.max()),4),p90Px=round(float(np.quantile(a,.90)),4))


def survey(work,car,before,after):
    from sculpt import part_mesh
    ref=work.parent/'shared/reference'
    assert all(digest(ref/k)==h for k,h in TRACK.items())
    observations={}
    for key,row in frames(work).items():
        case=part_mesh(before[HOUSING])[0][:,:3]
        assert np.array_equal(case,part_mesh(after[HOUSING])[0][:,:3])
        see,info=register(key,row,case)
        info.update(row)
        for label,ps in [('before',before),('after',after)]:
            data=[part_mesh(ps[i])[0][:,:3] for i in IDS]
            info[label]=errors([see(t)for t in data if t[:,2].max()>0],OUTLINES[key])
            info[label]['negativeSide']=sum(int(t[:,2].min()<0.)for t in data)
        assert info['after']['negativeSide']==0 and info['before']['negativeSide']==2
        if key=='barca':
            xy=see(np.array([[x,y,END]for x,y in PORTS]))
            err=np.linalg.norm(xy-CENTRES,axis=1)
            info.update(projection=xy.round(4).tolist(),observed=CENTRES,centresPx=err.round(4).tolist())
            assert max(err)<1.7,info
        print('R26 intake extension',key,info['before'],info['after'],flush=True)
        assert info['after']['meanPx']<3.1 and info['after']['meanPx']<info['before']['meanPx']*.35,info
        observations[key]=info
    return dict(sources=TRACK,views=observations,rearSide=REAR,points=OUTLINES,
                housingIndex=HOUSING,estimatedEndMM=END)
