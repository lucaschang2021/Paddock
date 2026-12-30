"""Projection of the reversible STEP changes into the live Track geometry."""
from dataclasses import replace
import os
import numpy as np
from geometry import Piece,sample,unit,section_parameters
from forebody_rim import CROWN,exchange as rims

FRONT={'W17','MCL40','AMR26','RB22'}
ALLOWED=frozenset({'Diffuser fence','Carbon floor','Floor foot','Active rear flap','Rear wing main plane',
        'Lower rear flap','Diffuser sidewall','Active rear flap shoulder','Tyre slot leaf','Flap Gurney',
        'Lower rear flap shoulder','Corner ear','Corner winglet','Intake upper flick',
        'Crash box','First flap','Main plane','Trim flap','Split bib','Slot flange','Floor leading edge vane',
        'Flap anchor seat','Mirror underplane','Junction fairing','Outer edge wing','Onboard camera',
        'Rain light','RIS optical well','Louvre bed','Tyre wake board'})
# The rear links used to be common to the entire field. Moving the seats
# changes the load line of each constructor and the opening in its duct wall.
REAR=frozenset(('Rocker mounting lug','Push rod','Damper link ferrule',
                'Rod end locknut','Rod end boot','Rod end spindle'))

def per_car(p):
    if p.group!=0:return False
    if p.name in REAR:return True
    # Only the lower aft fence is milled for the new fork.
    if p.name=='Brake duct fence'and p.kind=='skin':
        points=p.data[0]
        return points[:,:,0].min()>1000. and points[:,:,1].mean()<370.
    return False


def face(car,pieces):
    code=car.code.replace(' ','-')
    updated=rims(car,pieces,CROWN[code])
    if code in FRONT:
        from forebody_front_package import revision
        updated=revision(car,updated)
    return updated

def resample(p,limit=.06):
    if (p.name not in ALLOWED or p.kind!='skin' or p.seams or p.lining or p.section_samples
            or p.group in (3,4)):return p
    ctrl,steps,around=p.data
    if around<2:return p
    xyz,n,cap=sample(p)
    # A point is eligible only between successive original B-spline knots.
    # Dropping it must preserve position and tangent across every section.
    candidates=np.arange(1,xyz.shape[1],2)
    candidates=candidates[candidates%around!=0]
    before,after=candidates-1,(candidates+1)%xyz.shape[1]
    a,b,c=(xyz[:,i]for i in (before,candidates,after))
    d=c-a
    f=np.clip(((b-a)*d).sum(-1)/np.maximum((d*d).sum(-1),1.e-14),0.,1.)[...,None]
    predicted=unit(n[:,before]*(1.-f)+n[:,after]*f)
    distance=np.linalg.norm(a+f*d-b,axis=2).max(0)
    angular=np.linalg.norm(predicted-n[:,candidates],axis=2).max(0)
    drop=candidates[(distance<limit)&(angular<.019)]
    if not len(drop):return p
    kept=np.ones(xyz.shape[1],bool)
    kept[drop]=False
    # The original basis function and parameter doubles are retained.
    u=section_parameters(len(ctrl[0]),around)[kept]
    other=tuple(float(x)for x in u if x%1.)
    out=replace(p,data=(ctrl,steps,1),section_samples=other)
    pos,nn,closed=sample(out)
    assert closed==cap and np.max(abs(xyz[:,kept]-pos))<1.e-8 and np.max(abs(n[:,kept]-nn))<1.e-7
    return out

def mantle(car, parts):
    """Apply the new W17 control rows before either machining pass."""
    if car.code!='W17' or os.environ.get('ATELIER_BODY_PASS')!='surface':
        return parts
    from forebody_mantle import changes
    shaped=parts.copy()
    for index, new in changes(parts).items():
        shaped[index]=new
    return shaped


def rear_set(car, shaped):
    from forebody_axle import axle
    changes=axle(car,shaped)
    if car.code=='W17' and os.environ.get('ATELIER_BODY_PASS')=='surface':
        from forebody_live_seats import fit_lattice
        assert changes[171][1].name=='Engine cowling'
        fit_lattice(*changes[171][2])
    return changes


def installed(car,parts,changes=None):
    from forebody_axle import axle
    parts=mantle(car,parts)
    full=face(car,parts)
    if os.environ.get("ATELIER_BODY_PASS")=="surface":
        from forebody_live_mesh import fitted
        full=fitted(car.code.replace(" ","-"),full)
    # The MCL40 shoulder is a single skin right back to the rear
    # rockers. Lower its forward poles before milling the original
    # shaft pocket. Fitting a second uncut skin here would bury the link.
    if os.environ.get('ATELIER_BODY_PASS')=='surface' and car.code=='MCL40':
        from forebody_heel_live import guides
        changes=axle(car,guides('MCL40',parts))
    elif changes is None:changes=rear_set(car,parts)
    for idx,(_,piece,(verts,indices)) in sorted(changes.items()):
        assert np.all(verts[:,6]//32==piece.group)
        # Each mesh retains the original material index per triangle, including
        # the unpainted inner faces of the cooling shoulders and mounting holes.
        item=Piece(piece.name,piece.group,piece.material,'installed',(verts,indices))
        if idx==len(full):full.append(item)
        else:
            assert full[idx].name==item.name and full[idx].group==item.group
            full[idx]=item
    assert len(full)==len(parts)+12
    full=[resample(item)for item in full]
    if os.environ.get('ATELIER_BODY_PASS')=='surface':
        from forebody_live_seats import cockpit
        from forebody_heel_live import finish
        code=car.code.replace(' ','-')
        if code=='RB22':
            # Machine the signed Halo-foot pockets after forming the
            # downwash surface, keeping the original cutting tools.
            from forebody_rb_flank import apply as sideboxes
            full=sideboxes(car,full)
        if code=='VCARB-03':
            from forebody_vcarb_arch import installed as forward_stays
            full=forward_stays(car,full)
        if code=='A526':
            from forebody_tcam import apply as instrument
            full=instrument(car,full)
        layout=full
        full=cockpit(car,layout,parts)
        full=finish(code,parts,layout,full)
        if car.id=='redbull':
            from forebody_wake_live import installed as wake
            full=wake(car,full)
        elif code=='SF-26':
            from forebody_stays import equip
            full=equip(full)
        # Machine the upper junction separately. Keep the previous
        # camera seats, beam and lower datum intact.
        from forebody_brow_live import fit as fit_brow
        full=fit_brow(code,parts,layout,full)
        # Use the same analytic guides as the independent STEP components.
        from forebody_cowl import pair
        if code=='VF-26':
            from forebody_vf_return import pair as short_returns
            full.extend(short_returns(layout))
            from forebody_inlet import apply as install_inlets
            full=install_inlets(full)
        else:
            full.extend(pair(code,layout))
        if code=='R26':
            from forebody_screen_live import fit
            full=fit(full)
        # Construct the small cover after indexing the original items.
        # Its pole net follows the same uncut, centre-plane post datum
        # as the STEP. Validate clearances on the installed post as well.
        from forebody_brow import BOW,POST,fillet
        from forebody_under import make
        beam=next(p for p in parts if p.name==BOW)
        post=fillet(next(p for p in layout if p.name==POST),beam,code)
        # The raked end faces have three collinear samples along each
        # straight run. Pick one apex valid on BOTH precision grids.
        full.append(replace(make(code,beam,post),packed_fan=True))
        from forebody_wall import apply as shoulders
        full=shoulders(code,full)
        from forebody_flick import installed as winglets
        full=winglets(code,full)
        if code=='A526':
            from forebody_datum_live import update
            full=update(parts,full)
            from forebody_chin import apply as terminal
            full=terminal(car,full)
            from forebody_web import apply as pillar
            full=pillar(car,full)
            from forebody_spoon import apply as main_plane
            # Project the released pole net at the installed sampling rate.
            stock=full[964]
            full[964]=replace(stock,data=(stock.data[0],3,1))
            full=main_plane(car,full)
            full[964]=replace(stock,data=(full[964].data[0],*stock.data[1:]))
        if code=='MCL40':
            from forebody_mcl_bridge import fittings as bridge
            full=bridge(full)
        from forebody_board_live import apply as blade_ends
        full=blade_ends(car,parts,full)
        if code=='W17':
            from forebody_w17_aerial import apply as telemetry
            full=telemetry(car,full)
        if code=='R26':
            from forebody_radio import apply as relocate
            from forebody_pickup import installed as single_side
            full=single_side(car,relocate(car,full))
        if code=='VCARB-03':
            from forebody_vcarb_panel import put
            full=put(car,full)
        if code=='VF-26':
            from forebody_vf_throat import FIRST,fit as inlet
            assert len(full)==FIRST
            full=inlet(full,compact=True)
        if code=='SF-26':
            from forebody_sf_arch import apply as arch
            full=arch(car,full)
        else:
            from forebody_opening import apply as opening
            full=opening(car,full)
        if code=='FW48':
            from forebody_fw_vanes import apply as tandem
            full=tandem(car,full)
        if code=='SF-26':
            from forebody_sf_vanes import apply as upper,TABS
            rates={i:full[i].data[1:] for i in TABS}
            for i in TABS:
                full[i]=replace(full[i],data=(full[i].data[0],4,2))
            full=upper(car,full)
            for i in TABS:
                full[i]=replace(full[i],data=(full[i].data[0],*rates[i]))
            from forebody_sf_pods import apply as side_pods
            full=side_pods(car,full)
        elif code=='VCARB-03':
            from forebody_vc_radius import apply as turn_lip
            full=turn_lip(car,full)
        elif code=='AMR26':
            from forebody_amr_flags import apply as lateral
            full=lateral(car,full)
    return full
