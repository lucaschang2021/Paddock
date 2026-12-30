"""Aft nose, halo and pitot repeat survey. Longitudinal stations relative to XF.

Displacement is measured in the exact axle-aligned image, independently
of the five legacy nose marks and the oblique survey. The following data
does not identify hidden surface positions or certified dimensions.
"""
import json
import os
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

os.environ.setdefault('ATELIER_SERIES','track')
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
import numpy as np
from scipy.sparse.csgraph import connected_components

from assembly import specific
from contacts import contacts, points
from edition import ASSETS, TRACK
from geometry import sample
from grid import GRID
from registration import lens
from sculpt import part_mesh
from track_body import race_parts
from track_halo import RAIL, RAILS
from track_nose_check import NOSE, LOCAL, pair, check_cover
from track_wheels import mount

HERE=Path(__file__).parent
MARKS=HERE/'forebody_points.json'
REFERENCE=json.loads(MARKS.read_bytes())
SIDES={t['id']:t for t in json.loads((HERE/'bahrain.json').read_bytes())['studies']}
HALO={'Halo','Halo post','Halo fairing'}
MOUNT='Instrument mast collar'
SECTIONS=[-1000,-818,-547,-400,-292,-145,0,160,320]

def mm(a):
    return np.asarray(a).round(4).tolist()


def before(c):
    return mount(race_parts(c,prior_root=True))


def bounds(grids,axes):
    """Both families of isoparametric lines, including the returned intake rim."""
    high=np.full(len(axes),np.inf)
    low=-high
    for xy in grids:
        for a,b in ((xy[:-1],xy[1:]),(xy,np.roll(xy,-1,axis=1))):
            j,k,i=np.where((a[:,:,0,None]>axes)!=(b[:,:,0,None]>axes))
            t=(axes[i]-a[j,k,0])/(b[j,k,0]-a[j,k,0])
            y=a[j,k,1]+t*(b[j,k,1]-a[j,k,1])
            np.minimum.at(high,i,y)
            np.maximum.at(low,i,y)
    return np.stack((high,low))


def reading(actual,observed):
    good=np.isfinite(np.asarray(observed,dtype=float))
    errors=np.array(mm(np.asarray(actual)[good]-np.asarray(observed,dtype=float)[good]))
    assert np.isfinite(errors).all() and len(errors)>0
    return dict(readings=len(errors),deltaPx=errors.tolist(),
                meanPx=round(float(abs(errors).mean()),4))


def survey(c,parts,reference):
    s=SIDES[c.id]
    uv,o,*_=lens(c,s)
    outline=sample(next(p for p in parts if p.name==NOSE))[0]
    at,ys=reference['nose'][0],reference['nose'][1:]
    samples=at+20.*np.arange(len(ys))
    crest=bounds([outline@uv.T+o],samples)[0]
    sections=bounds([outline[:,:,:2]],np.array(SECTIONS)+c.front)
    bow=[sample(p)[0]@uv.T+o-s['points'][7] for p in parts if p.name in HALO|{RAIL}]
    traces=[bounds(bow,np.array(x))[i] for i,x in enumerate(REFERENCE['bowX'])]
    heads=sorted([p.data[0]@uv.T+o for p in parts if p.name=='Pitot aerial tip'],
                 key=lambda q:q[1])
    targets=reference['signal']
    errors=heads[0]-targets[3:5]
    return dict(upper=reading(crest,ys),
                halo=reading(np.concatenate(traces),sum(reference['edge'],[])),
                probes=mm(heads),tipErrorPx=round(float(np.linalg.norm(errors)),4),
                keel=mm(sections[0]),crown=mm(sections[1]),
                depth=mm(sections[1]-sections[0]))


def join_check(c,parts):
    """Actual contact on the source surfaces, with no growth allowance."""
    group=[p for p in parts if p.name in {NOSE,MOUNT,'Nose camera','Camera window'}
           or p.name.startswith(('Halo','Pitot '))]
    n,labels=connected_components(contacts(*points(c,group),margin=0.),directed=False)
    assert n==1,(c.code,[(q.name,int(t)) for q,t in zip(group,labels)])
    return len(group)


def packaging(c,parts):
    """Check independent witnesses at the boot, shoulder and aerial, in mm."""
    from track_mould import BULKHEAD
    def chosen(names):
        return [p for p in parts if p.name in names]
    def count(group):
        return connected_components(contacts(*points(c,group),margin=0.),directed=False)[0]
    boot=chosen({MOUNT})[0]
    post=chosen({'Pitot stem'})[0]
    shell=chosen({NOSE})[0]
    assert count([post,boot])==1 and count([shell,boot])==1
    assert count([shell,post])==2
    aerial=chosen({'Aerial socket','Telemetry whisker'})
    instruments=chosen({MOUNT,'Pitot stem','Pitot sensor','Pitot aerial tip',
                        'Pitot bore rim','Pitot socket sleeve'})
    assert count(aerial+instruments)==count(aerial)+1, c.id
    dx,width,_=BULKHEAD[c.id]
    # X alone would classify a tall sloping sleeve that passes well
    # above the parting line as intersecting it. Bound the whole crown
    # across the reveal, and the actual base vertices in the X/Y plane.
    net=sample(shell)[0]
    section=np.linspace(c.front+dx-.5*width,c.front+dx+.5*width,21)
    ymax=bounds([net[:,:,:2]],section)[1].max()
    sleeve=sample(boot)[0]
    gap_x=abs(sleeve[:,:,0]-c.front-dx)-.5*width
    gap_y=sleeve[:,:,1]-ymax
    clearance=float(np.min(np.hypot(np.maximum(gap_x,0.),np.maximum(gap_y,0.))))
    assert clearance>1.,(c.id,clearance)
    ring=chosen({'Halo'})[0]
    y=ring.data[0].mean(axis=1)[:,1]
    assert np.all(np.diff(y[:len(y)//2+1])>0.)
    bow=sample(ring)[0]
    mirror=bow[::-1]*[1.,1.,-1.]
    skew=float(np.max(abs(mirror-bow)))
    assert skew<1.e-6
    rods=[p for p in chosen({'Push rod','Pull rod'}) if sample(p)[0][:,:,0].max()<0]
    assert len(rods)==2
    seats=sum(count([shell,rod])==1 for rod in rods)
    assert seats in (0,2)
    return dict(bootGapMM=round(clearance,4),armMirrorMM=round(skew,7),bladeSeats=seats,
                aerialClear=True,heelClear=True)


def verify_seats(c,a,b):
    """Do not shift the suspension or bury a previously clear pushrod."""
    rods=[p for p in b if p.name in ('Push rod','Pull rod') and sample(p)[0][:,:,0].max()<0]
    shell=next(p for p in a if p.name==NOSE)
    baseline=sum(connected_components(contacts(*points(c,[shell,r]),margin=0.),
                 directed=False)[0]==1 for r in rods)
    row=packaging(c,b)
    row['priorSeats']=baseline
    assert baseline==row['bladeSeats'], (c.code,baseline,row)
    return row


def inspect(c,old,new):
    code=c.code.replace(' ','-')
    ref=REFERENCE['cars'][code]
    pairs,a,b,edits=pair(c,old,new)
    assert ref['full']==a.hexdigest() and ref['id']==c.id
    for p,q in pairs:
        assert (p.name,p.group,p.material)==(q.name,q.group,q.material)
        v,f=part_mesh(p)
        w,g=part_mesh(q)
        if np.array_equal(v,w) and np.array_equal(f,g):
            continue
        assert p.name in LOCAL and p.group in (0,1,6), (code,p.name)
        check_cover(c,p,q)
        if p.name==NOSE:
            # Preserve all poles from the camera saddle aft, as well as nose length.
            r,t=p.data[0],q.data[0]
            assert np.array_equal(r[:,:,0],t[:,:,0])
            assert np.array_equal(r[r[:,0,0]>=-1100.],t[t[:,0,0]>=-1100.])
        edits[p.name]+=1
    assert all(edits[key]==1 for key in [NOSE,*HALO,MOUNT,'Pitot stem'])
    prior=survey(c,old,ref)
    current=survey(c,new,ref)
    # A separate same-angle hold point immediately before the junction and
    # blade work. Retain the older cockpit audit in the prior field above.
    from track_nose_check import prior_keel
    previous=prior_keel(c)
    baseline=survey(c,previous,ref)['halo']
    assert current['halo']['meanPx']<baseline['meanPx'],(code,baseline,current['halo'])
    for key in ('Halo','Halo post'):
        first=next(p for p in previous if p.name==key).data[0]
        last=next(p for p in new if p.name==key).data[0]
        if key=='Halo':
            assert np.array_equal(first[:3],last[:3]) and np.array_equal(first[-3:],last[-3:])
        else:
            assert np.array_equal(first[:2],last[:2])
    gain=np.subtract(current['depth'],prior['depth'])
    assert gain[4]>12. and gain[5]>12.,(code,gain)
    for key in ('upper','halo'):
        assert current[key]['meanPx']<prior[key]['meanPx'],(code,key,current[key])
    assert current['tipErrorPx']<prior['tipErrorPx'] and current['tipErrorPx']<2.5
    assert len(current['probes'])==(1 if ref['signal'][5] is None else 2)
    return dict(preJunction=baseline,priorHash=a.hexdigest(),currentHash=b.hexdigest(),
                changed=dict(edits),sleeveExposed=sleeve_test(old,new),
                cluster=join_check(c,new),clearance=verify_seats(c,old,new),
                prior=prior,current=current,gain=mm(gain))

def sleeve_pair(parts,shell):
    """At positive transverse station isolate two sleeves and the unchanged blades.

    Both versions use the current tub so the change in the nose shoulder
    cannot mask the comparison. Count end-ring vertices outside both solids.
    """
    from track_bridge_check import scene_for,levels
    def solid(p):
        v,f=part_mesh(p)
        return scene_for([(p,(v[:,:3],f))],1,{p.name})

    tub=solid(shell)
    def uncovered(cover,arm):
        ring=sample(arm)[0][0:1]
        assert ring.shape==(1,28,3)
        def contains(scene):
            low,high=levels(scene,ring)
            return (low<=ring[:,:,1])&(ring[:,:,1]<=high)
        return int(np.sum(~(contains(tub)|contains(solid(cover)))))

    rails=[]
    for shroud,blades in (('Wishbone root fairing',{'Upper wishbone'}),
                          ('Rocker fairing',{'Pull rod','Push rod'})):
        [cover]=[p for p in parts if p.name==shroud and p.data[0][0,0,2]>0.]
        [arm]=[p for p in parts if p.name in blades and p.data[0][0,0,0]<0.
               and 147.<p.data[0][0,:,2].mean()<150.]
        rails.append((cover,arm,uncovered(cover,arm)))
    return rails


def sleeve_test(before_parts,parts):
    shell=next(p for p in parts if p.name==NOSE)
    a,b=(sleeve_pair(group,shell) for group in (before_parts,parts))
    for (_,arm,_),(_,fixed,_) in zip(a,b,strict=True):
        assert np.array_equal(arm.data[0],fixed.data[0])
    return [[n for _,_,n in version] for version in (a,b)]


def shoulder(rows,names,*,extension=0.):
    """Vertical depth at the shell, blade insertion and sleeve exit."""
    from track_bridge_check import scene_for,levels
    from types import SimpleNamespace
    from track_nose_check import ROOT_COVERS

    def skins(name,side):
        return [i for i,(p,(v,_)) in enumerate(zip(names,rows))
                if p==name and (not side or np.sign(v[0,2])==side)]

    def check(outer,inner,k,*,exit_ring=False):
        v,f=rows[outer]
        scene=scene_for([(SimpleNamespace(name=names[outer]),(v,f))],1,{names[outer]})
        # The inboard perimeter precedes the strips. The closing cap is last.
        # Check each chord, including the periodic closing edge.
        a=rows[inner][0][-k:] if exit_ring else rows[inner][0][:k]
        # A replacement sleeve may follow the same shaft farther outboard.
        # Its runout is measured against the original end ring by the caller.
        assert len(a)==k and np.max(abs(a[:,2]))<(206 if exit_ring else 178)+extension
        deltas=np.roll(a,-1,axis=0)-a
        edge=a[:,None,:]+np.arange(4)[None,:,None]*.25*deltas[:,None,:]
        xyz=np.vstack([edge.reshape(-1,3),a.mean(axis=0)])[None]
        lo,hi=levels(scene,xyz)
        return min(np.min(xyz[:,:,1]-lo),np.min(hi-xyz[:,:,1]))

    [tub]=skins(NOSE,0)
    strut='Pull rod' if 'Pull rod' in names else 'Push rod'
    result=[]
    for side in (-1,1):
        for name in sorted(ROOT_COVERS):
            [sleeve]=skins(name,side)
            [arm]=skins(strut if name=='Rocker fairing' else 'Upper wishbone',side)
            seat=check(tub,sleeve,24)
            plug=check(sleeve,arm,28)
            end=check(arm,sleeve,24,exit_ring=True)
            assert seat>4. and plug>1. and end>3.,(side,name,seat,plug,end)
            result.append(dict(side=side,cover=name,tubMM=round(float(seat),4),
                               armMM=round(float(plug),4),endMM=round(float(end),4)))
    return result


def vane_fit(parts,index):
    """Gap at both ends, buried foot and exposed upper skin along the centreline."""
    from track_bridge_check import scene_for,levels
    hoop=scene_for(parts,index,{'Halo'})
    out=[]
    for item in parts:
        piece=item[0]
        if piece.name!=RAIL:
            continue
        shape=sample(piece)[0].shape
        surface=item[index][0][:np.prod(shape[:2])].reshape(shape)
        # The port-side copy reverses the circumferential order to keep
        # outward normals. Both centre generators survive the mirror, but
        # their +/- quarter-turn indices swap. Resolve that once per part
        # and require positive depth everywhere, without sorting each row.
        assert shape[1]%4==0
        ring=shape[1]//4
        a,b=surface[:,ring],surface[:,-ring]
        top,bottom=(a,b) if a[0,1]>b[0,1] else (b,a)
        assert np.all(top[:,1]>bottom[:,1]),'twisted crown vane'
        low,high=levels(hoop,np.stack((bottom,top)))
        clearance=bottom[:,1]-high[0]
        exposure=top[:,1]-high[1]
        joined=clearance<0.
        out.append(dict(start=float(clearance[0]),rear=float(clearance[-1]),
                        turns=int((joined[1:]!=joined[:-1]).sum()),
                        anchor=float(-clearance.min()),crown=float(exposure.min()),
                        thickness=float((top[:,1]-bottom[:,1]).min())))
    return out


def installed(c,parts,block):
    """Read the actual closed mobile triangles, including any changed diagonal."""
    from mobile_geometry import unique
    coords,indices=block
    start=0
    chosen=[]
    vanes=[]
    source=[]
    names=[]
    maximum=cast_error=quant_error=0.
    smallest=1.
    minimum_dot=1.
    for p in unique(c,parts):
        v,f=part_mesh(p)
        end=start+len(v)
        shoulder_piece=(
            p.name in ('Rocker fairing','Wishbone root fairing') or (
                p.name in ('Push rod','Pull rod','Upper wishbone') and
                147.<abs(p.data[0][0,:,2].mean())<150. and p.data[0][0,0,0]<0.))
        if shoulder_piece or p.name in HALO|{NOSE,MOUNT,RAIL} or p.name.startswith('Pitot '):
            raw=coords[start:end]
            pos=raw[:,:3].astype(float)/8.
            normal=raw[:,3:6].astype(float)/32767.
            # sculpt.combine first casts to binary32, then encode rounds
            # to eighth-mm units. Compare the installed integer words as
            # well as the total displacement against the double net.
            packed=v[:,:3].astype(np.float32)
            assert np.array_equal(np.rint(packed*8),raw[:,:3]), (c.id,p.name)
            cast_error=max(cast_error,float(np.max(abs(packed.astype(float)-v[:,:3]))))
            quant_error=max(quant_error,float(np.max(abs(pos-packed))))
            assert cast_error<=2.**-13 and quant_error<=1./16.,(c.id,p.name)
            error=np.max(np.abs(pos-v[:,:3]))
            assert error<.063 and np.max(abs(normal-v[:,3:6]))<.000016
            g=indices[(indices[:,0]>=start)&(indices[:,0]<end)].astype(int)-start
            assert g.min()>=0 and g.max()<len(pos)
            for xyz,tri,n in ((v[:,:3],f,v[:,3:6]),(pos,g,normal)):
                a,b,d=xyz[tri].transpose(1,0,2)
                vec=np.cross(b-a,d-a)
                area=np.linalg.norm(vec,axis=1)
                dot=(vec*n[tri].mean(axis=1)).sum(axis=1)
                assert np.min(dot)>0. and area.min()>0.,(c.code,p.name,area.min(),dot.min())
                smallest=min(smallest,float(area.min())*.5)
                minimum_dot=min(minimum_dot,float((dot/area).min()))
            maximum=max(maximum,float(error))
            if p.name in ('Halo',RAIL):
                vanes.append((p,(v[:,:3],f),(pos,g)))
            chosen.append((pos,g))
            source.append((v[:,:3],f))
            names.append(p.name)
        start=end
    assert start==len(coords)
    def joined(rows):
        cursor=0
        xyz=[];tri=[];tag=[]
        for i,(v,f) in enumerate(rows):
            xyz.append(v)
            tri.append(f+cursor)
            tag.append(np.full(len(f),i,'i'))
            cursor+=len(v)
        link=contacts(np.vstack(xyz).astype('f'),np.vstack(tri).astype('i'),np.concatenate(tag),margin=0.)
        n,labels=connected_components(link,directed=False)
        assert n==1,(c.code,list(zip(names,labels)))
        return sum(len(f)for v,f in rows)
    assert names.count('Halo')==names.count('Halo post')==names.count('Halo fairing')==1
    assert names.count(MOUNT)==names.count('Pitot stem')==1
    assert maximum<=cast_error+quant_error
    seats=dict(source=shoulder(source,names),mobile=shoulder(chosen,names))
    rail_report={}
    if c.id in RAILS:
        for j,layer in enumerate(('source','mobile'),1):
            tips=vane_fit(vanes,j)
            assert len(tips)==2
            for t in tips:
                assert t['turns']==2 and t['start']>2. and t['rear']>2.,(c.code,t)
                assert t['crown']>4. and t['anchor']>5. and t['thickness']>2.,(c.code,t)
            rail_report[layer]=tips
    return dict(vanes=rail_report,shoulders=seats,maxErrorMM=round(maximum,8),floatCastMM=round(cast_error,8),
                quantisationMM=round(quant_error,8),exactCoordinates=True,
                minAreaMM2=round(smallest,8),
                minNormalDot=round(minimum_dot,7),parts=len(names),sourceFaces=joined(source),
                mobileFaces=joined(chosen),probes=names.count('Pitot sensor'))


def generate(track):
    from ray_tree import read_block
    from PIL import Image
    assert TRACK
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    def stamp(file):
        return sha256(file.read_bytes()).hexdigest()
    sources=['track_halo.py','track_root.py','track_body.py','track_aperture.py',
             'running_gear.py','track_links.py','track_nose_check.py',
             'track_monocoque.py','track_root_check.py','white_roots.py','track_access.py','glb.py','track.glsl',
             'forebody_points.json','bahrain.json']
    data=dict(mesh=sha256(raw).hexdigest(),previousMesh=REFERENCE['mesh'],
              sources={name:stamp(HERE/name) for name in sources},
              sections=SECTIONS,sheets={},cars={},
              scope='Exterior photographs, not construction dimensions. '
                    'Fitted edge and pitot samples in photo pixels. '
                    'Identical axle cameras. Y up. Longitudinal stations forward of XF are negative in mm.')
    for name in ['Roots','Halos','Pitots','Seats']:
        file=track/'White'/(name+'.jpg')
        with Image.open(file) as pic:
            pic.verify()
            data['sheets'][file.name]=dict(sha256=stamp(file),size=list(pic.size))
    for index,c in enumerate(GRID):
        code=c.code.replace(' ','-')
        parts=specific(c)
        row=inspect(c,before(c),parts)
        row['installed']=installed(c,parts,read_block(raw,index+1))
        row['cad']=stamp(track/'STEP'/(code+'.step'))
        row['glb']=stamp(track/'GLB'/(code+'.glb'))
        data['cars'][code]=row
        print(code,'depth',row['gain'][4],'mm','halo',row['current']['halo']['meanPx'],
              'px','nose',row['current']['upper']['meanPx'],'px',flush=True)
    (track/'Checks'/'Forebody.json').write_text(json.dumps(data,indent=2,allow_nan=False)+'\n',encoding='utf8')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('track',type=Path)
    generate(parser.parse_args().track)
