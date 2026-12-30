"""A526 end profiles measured from the yellow tip, in car coordinates.

Keep both outboard faces on Z = +/-135 mm. Use the same knot sequence and
point order, preserving the original posts and the inboard ferrule seat.
The end leans into its smaller aft radius and has a round leading shoulder.
"""
import numpy as np

HOUSING = 269
# Flank reach, vertical half span, exponents fore and aft, taper and pitch.
# Blend back into the untouched fourth section at the optical saddle.
SECTIONS = (
    (60.05, 17.85, .84, .55, .112, -.082, 240.86, .15),
    (61.18, 18.90, .79, .57, .089, -.066, 241.90, .12),
    (62.10, 19.92, .60, .51, .033, -.024, 242.85, .04),
)


def perimeter(cols, y, params):
    half, r, front, back, taper, pitch, centre, rise = params
    a = np.arange(cols) * (2*np.pi / cols)
    u, v = np.cos(a), np.sin(a)
    u[abs(u)<1.e-10] = 0.
    v[abs(v)<1.e-10] = 0.
    p = np.where(u>0., back, front)
    x = np.sign(u)*np.abs(u)**p
    height = np.sign(v)*np.abs(v)**p
    height *= 1. - taper*(x+.5*x*x)
    height += x*pitch
    outline = np.column_stack([centre+half*x, y+rise+r*height])
    d = np.roll(outline, -1, axis=0)-outline
    ahead = np.roll(d, -1, axis=0)
    assert np.all(d[:,0]*ahead[:,1]-d[:,1]*ahead[:,0]>0.)
    return outline


def form(q):
    assert q.shape==(24,20,3)
    case = q.copy()
    for j,spec in enumerate(SECTIONS):
        for k, sign in ((j,-1),(-1-j,1)):
            assert (q[k,:,2] == sign*(135.,132.,123.)[j]).all()
            assert 1068.3 < q[k,0,1] < 1068.6
            case[k,:,:2] = perimeter(20,q[k,0,1],spec)
    assert np.array_equal(case[3:-3],q[3:-3])
    assert np.array_equal(case[:,:,2],q[:,:,2])
    assert np.allclose(case[:3,:,:2],case[:-4:-1,:,:2],rtol=0.,atol=1.e-9)
    return case

def edge_scan(xy, mask):
    """Compare the face on a translated pixel grid, with no rotation or scale."""
    iy, ix = np.where(mask)
    centre = np.array([.5*(t.min()+t.max()+1) for t in (ix,iy)])
    xy = xy-.5*(xy.min(0)+xy.max(0))+centre
    x, y = xy.T
    # Scan horizontally at pixel centres. Subpixel intersections
    # along each vertical trace retain the rounded corners.
    start = min(int(ix.min()), int(np.floor(x.min())))
    end = max(int(ix.max()+1), int(np.ceil(x.max())))
    xs = np.arange(start,end)+.5
    rows = mask[:,start:end]
    assert rows.shape[1]==len(xs)
    gap = x[None,:]-xs[:,None]
    adj = np.roll(gap,-1,axis=1)
    active = (gap*adj<=0.) & (abs(gap-adj)>1.e-12)
    t = np.divide(gap,gap-adj,out=np.zeros_like(gap),where=active)
    yy = y+(np.roll(y,-1)-y)*t
    hits = active.any(1)
    lo = np.where(hits,np.where(active,yy,np.inf).min(1),0.)
    hi = np.where(hits,np.where(active,yy,-np.inf).max(1),0.)
    # Union the observed pixel intervals, allowing holes from glare.
    r = np.arange(len(rows))[:,None]
    overlap = (np.maximum(0., np.minimum(r+1.,hi)-np.maximum(r,lo))*rows).sum()
    area = (hi-lo).sum()
    total = mask.sum()+area
    assert overlap>0 and total>overlap
    return [float(overlap/(total-overlap)),float(area)]


def profile(crop,lens,side,first,final):
    from geometry import sample
    result={}
    red,green,blue=np.array(crop,dtype='i').transpose(2,0,1)
    points=[]
    for piece in (first,final):
        face=sample(piece)[0][0]
        assert np.max(abs(face[:,2]+135))<1.e-8
        points.append(lens(face))
    for margin in (-10,0,10):
        region=(green-blue>53+margin)&(red-blue>37+margin)&(green>133+margin)
        if not side:
            region[77:]=False
            region[:,110:]=False
        bench=[edge_scan(p,region) for p in points]
        score=[v[0] for v in bench]
        assert score[1]>score[0],score
        result[str(margin)]=dict(pixels=int(region.sum()),iou=score,area=[v[1] for v in bench])
    return result

