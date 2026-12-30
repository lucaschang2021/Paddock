"""W17. Reference-only tip count. Two vertical and one transverse checks.

The Bahrain oblique frame hides one aerial. A second elevated photograph
resolves all three. Neither that crop nor the clipped Suzuka frontal shot
is a reliable height datum. Only the two complete side profiles set rise.
"""
from pathlib import Path
import numpy as np
from PIL import Image
from forebody_wall_fit import read, digest
from forebody_w17_aerial import CODE, OLD, SHELL, cluster

SIDE = 'test-1.jpg'
JAPAN = 'gp-mercedes-7.webp'
TILT = 'bahrain-09-mercedes.webp'
ROOF = 'bahrain-12-mercedes.webp'
HASHES = {
    SIDE:'5263f2d7c12a2e7e911727f67e7069e113230b958c24fb91105915cfaee2ef09',
    JAPAN:'448cb6e8618ab63058f2edce23eb2794cdc93334a8b4a0beb37ac6e205ef3258',
    TILT:'c9462931b8be670ae26f793f81893a34ee05a5715705c68b2edfe105d1d8764c',
    ROOF:'4b81711861d8837cc0e5f24d4d6a4741c558fafd9e1ab4c114c641974dac571a'}
HERE = Path(__file__).resolve().parent


def frames(car, work):
    from alternate_views import solve
    from track_projection import side_lens
    ref = work.parent/'shared'/'reference'
    assert all(digest(ref/f)==h for f,h in HASHES.items())
    path = work/'checks'/'WheelTrace.json'
    row = read(path)['cars'][CODE]
    match = read(work/'checks'/'WheelCamera.json')
    assert match['trace']==digest(path)
    assert row['file']==SIDE and row['offset']==300
    for name in ('front','rear'):
        row[name]=match['cars'][CODE]['probes'][name]['fitted']
    alt = read(HERE/'alternate_views.json')[CODE]
    lens,tyre,hub=solve(car,alt)
    assert alt['file']==JAPAN and hub<.22 and tyre<1.
    lens[4:] *= alt['size'][0]/alt['width']
    support,=[r for r in read(HERE/'support_views.json') if r['id']==car.id]
    angle=np.array(support['lens'],float)
    angle[4:]*=2700./support['frame'][0]
    return side_lens(car,row),lens,angle


def photograph(work):
    root=work.parent/'shared'/'reference'
    def photo(key):
        with Image.open(root/key) as p:
            return np.array(p.convert('RGB'), dtype='i2')
    a=photo(ROOF)
    # Three separate dark cross-sections in the same scan line with a
    # bright saddle between adjacent runs. Ignore marks on the asphalt.
    section = a[247,915:943].max(1)
    returns=[]
    for x1,x2 in ((915,919),(922,926),(937,942)):
        shade=a[247,x1:x2].max(1)
        assert max(shade)<86
        returns.append([x1,x2])
    assert section[5]>86 and section[17]>86
    def top(mask, left, right):
        idx=np.where(mask[:,left:right])[0]
        return float(idx.min())
    b=photo(SIDE)[300:370]
    dark=(b[:,:,0]<60)&(b[:,:,2]<126)
    y=float(np.median(np.argmax(dark[:,499:505],axis=0)))
    first = np.array([y-top(dark,507,518), y-top(dark,489,498)])
    c=photo(JAPAN)
    limit=float(c[597:603,1808:1822,1].mean(1).argmin()+597)
    dark=c[577:609,:,0]<124
    second=np.array([limit-577-top(dark,1782,1799),limit-577-top(dark,1831,1841)])
    f=photo(TILT)[576]
    ends=[]
    for start,stop in [(1156,1175),(1197,1216)]:
        x=np.where(f[start:stop].max(1)<68)[0]
        assert x.size>7
        ends.append(.5*(x[0]+x[-1]+1.)+start)
    return first,second,ends[1]-ends[0],returns


def survey(car, work, base):
    from track_projection import project
    from sculpt import part_mesh
    from geometry import sample
    side,japan,tilt=frames(car,work)
    first,second,span,windows=photograph(work)
    report=dict(references=HASHES,windows=windows,views={})
    shell=base[SHELL]
    v,f=part_mesh(shell)
    ends=sample(shell)[0][[0,-1]].mean(1)
    for key,projector,observed in (
            (SIDE,lambda p:p@side[0].T+side[1],first),
            (JAPAN,lambda p:project(japan,p),second)):
        x=projector(ends)[:,0].mean()
        tri=projector(v[:,:3])[f].reshape(-1,3,2)
        a,b=np.stack((tri,np.roll(tri,1,axis=1))).reshape(2,-1,2)
        cols=(a[:,0]<x)!=(b[:,0]<x)
        a,b=a[cols],b[cols]
        y=float(np.min(a[:,1]+(b[:,1]-a[:,1])*(x-a[:,0])/(b[:,0]-a[:,0])))
        def rise(parts):
            upper=[y-float(projector(sample(p)[0].reshape(-1,3))[:,1].min()) for p in parts]
            # Forward pair overlap. Compare the union of their top contours.
            return np.array([max(upper[::2]),upper[1]])
        row=dict(target=observed.tolist(),crown=[float(x),y])
        for stage,items in [('before',[base[j] for j in OLD[::2]]),
                            ('after',cluster()[::2]),('compact',cluster(True)[::2])]:
            q=rise(items)
            row[stage]=dict(heights=q.tolist(),mae=float(abs(q-observed).mean()))
        assert row['after']['mae']<row['before']['mae']*.48
        assert row['compact']['mae']<row['before']['mae']*.48
        report['views'][key]=row
    def across(parts):
        points=np.array([sample(p)[0][-1].mean(0) for p in parts])
        q=project(tilt,points)
        return float(np.ptp(q[:,0]))
    old=across([base[j] for j in OLD[::2]])
    new=across(cluster()[::2])
    assert abs(new-span)<2. and abs(old-span)>15.,(span,old,new)
    report['views'][TILT]=dict(target=span,before=old,after=new)
    return report
