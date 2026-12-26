"""Section C nose survey. Exterior datum estimates, not a compliance test."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path

os.environ.setdefault('ATELIER_SERIES', 'track')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
import numpy as np

from edition import ASSETS, TRACK
from geometry import periodic, sample
from grid import GRID
from ray_tree import read_block
from sculpt import specific as mobile, part_mesh
from track_bridge_check import NOSE, LEG, SHOE, portion
from track_halo import RAIL, RAILS
from track_mould import refine, parameter, basis
from track_nose_volume import XC, GROUND, nose_frame, plan_limits

HERE = Path(__file__).parent


def margins(c, x, width, low, high):
    """Coverage of the broken line in plan and vertical upper/lower bounds.

    Include the tip station on each side of the discontinuity. An x value
    ahead of the first land has no width, even for a filled end cap.
    """
    last = nose_frame(c)
    target = plan_limits(c)
    assert np.all(np.diff(x)>=-1.e-6)
    pos = np.unique(np.r_[target[:3,0], x[0]-.00001, x, last])
    pos = pos[(pos>=target[0,0]) & (pos<=last)]
    reference = np.interp(pos,*target.T)
    cover = np.interp(pos,x,width,left=0.)-reference
    span = np.interp(pos,x,width)-np.interp(pos,[c.front-1300.,XC-1830.],[150.,200.])
    floor = np.interp(x,[c.front-1300.,c.front-1000.,XC-1830.],[125.,125.,225.])
    crown = np.sqrt(5500.**2-(x-XC+1000.)**2)-4853.
    return dict(frontXF=x[0]-c.front, clearanceFront=x[0]-c.front+1300., reach=c.front-1200.-x[0],
                minimumCover=cover.min(), coverXF=pos[cover.argmin()]-c.front,
                side=-span.max(), keel=(low-GROUND-floor).min(),
                crown=(crown+GROUND-high).min(), halfWidthXA=np.interp(last,x,width))


def section_curve(net, samples=8):
    # First and second derivatives of the SAME periodic B-spline as the
    # STEP mould. The planar cross product is positive for a convex return.
    n = net.shape[1]
    u,v = periodic(n,samples)
    i = np.arange(n*samples)
    j,t = i//samples,(i%samples)/samples
    d = np.zeros_like(u)
    d[i[:,None],(j[:,None]+[-1,0,1,2])%n]=np.stack((1.-t,3*t-2.,1.-3*t,t),1)
    first,second = v@net,d@net
    k = (first[:,:,1]*second[:,:,0]-first[:,:,0]*second[:,:,1])
    k /= np.linalg.norm(first,axis=-1)**3
    return u@net, k


def flank_angle(net):
    """Find the extrema of both flanks, independent of tessellation.

    For a strictly convex section the zeros of the lateral derivative
    bracket the two extrema. Evaluate the full analytic tangent there.
    """
    n = net.shape[1]
    _,d = periodic(n,1)
    lateral = (d@net)[:,:,1]
    crossings = ((lateral<=0.) != (np.roll(lateral,-1,axis=1)<=0.))
    assert np.all(crossings.sum(axis=1)==2)
    ring,node = np.nonzero(crossings)
    i = (node[:,None]+[-1,0,1,2])%n
    p,q,r,s = net[ring[:,None],i].transpose(1,0,2)
    # Twice the first derivative on one periodic cubic span.
    a,b,c = -p+3*q-3*r+s, 2*p-4*q+2*r, r-p
    lo,hi = np.zeros(len(node)),np.ones(len(node))
    for _ in range(32):
        t = .5*(lo+hi)
        left = (((a[:,1]*t+b[:,1])*t+c[:,1])<=0.)==(c[:,1]<=0.)
        lo,hi = np.where(left,t,lo),np.where(left,hi,t)
    tangent = (a*t[:,None]+b)*t[:,None]+c
    assert np.abs(tangent[:,0]).min()>1.e-4
    return np.degrees(np.arctan(np.abs(tangent[:,1]/tangent[:,0]))).max()


def section_report(c, part):
    # Refine the actual installed poles, including the tip duct and joint.
    # Subdivide short knots near the joint and include both rule stations.
    p,k = refine(part.data[0],part.seams)
    assert np.max(np.ptp(p[:,:,0],axis=1))<1.e-7
    end = parameter(p,k,nose_frame(c))
    at = parameter(p,k,c.front-950.)
    t = np.unique(np.r_[k[k<end],at,end])
    loc = basis(k,t)[0]@p[:,0,0]
    n = np.maximum(np.ceil(np.abs(np.diff(loc))/1.5),24).astype(int)
    u = np.r_[np.concatenate([np.linspace(a,b,count,endpoint=False)
              for a,b,count in zip(t[:-1],t[1:],n,strict=True)]),end]
    b = basis(k,u)[0]
    grid = (b@p.reshape(len(p),-1)).reshape(len(u),32,3)
    x = grid[:,0,0]
    start = np.argmin(x)
    x = x[start:]
    surf, kappa = section_curve(grid[start:,:,1:])
    low,high = surf[:,:,0].min(axis=1), surf[:,:,0].max(axis=1)
    width = surf[:,:,1].max(axis=1)
    stats = margins(c,x,width,low,high)
    r = 1./np.max(kappa,axis=1)
    aft = u[start:]>=at
    i = np.argmin(r[aft])
    # Earlier non-convex sections may have several local extrema.
    if np.min(kappa[aft])>0.:
        stats['flankAngleDeg']=flank_angle(grid[start:][aft,:,1:])
    stats.update(sections=len(x), samples=kappa.shape[1], minimumCurvaturePerM=kappa.min()*1.e3,
                 radius950=r[aft][i], limitingXF=x[aft][i]-c.front, radiusXA=r[-1])
    return stats


def nose_faces(c, block, normals, max_index):
    v,f=block
    tri=v[f]
    vectors=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    size=np.linalg.norm(vectors,axis=1)
    mask=(tri[:,:,0].max(axis=1)<nose_frame(c))&(f.max(axis=1)<max_index)
    # Winding is checked against the derivative, even on the returning
    # inner wall of the duct. The end closure has an independent fan.
    dot=np.einsum('ij,ij->i',vectors[mask],normals[f[mask]].mean(axis=1))
    return dict(faces=int(mask.sum()),zero=int(np.sum(size==0)),reversed=int(np.sum(dot<=0.)),
                minAreaMM2=round(float(.5*size[mask].min()),7))


def tessellated(c, part, verts):
    # The entire installable block is measured, not a rounded copy of
    # the ideal curve. Crop at the actual XA by linear interpolation.
    shape=sample(part)[0].shape
    # The lining changes material along the recess. Its shared ring
    # is emitted by both strips in part_mesh. Discard only the repeat.
    count=shape[0]+len(part.lining)
    rings=verts[:count*shape[1]].reshape(count,*shape[1:])
    if part.lining:
        skip=[n*part.data[1]+i+1 for i,(n,_) in enumerate(part.lining)]
        for j in skip:
            assert np.max(np.abs(rings[j-1]-rings[j]))<=.125
        rings=np.delete(rings,skip,axis=0)
    assert rings.shape==shape
    assert np.ptp(rings[:,:,0],axis=1).max()<=.125
    rings=rings[np.argmin(rings[:,0,0]):]
    x=rings[:,:,0].mean(axis=1)
    a=nose_frame(c)
    right=np.searchsorted(x,a)
    if x[right]>a:
        tip=rings[right-1]+(rings[right]-rings[right-1])*((a-x[right-1])/(x[right]-x[right-1]))
        rings=np.concatenate((rings[:right],tip[None]))
    else:
        rings=rings[:right+1]
    stats=margins(c,rings[:,:,0].mean(axis=1),rings[:,:,2].max(axis=1),
                  rings[:,:,1].min(axis=1),rings[:,:,1].max(axis=1))
    stats.update(sections=len(rings),samples=shape[1])
    return stats



# Phase 29 installed non-mirror geometry. A controlled rollback of this
# pass must give these exact byte streams before earlier audits are replayed.
FROZEN = {
    'W17': '9b97abbc1212076a5d28722ccdf02dde16d6668dfee78aaf8fd809e0e6da7e36',
    'SF-26': '2ab47db3ce914f1781c3a7e28616dc5efeeacce148e53e8389ff50a5bbc6c4a2',
    'MCL40': '9da8b828c95a80b027f9139f9a51caf2a366b1da06a8a20d8bf321728ccff5c4',
    'RB22': 'a39281ab28acdb34a2caecc5a3e48682c291dbdbb70aeaea375273416fba40e1',
    'AMR26': '9fc60859ece906e7a16afd011734bb9f6f3f3c91cd568aed1cfeee7f4b092b15',
    'A526': '70b8c868c6daa1c54ef735dacf15ef5bb38643fb684481c02dc34495ae2e93ff',
    'FW48': '7d76c7c481cf2e914ea58385020162eb30c085b154459aef2b2b477d1d413c10',
    'VCARB-03': '04d2250fd8347fea058c73667ff8e43493b1005e0542e3c6ac90b3284ae557c3',
    'VF-26': '1be61b67acb19bcf5ba3883704c8e5bbb625dac24cfa8024d57521b3a5640ae8',
    'R26': 'c6b253cd299fca8df8772fea7e5c9425b023836cdc462ab91c74cc01c6c22f48',
    'MAC-26': '1a4fbabd2a20308891a3848cb7645661ef1257baff8e9871e51b4e0d228ffcf2',
}

ROOT_COVERS=frozenset(('Rocker fairing','Wishbone root fairing'))


def check_cover(c,p,q):
    """Lock the buried datum and outlet on the ten sleeves, the last two rows on W17."""
    if p.name not in ROOT_COVERS:return
    assert p.group==q.group==p.material==q.material==0
    if c.id!='mercedes':
        assert not (p.lining or q.lining)
        assert p.kind==q.kind=='skin' and p.data[1:]==q.data[1:]==(3,2)
        a,b=p.data[0],q.data[0]
        assert a.shape==b.shape==(6,12,3) and np.array_equal(a[0],b[0])
        assert np.max(abs(a[-1].mean(0)-b[-1].mean(0)))<1.e-7
        assert np.ptp(b[-1,:,2])>.1 and np.max(abs(a-b))<32.
        return
    assert not p.lining and q.lining==((6,18),)
    assert p.kind==q.kind=='skin' and p.data[1:]==(3,2) and q.data[1:]==(2,2)
    assert q.data[0].shape==(10,12,3) and p.data[0].shape==(6,12,3)
    assert np.array_equal(p.data[0][-2:],q.data[0][-2:])
    xyz=sample(q)[0]
    split=161.+11./12. if p.name=='Rocker fairing' else 162.+5./6.
    assert np.allclose(abs(xyz[12,:,2]),split,rtol=0.,atol=1.e-6)
    assert np.ptp(xyz[12,:,0])>38. and xyz[:,:,0].max() < -1300.


LOCAL = {*ROOT_COVERS,NOSE, LEG, SHOE, 'Pitot sensor', 'Pitot stem', 'Pitot bore rim',
         'Pitot socket sleeve', 'Pitot aerial tip', 'Aerial socket',
         'Telemetry whisker', 'Instrument mast collar', 'Nose access lid seal',
         'Nose grille blade', 'Flush adjuster socket', 'Flush adjuster bezel',
         'Nose quarter turn retaining ring', 'Nose quarter turn cup',
         'Nose quarter turn screw land', 'Central flap housing',
         'Flap actuator', 'Actuator collar', 'Halo', 'Halo post',
         'Halo fairing', 'Nose camera', 'Camera window'}
PROBE_BITS={'Pitot sensor','Pitot aerial tip','Pitot bore rim','Pitot socket sleeve'}


def sequence(pieces,skip_lower=False):
    """Hash the entire ordered assembly. Align only the four pieces of an extra arm."""
    from track_endplate_check import digest
    mark=sha256()
    kept=[]
    drop=set(PROBE_BITS) if skip_lower else set()
    for p in pieces:
        if not p.name.startswith('Mirror '):
            digest(mark,p,*part_mesh(p))
        if p.name in drop:
            assert p.group==0
            drop.remove(p.name)
        else:
            kept.append(p)
    assert not drop
    return kept,mark


def pair(c,old,pieces):
    """Retain complete digests, align the changed probes and crown vanes separately."""
    extra=c.id=='mclaren'
    removed=c.id=='rb'
    left,a=sequence(old,removed)
    right,b=sequence(pieces,extra)
    vanes=[p for p in right if p.name==RAIL]
    assert len(vanes)==(2 if c.id in RAILS else 0)
    assert not any(p.name==RAIL for p in left)
    added=Counter(sorted(PROBE_BITS) if extra else [])
    if vanes:
        first,second=vanes
        assert all(p.group==6 and p.material==0 and p.kind=='skin'
                   and p.data[0].shape==(12,16,3) for p in vanes)
        twin=np.roll(first.data[0][:,::-1]*[1.,1.,-1.],1,axis=1)
        assert np.array_equal(second.data[0],twin)
        added[RAIL]=2
        right=[p for p in right if p.name!=RAIL]
    assert len(left)==len(right)
    return zip(left,right,strict=True),a,b,added




def previous(c):
    from track_body import race_parts
    from track_wheels import mount
    return mount(race_parts(c,prior_nose=True))


def replay_nose(c, pieces):
    old=previous(c)
    pairs,a,b,changed=pair(c,old,pieces)
    for p,q in pairs:
        assert (p.group,p.name,p.material)==(q.group,q.name,q.material)
        v,f=part_mesh(p)
        w,g=part_mesh(q)
        if np.array_equal(v,w) and np.array_equal(f,g):
            continue
        assert p.name in LOCAL and p.group in (0,1,6), (c.id,p.name,p.group)
        check_cover(c,p,q)
        if p.name==NOSE:
            # No drift in the aft tub.
            assert np.array_equal(p.data[0][-4:],q.data[0][-4:])
        if p.name==LEG and c.id=='mercedes':
            before=p.data[0]
            after=q.data[0]
            assert np.array_equal(before[4:],after[4:])
            assert np.array_equal(before[:,:,1:],after[:,:,1:])
            dx=after[:,:,0]-before[:,:,0]
            assert np.min(dx)>=0. and np.max(dx)<=4.000001
            np.testing.assert_allclose(dx[:4].max(axis=1),[4.,3.8,2.48,.92],atol=1.e-5)
        changed[p.name]+=1
    assert a.hexdigest()==FROZEN[c.code.replace(' ','-')]
    assert all(changed[name]==2 for name in ROOT_COVERS)
    assert changed[NOSE]==1 and a.digest()!=b.digest()
    assert changed['Halo']==changed['Halo post']==changed['Halo fairing']==1
    assert changed[LEG]==changed[SHOE]==(0 if c.id in ('mclaren','aston_martin') else 2)
    return old,dict(prior=a.hexdigest(),current=b.hexdigest(),changed=dict(changed),
                    removed=sorted(PROBE_BITS) if c.id=='rb' else [],
                    locked=len(pieces)-sum(changed.values()),pieces=len(pieces))


def rounded(row):
    return {k: int(v) if k in ('sections','samples') else round(float(v),5)
            for k,v in row.items()}


# Local profile readings on the first two Bahrain contact sheets. Relative
# to the height of the existing tip mark. X follows the tip of each model
# to isolate the return shape. Use the absolute registration separately.
# Readings at 1.5, 4, 8, 13 and 19 px, upper edge then lower edge. The
# lower outline can overlap the jack, wing or endplate, especially on A526.
EDGE = {
    'williams': ((0, -1, -2, -5, -7), (2, 4, 5.5, 7, 8)),
    'haas': ((-0.5, -2, -3.5, -5, -7), (4, 6.5, 8.5, 10, 12)),
    'audi': ((-2.5, -3.8, -4.5, -6.5, -9.5), (1.8, 3.5, 5, 6.5, 8)),
    'cadillac': ((-1.1, -2.4, -3.5, -5.9, -8.5), (4, 6.5, 8, 9.5, 10)),
    'redbull': ((-1.5, -2, -3, -4.5, -7), (4.5, 6.8, 9, 10.3, 12)),
    'alpine': ((-4.5, -7, -10, -13, -15), (1.8, 3.1, 4.5, 4.6, 5.6)),
    'rb': ((-3, -5, -7, -9, -11), (1.1, 2, 4, 5, 6)),
    'ferrari': ((-1.8, -3.5, -4.5, -6, -8), (4, 5, 6, 7, 8)),
}
EDGE_X = [1.5,4.,8.,13.,19.]


def lip(c, side, net):
    from geometry import axial
    from registration import lens
    uv,o,_,_=lens(c,side)
    p=(axial(len(net),12)[0]@net.reshape(len(net),-1)).reshape(-1,32,3)
    q=periodic(32,2)[0]@p[p[:,0,0]<c.front-630.]
    xy=q@uv.T+o-np.array(side['points'][0])
    tip=xy[:,:,0].max()
    scan=tip-np.array(EDGE_X)
    first=np.full(len(scan),np.inf)
    last=-first
    # Both families of isoparametric lines, to include the inlet lip.
    for left,right in ((xy[:-1],xy[1:]),(xy,np.roll(xy,-1,axis=1))):
        i,j,k=np.where((left[:,:,0,None]>scan)!=(right[:,:,0,None]>scan))
        u=(scan[k]-left[i,j,0])/(right[i,j,0]-left[i,j,0])
        hits=left[i,j,1]+u*(right[i,j,1]-left[i,j,1])
        np.minimum.at(first,k,hits)
        np.maximum.at(last,k,hits)
    assert np.all(last>first)
    edges=np.stack([first,last])
    return dict(tipDx=round(float(tip),4), outlinePx=edges.round(4).tolist(),
                localMAE=round(float(np.abs(edges-EDGE[c.id]).mean()),4))


def stroke(c, parts, layer):
    """Check both ends of the on-axis sliding rods in their own guides."""
    from track_bridge_check import levels,scene_for
    from white_kinematics import fore,hinge_transform
    lo,hi,_,_=fore(c,1)
    shell=scene_for(parts,layer,{NOSE})
    sleeves=scene_for(parts,layer,{'Central flap housing'})
    result=[]
    for row in parts:
        if row[0].name!='Flap actuator':
            continue
        shape=sample(row[0])[0].shape
        ring=row[layer][0][:np.prod(shape[:2])].reshape(shape)
        z=ring[:,:,2].mean()
        # FW48 and MAC-26 have a fixed centre section between their
        # movable half-wings. Inspect the installed guide and its seating
        # once. The rig does not rotate this central attachment.
        rotating=lo<=abs(z)<hi
        side=-1 if z<-.001 else 1
        _,_,axis,vector=fore(c,side)
        u=np.linspace(0.,1.,21)[:,None,None]
        rod=ring[0]*(1.-u)+ring[-1]*u
        positions=[]
        for angle in (np.linspace(0.,3.35,25) if rotating else (0.,)):
            rot,t=hinge_transform(axis,vector,np.radians(-angle))
            positions.append(rod@rot.T+t)
        q=np.vstack(positions)
        # levels() sends vertical rays in both directions. Always give
        # it its own buffer, also for a float32 input from a CAD reader.
        belly,_=levels(shell,q.copy())
        land,stop=levels(sleeves,q.copy())
        y=q[:,:,1]
        depth=np.minimum(y-land,stop-y).reshape(len(positions),len(u),-1)
        engaged=depth[:,-1].min(axis=1)
        gap=(belly-y).reshape(len(positions),-1).min(axis=1)
        assert np.max(gap)<200. and min(engaged.min(),gap.min())>.4,(c.id,layer,engaged,gap)
        result.append(dict(side=side,angles=len(positions),degrees=3.35 if rotating else 0.,
                           samples=len(positions)*len(u)*shape[1],
                           clearanceMM=gap.round(4).tolist(),overlapMM=engaged.round(4).tolist()))
    return result



def photo(c, a, b):
    from nose_registration import Fit, side_errors
    obj=Fit(c)
    side=next(r for r in json.loads((HERE/'bahrain.json').read_bytes())['studies']
              if r['id']==c.id)
    def project(net):
        return dict(obliquePx=round(float(np.abs(obj.errors(net)).mean()),5),
                    sidePx=round(float(side_errors(c,side,net).mean()),5))
    result=dict(points=len(obj.p), original=project(obj.original()),
                prior=project(a.data[0]), current=project(b.data[0]))
    if c.id in EDGE:
        result['return']=dict(distances=EDGE_X,readings=EDGE[c.id],
                              prior=lip(c,side,a.data[0]),current=lip(c,side,b.data[0]))
    return result


# Frozen immediately before this underside pass. Hash ordered meshes for
# the whole car, excluding the separately audited mirrors. A526 includes
# the rounded lip already present in the authoring sources.
BEFORE_KEEL = {
    'W17': '7eeb9bda5bf573b72e969e0f64313f647080057e13123b7130e7d2cb6e7e6bae',
    'SF-26': '1d363ddd2451fdf4d5dcd18553cd42c394198621b0ab46050ea09bb613005fbb',
    'MCL40': 'e511aa900545637c6da858d7a1728e1913ec548c82f511cb84020bdc2d901431',
    'RB22': 'd4c3ff3de6682d907be47bc1ce659dc9b51e1f9948b706755f985bf8cd64f1a2',
    'AMR26': '1812d1d503f85663bc0e32f42395b25d4059a3b92fe1162f998a4da9559b9bd6',
    'A526': '821f0d680e15bc716fe3faa2c6ecf10d70ade25e2643a4e71a21bec3c7849040',
    'FW48': '50f2c2795e41c954ecc8eff1388a2b1c4d0430cec247bd60f7f9d613503e14cb',
    'VCARB-03': '3c003baaeef11d532fbab5cf5e116004d4fd4983539bfb3e798571889c542ef5',
    'VF-26': 'fb2c7b59df689b8d6c315317216bbbaa244f2a7ea14e3a25b84845d715b624f1',
    'R26': '3d80a6bec95043a407d1194d69a12d41707ad06238b728cff9ad64a91c1f87e3',
    'MAC-26': 'ae51fe127f04686dc9010f197ae3ee3178da21a61836193fd3421bf3300fe10c',
}
STATIONS=(5.,15.,35.,70.,100.,160.,235.,300.)
FRACTIONS=(0.,.68,.85)


def prior_keel(c):
    from track_body import race_parts
    from track_wheels import mount
    return mount(race_parts(c,prior_keel=True))


def depths(net, *, sections=None):
    """Exterior thickness, including outboard shoulders, excluding the duct wall.

    Work along the two halves of each convex section. Start on the exterior
    branch after the inlet. At 5 mm and farther aft all rays clear the lip.
    """
    from geometry import axial
    a=axial(len(net),40)[0]
    x=a@net[:,0,0]
    start=np.argmin(x)
    x=x[start:]
    xs=x[0]+np.array(STATIONS)
    seg=np.searchsorted(x,xs)
    assert min(seg)>0 and max(seg)<len(x)
    t=((xs-x[seg-1])/(x[seg]-x[seg-1]))[:,None]
    rows=a[start+seg-1]*(1.-t)+a[start+seg]*t
    r=(rows@net.reshape(len(net),-1)).reshape(len(rows),-1,3)
    if sections is not None:
        # These are the actual mounted sections, after seating the nose on
        # the assy. Rebuilding an isolated shell loses up to 2.94 mm here.
        # Save the periodic cubic controls in transverse / height order.
        # The original X stations are identical on both versions.
        assert r.shape==(len(STATIONS),32,3)
        assert np.max(np.abs(r[:,:,0]-xs[:,None]))<1.e-7
        sections.extend(r[:,:,[2,1]].round(5).tolist())
    rings=periodic(net.shape[1],8)[0]@r
    mid=rings.shape[1]//2
    result=[]
    for row in rings:
        z=row[:,2].max()*np.array(FRACTIONS)
        upper=np.interp(z,row[mid::-1,2],row[mid::-1,1])
        lower=np.interp(z,np.r_[row[mid:,2],row[0,2]],np.r_[row[mid:,1],row[0,1]])
        result.append(upper-lower)
    return np.stack(result)


# X offset of the local search window, Y offsets of three photograph
# rows, measured horizontal distances behind the visible tip in pixels.
# The three pairs with a protected foot use the independent bridge survey.
_FOOT_EDGE = {
    'ferrari': (4, (12, 14, 16), (2.8344, 2.7352, 2.9856)),
    'redbull': (6, (13, 15, 17), (5.5449, 5.3947, 5.3062)),
    'alpine': (15.5, (8, 10, 12), (14.3028, 14.4623, 14.7729)),
    'williams': (16.5, (10, 12, 13), (15.9661, 15.6929, 15.5702)),
    'rb': (2.5, (5, 8, 11), (2.113, 2.0727, 2.0635)),
    'haas': (39, (16, 18, 20), (38.4036, 38.2329, 38.7126)),
    'audi': (24, (10, 11, 12), (25.2853, 24.4924, 24.2629)),
    'cadillac': (17, (13, 15, 17), (17.1962, 17.0884, 17.0792)),
}


def setbacks(c, side, rows, index):
    """Tip to exposed front leg, measured along the image X axis."""
    from registration import lens
    uv,origin,*_=lens(c,side)
    offset=origin-side['points'][0]
    _,levels,_=_FOOT_EDGE[c.id]
    top=next(r[index][0] for r in rows if r[0].name==NOSE)
    front=(top@uv[0]).max()+offset[0]
    reference=np.mean(EDGE[c.id],axis=0)
    part=next(r[0] for r in rows if r[0].name==NOSE)
    q=np.array(lip(c,side,part.data[0])['outlinePx'])
    # The stationary chassis is at a different ride height from the
    # on-track image. Register once on the mid-height at 4 px behind
    # the apex, without using any pixels of the leg.
    dy=float(q[:,1].mean()-reference[1])
    result=[]
    for item in rows:
        p=item[0]
        if p.name!=LEG:
            continue
        v,f=item[index]
        xy=v@uv.T+offset
        left=xy[np.ravel(f)]
        right=xy[np.roll(f,-1,axis=1).ravel()]
        sample=[]
        for y in levels:
            y+=.5+dy
            hit=(left[:,1]>y)!=(right[:,1]>y)
            a,b=left[hit],right[hit]
            x=a[:,0]+(b[:,0]-a[:,0])*(y-a[:,1])/(b[:,1]-a[:,1])
            sample.append(front-x.max(initial=-np.inf))
        result.append(sample)
    assert len(result)==2
    line=np.min(result,axis=0)
    assert np.isfinite(line).all(),(c.code,line)
    return line,dy


def read_edge(image,side,c):
    from scipy.ndimage import gaussian_filter1d
    window,ys,observed=_FOOT_EDGE[c.id]
    grey=np.array(image.convert('L'),float)
    cx,cy=side['points'][0]
    ref=round(cx-window)
    readings=[]
    for offset in ys:
        gradient=np.diff(gaussian_filter1d(grey[cy+offset],.64))
        x=int(np.argmax(gradient[ref-4:ref+4])+ref-4)
        a,b,d=gradient[x-1:x+2]
        assert b>24. and a-2.*b+d<0.,c.code
        peak=x+1.+np.clip(.5*(a-d)/(a-2.*b+d),-.5,.5)
        readings.append(round(float(cx-peak),4))
    assert list(observed)==readings,(c.code,observed,readings)
    return readings


def validate_edges(folder):
    from PIL import Image
    spec=json.loads((HERE.parent.parent/'assets_ref'/'index.json').read_bytes())['teams']
    sides={s['id']:s for s in json.loads((HERE/'bahrain.json').read_bytes())['studies']}
    for c in GRID:
        if c.id not in _FOOT_EDGE:
            continue
        row=spec[c.id]['profile']
        path=folder/row['file']
        assert sha256(path.read_bytes()).hexdigest()==row['sha256']
        w,h=row['frame']
        y=(row['row']-1)*h
        with Image.open(path) as raw:
            image=raw.crop((0,y,w,y+h)).convert('RGB')
            print(c.code,read_edge(image,sides[c.id],c),flush=True)


def underside(c, after, rows):
    code=c.code.replace(' ','-')
    previous=prior_keel(c)
    key=sequence(previous)[1].hexdigest()
    assert key==BEFORE_KEEL[code],(code,key)
    old=next(p for p in previous if p.name==NOSE)
    a,b=old.data[0],after.data[0]
    assert np.array_equal(a[:,:,0],b[:,:,0])
    assert np.array_equal(a[a[:,0,0]>=c.front],b[b[:,0,0]>=c.front])
    old_rings,new_rings=[],[]
    before=depths(a,sections=old_rings)
    current=depths(b,sections=new_rings)
    assert min(before.min(),current.min())>0 and (current-before)[:7,0].max()>1.
    result=dict(previous=key,stationsMM=STATIONS,halfWidths=FRACTIONS,
                beforeMM=before.round(4).tolist(),afterMM=current.round(4).tolist(),
                sections=dict(basis='periodic cubic ZY mm',before=old_rings,after=new_rings))
    if c.id not in _FOOT_EDGE:
        for p,q in zip([p for p in previous if p.name in (LEG,SHOE)],
                       [r[0] for r in rows if r[0].name in (LEG,SHOE)],strict=True):
            assert p.name==q.name and np.array_equal(p.data[0],q.data[0])
        result['support']='locked'
        return result
    side=next(s for s in json.loads((HERE/'bahrain.json').read_bytes())['studies'] if s['id']==c.id)
    prior=[]
    for p in previous:
        if p.name in (NOSE,LEG):
            v,f=part_mesh(p)
            prior.append((p,(v[:,:3],f)))
    _,ys,obs=_FOOT_EDGE[c.id]
    stats=dict(rows=ys,observed=obs)
    for name,parts,index in [('before',prior,1),('after',rows,1),('mobile',rows,2)]:
        line,dy=setbacks(c,side,parts,index)
        stats[name]=dict(offsetY=round(dy,5),x=line.round(5).tolist(),
                         mae=round(float(np.abs(line-obs).mean()),5))
    for label in ('after','mobile'):
        assert stats[label]['mae']<stats['before']['mae'],(code,stats)
    result['support']=stats
    return result


def entry(c, compact):
    from assembly import specific
    parts=specific(c)
    old,trace=replay_nose(c,parts)
    before=next(p for p in old if p.name==NOSE)
    rows=portion(mobile(c,parts),compact,extra={'Central flap housing'})
    rods={}
    if any(p.name=='Central flap housing' for p,*_ in rows):
        for layer,key in enumerate(('source','mobile'),1):
            rods[key]=stroke(c,rows,layer)
    after,source,installed=next(row for row in rows if row[0].name==NOSE)
    prior=section_report(c,before)
    final=section_report(c,after)
    native=tessellated(c,after,source[0])
    phone=tessellated(c,after,installed[0])
    shape=sample(after)[0].shape
    limit=(shape[0]+len(after.lining))*shape[1]
    normals=part_mesh(after)[0][:,3:6]
    faces={label:nose_faces(c,block,normals,limit)
           for label,block in [('source',source),('mobile',installed)]}
    for test in faces.values():
        assert test['zero']==test['reversed']==0 and test['minAreaMM2']>0., (c.code,test)
    for s in [final,native,phone]:
        assert min(s[k] for k in ('reach','clearanceFront','minimumCover','side','keel','crown'))>.25,(c.id,s)
    assert final['flankAngleDeg']<.0001
    assert final['radius950']>=20. and final['radiusXA']>=45. and final['minimumCurvaturePerM']>0.
    assert final['minimumCover']>=prior['minimumCover']
    return dict(xf=c.front,xa=nose_frame(c),assembly=trace,rods=rods,faces=faces,
                prior=rounded(prior),
                mould=rounded(final),source=rounded(native),mobile=rounded(phone),
                underside=underside(c,after,rows),observed=photo(c,before,after))


def main(track):
    assert TRACK
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    def stamp(filename):
        return sha256((HERE/filename).read_bytes()).hexdigest()
    result=dict(mesh=sha256(raw).hexdigest(), stations=stamp('track_nose_volume.py'),
                inspection=stamp('track_nose_check.py'), xc=XC, ground=GROUND,
                scope='Section C 21, C3.7.1, RV-NOSE and RS-NOSE. Estimated datums. '
                      'Sampled exterior only. Neither a legality check nor a fabrication tolerance.',
                units='mm, except curvature in 1/m. Oblique pixels at 768x432 and side pixels at 1200 wide.',
                undersideScope='Offsets behind each nose apex. Side view registered at 4 px behind its tip. '
                                'Three scanlines per visible post, fitting data, independent oblique brackets '
                                'in Bridges.json. Thickness from the spline envelope, ignoring the inlet bore.',
                cars={})
    for i,c in enumerate(GRID):
        row=entry(c,read_block(raw,i+1))
        result['cars'][c.code.replace(' ','-')]=row
        print(c.code,row['prior']['minimumCover'],'->',row['mould']['minimumCover'],
              ' / ',row['mobile']['minimumCover'],'mm',row['mould']['radius950'],
              row['mould']['radiusXA'],flush=True)
    (track/'Checks'/'NoseVolume.json').write_text(
        json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf8')


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('track',type=Path)
    ap.add_argument('--reference',type=Path,help='Optional local directory of original side photographs')
    arguments=ap.parse_args()
    if arguments.reference:
        validate_edges(arguments.reference)
    main(arguments.track)
