"""Compare the installed Track buffers to the reversible 11-car assemblies.

Lengths are millimetres. The mobile grid uses +Y up. Run after sculpt.py
with all equipped, fitted and installed selectors set. The stock survey
and the unpooled STEP parts remain out of place and read-only.
"""
from argparse import ArgumentParser
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import os
import struct

import numpy as np
import trimesh
from assembly import shared,specific,offset
from compact_faces import display_faces,face_signs,INSTALLED
from forebody_axle import raw
from forebody_drive import FRONT,installed,rear_set,mantle
from forebody_rear import SEATS
from forebody_rim import CROWN
from grid import GRID
import mobile_geometry as mg
from ray_tree import read_block
from sculpt import part_mesh
from verify import geometry


def data(path):
    return json.loads(path.read_bytes())


def packed(v,f):
    src=v.astype('f')
    d=np.rint(np.column_stack((src[:,:3]*8,src[:,3:6]*32767,src[:,6]))).astype('<i2')
    faces=display_faces(d,f,src)
    return d,faces


def closed(d,f,name):
    # Use integer lattice edges after welding coincident UV and cap normals.
    ids=np.unique(d[:,:3],axis=0,return_inverse=True)[1].reshape(-1)
    span=ids[f].astype(np.int64)
    a,b=span.ravel(),np.roll(span,1,axis=1).ravel()
    key=np.minimum(a,b)*len(d)+np.maximum(a,b)
    order=np.argsort(key)
    left,right=order[::2],order[1::2]
    assert np.array_equal(key[left],key[right]) and np.all(np.diff(key[left])>0),name
    assert np.array_equal(a[left],b[right]) and np.all(a!=b),name
    assert face_signs(d,f)[0].min()>0,name
    x,y,z=d[f,:3].astype('d').transpose(1,0,2)
    return float(np.einsum('ij,ij->',x,np.cross(y,z))/(6.*8**3))


def screen(parts,block,car=None,local=None,blades=None):
    # geometry() independently evaluates the B-spline at 35 UVs per loft,
    # and matches every draw coordinate, normal, material and local index.
    row=geometry(parts,block,car)
    coords,faces=block
    cursor=triangle=0
    if blades is not None:
        assert len(blades)==len(parts) and car and mg.SURFACE
        row['boardSpans']=[]
        if car.code=='RB22':
            from forebody_rb_flank import IDS as FLANK
            row['flankSpans']=[]
        if car.code=='A526':
            from forebody_tcam import IDS as HEAD
            row['towerSpans']=[]
            from forebody_web import IDS as WEB
            row['webSpans']=[]
        from forebody_opening import ids as induction_ids, MODELS
        from forebody_sf_arch import CODE as SF, LIP
        code=car.code.replace(' ','-')
        if code==SF or code in MODELS:
            INDUCTION=[LIP] if code==SF else induction_ids(code)
            row['inductionSpans']=[]
        if code in ('SF-26','FW48','A526'):
            from forebody_vane_delta import VANES
            row['vaneSpans']=[]
        if code in ('SF-26','VCARB-03','AMR26'):
            from forebody_roll_delta import ROLL
            row['rollSpans']=[]
        if car.id=='rb':
            from forebody_vcarb_arch import LEGS as FRONT_LEGS
            from forebody_vcarb_panel import FIRST as SERVICE
            row['strutSpans']=[]
            row['serviceSpans']=[]
        if car.code=='VF-26':
            from forebody_vf_throat import IDS as HOOP
            row['ductSpans']=[]
            row['apronSpans']=[]
            row['inletSpans']=[]
            row['mirrorFeet']={}
        if car.code=='W17':
            from forebody_mantle import PANELS
            from forebody_w17_aerial import IDS as AERIALS
            row['mantleSpans']=[]
            row['aerialSpans']=[]
        if car.code=='R26':
            from forebody_radio import IDS as RADIO
            from forebody_pickup import IDS as BRACKET
            RADIO=RADIO+BRACKET
            row['radioSpans']=[]
    if local is not None:
        assert car.code in ('A526','MCL40') and len(local)==len(parts)
        if car.code=='A526':
            from forebody_datum_delta import ORDER
            spans='datumSpans'
        else:
            from forebody_mcl_bridge import BUNDLE as ORDER
            spans='bridgeSpans'
        row[spans]=[]
    for slot,p in enumerate(parts):
        v,_=part_mesh(p)
        end=cursor+len(v)
        # Pieces are disjoint contiguous ranges in the same draw.
        last=triangle
        while last<len(faces) and faces[last,0]<end:last+=1
        f=faces[triangle:last].astype('i')-cursor
        assert len(f) and f.min()>=0 and f.max()<len(v),p.name
        assert closed(coords[cursor:end],f,p.name)>0,p.name
        if car and mg.SURFACE and p.name=='Halo fairing':
            assert 'fairingSpan' not in row
            row['fairingSpan']={'vertices':[cursor,end],'triangles':[triangle,last]}
        if blades is not None and p.group==7 and p.kind=='installed' and (
                p.name in ('Tyre wake board','Wake return') or
                (car.code=='RB22' and blades[slot] in (561,572))):
            row['boardSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                          triangles=[triangle,last]))
        if mg.SURFACE and p.material==0 and (not car or 'mirrorFeet' in row):
            # Conservative triangle boxes against the FULL white mask,
            # including feather. Catches accidental paint on a neighbour
            # even if none of that neighbour's vertices is inside it.
            lo,hi=np.array([-610.,571.5,492.]),np.array([-455.,662.5,556.])
            q=coords[cursor:end,:3].astype('f')/8.
            q[:,2]=abs(q[:,2])
            if np.all(q.max(0)>=lo) and np.all(q.min(0)<=hi):
                tri=q[f]
                count=int(np.count_nonzero(np.all(tri.max(1)>=lo,axis=1)&np.all(tri.min(1)<=hi,axis=1)))
                if count:
                    assert car and p.name=='Mirror stalk' and p.group in (3,4),p.name
                    assert str(p.group) not in row['mirrorFeet']
                    row['mirrorFeet'][str(p.group)]=count
        if 'strutSpans' in row and blades[slot] in FRONT_LEGS:
            row['strutSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                          triangles=[triangle,last]))
        if 'serviceSpans' in row and blades[slot]>=SERVICE:
            row['serviceSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                            triangles=[triangle,last]))
        if 'towerSpans' in row and blades[slot] in HEAD:
            row['towerSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                          triangles=[triangle,last]))
        if 'flankSpans' in row and blades[slot] in FLANK:
            row['flankSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                          triangles=[triangle,last]))
        if 'ductSpans' in row and blades[slot] in HOOP:
            row['ductSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                         triangles=[triangle,last]))
        if 'apronSpans' in row and p.name=='Halo front return':
            assert blades[slot] in (1090,1091)
            row['apronSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                          triangles=[triangle,last]))
        if 'inletSpans' in row and p.name=='Sidepod and radiator throat':
            assert blades[slot] in (43,124) and last-triangle==16844
            row['inletSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                          triangles=[triangle,last]))
        if 'aerialSpans' in row and blades[slot] in AERIALS:
            row['aerialSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                           triangles=[triangle,last]))
        if 'inductionSpans' in row and blades[slot] in INDUCTION:
            row['inductionSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                              triangles=[triangle,last]))
        if 'vaneSpans' in row and blades[slot] in VANES[code]:
            row['vaneSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                         triangles=[triangle,last]))
        if 'rollSpans' in row and blades[slot] in ROLL[code]:
            row['rollSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                         triangles=[triangle,last]))
        if 'webSpans' in row and blades[slot] in WEB:
            row['webSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                        triangles=[triangle,last]))
        if 'radioSpans' in row and blades[slot] in RADIO:
            row['radioSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                          triangles=[triangle,last]))
        if 'mantleSpans' in row and blades[slot] in PANELS:
            row['mantleSpans'].append(dict(local=blades[slot],name=p.name,vertices=[cursor,end],
                                           triangles=[triangle,last]))
        if local is not None and local[slot] in ORDER:
            row[spans].append(dict(local=local[slot],name=p.name,vertices=[cursor,end],
                                          triangles=[triangle,last]))
        cursor,triangle=end,last
    assert len(faces)-triangle==(0 if car else 2)
    if 'mirrorFeet' in row:
        assert set(row['mirrorFeet'])=={'3','4'} and len(set(row['mirrorFeet'].values()))==1
    row['closed']=len(parts)
    return row


def envelope(c,parts):
    wheels={}
    lo,hi=0.,0.
    for item in parts:
        verts,_=part_mesh(item)
        position=np.rint(verts[:,:3].astype('f')*8)/8.
        lo=min(lo,float(position[:,2].min()))
        hi=max(hi,float(position[:,2].max()))
        if item.name=='Slick':
            x=position[:,0]
            wheels[item.group]=(float((x.min()+x.max())*.5+offset(c,item.group)),float(position[:,1].min()))
    assert sorted(wheels)==[8,9,10,11] and all(z==0. for x,z in wheels.values())
    bases=[wheels[i+2][0]-wheels[i][0] for i in (8,9)]
    assert 0<bases[0]==bases[1]<=3400. and hi-lo<=1900.,(c.code,bases,hi-lo)
    return dict(width=hi-lo,wheelbase=bases[0],contact=[wheels[i][1] for i in (8,9,10,11)])


def joints(c,parts,mods):
    # Include the common wheels, brake hardware, wishbones, and the entire
    # fitted shell, not just the four pickup surfaces. Half a millimetre
    # of margin exceeds the positional uncertainty on both 1/8 mm solids.
    bounds=[]
    for p in parts:
        v,_=part_mesh(p)
        pos=v[:,:3].copy()
        pos[:,0]+=offset(c,p.group)
        bounds.append((pos.min(0),pos.max(0)))
    lo,hi=np.array(bounds).transpose(1,0,2)

    @lru_cache(None)
    def body(i,grid):
        part=parts[i]
        v,f=part_mesh(part)
        if grid:
            d,f=packed(v,f)
            xyz=d[:,:3]/8.
        else:xyz=v[:,:3].copy()
        xyz[:,0]+=offset(c,part.group)
        return raw(xyz,f)

    seen=set()
    joints={'draw':{},'source':{}}
    peak=0.
    for i,(role,_,_) in sorted(mods.items()):
        if role>=12:continue
        near=np.all((lo<hi[i]+.5)&(hi>lo[i]-.5),axis=1)
        for j in map(int,np.flatnonzero(near)):
            pair=tuple(sorted([i,j]))
            if i==j or pair in seen:continue
            seen.add(pair)
            for grid,label in [(False,'source'),(True,'draw')]:
                a,b=body(i,grid),body(j,grid)
                volume=(a^b).volume()
                assert -.001<volume<.001,(c.code,label,i,j,parts[j].name,volume)
                peak=max(peak,abs(volume))
                if (role,parts[j].name) in ((0,'Gearbox pickup'),(6,'Upright')):
                    gap=a.min_gap(b,4.)
                    assert 0.<=gap<.5,(c.code,label,i,gap)
                    joints[label][str(i)]=round(gap,5)
    body.cache_clear()
    for gaps in joints.values():assert len(gaps)==4,(c.code,gaps)
    return dict(pairs=len(seen),maxIntersection=peak,seatGaps=joints)


def fittings(root,code,items,mods,parent=None):
    reports={}
    info={}
    for suffix in ['Rear','Rim']+(['Front'] if code in FRONT else []):
        receipt=root/'Checks'/(code+'-'+suffix+'.json')
        entry=data(receipt)
        info[suffix]=sha256(receipt.read_bytes()).hexdigest()
        if suffix=='Front':entry=entry['step']
        assert entry['file']==code+'-'+suffix+'.step'
        assert sha256((root/entry['file']).read_bytes()).hexdigest()==entry['sha256']
        if suffix=='Rear':assert tuple(entry['seat'])==SEATS[code]
        if suffix=='Rim':assert tuple(entry['trial']['recipe']['params'])==CROWN[code]
        reports[suffix]={q['local']:q for q in entry['items']}
    if code=='W17' and mg.SURFACE:
        from forebody_mantle_fit import verify as verify_cover
        path=root/'Checks/W17-Mantle.json'
        shell=data(path)
        verify_cover(root,shell)
        from forebody_w17_fit import verify as verify_head, stamp
        from forebody_checks import mesh_verify
        aerial=root/'Checks/W17-Aerials.json'
        head=data(aerial)
        verify_head(root,head)
        for job in head['items']:
            piece=items[job['local']]
            assert (piece.name,piece.group,piece.material)==(job['part'],5,6)
            assert stamp(piece)==job['net'] and mesh_verify(piece)==job['mobile']
        info['Aerials']=sha256(aerial.read_bytes()).hexdigest()
        info['Mantle']=sha256(path.read_bytes()).hexdigest()
        cover,=[r for r in shell['items'] if r['local']==171]
        assert reports['Rear'][171]['part']==cover['part']
        reports['Rear'][171]=dict(reports['Rear'][171],volume=cover['volume'])
    assert set(reports['Rear'])==set(mods)
    assert len(reports['Rim'])==2
    shift=0.
    errors={'source':0.,'draw':0.}
    for family,listing in reports.items():
        for i,r in listing.items():
            part=items[i]
            assert (part.name,part.group)==(r['part'],r['group']),(code,i)
            if family=='Front':
                prior=part if parent is None else parent[i]
                assert sha256(np.ascontiguousarray(prior.data[0])).hexdigest()==r['net']
            if family!='Rear':continue
            role,_,(v,f)=mods[i]
            assert part.kind=='installed' and role==r['role']
            obj=trimesh.Trimesh(vertices=v[:,:3],faces=f)
            assert obj.is_volume
            d,k=packed(v,f)
            distance=float(np.max(abs(d[:,:3]/8.-v[:,:3].astype('f'))))
            assert distance<=.062501,(code,i,distance)
            shift=max(shift,distance)
            values={'source':obj.volume,'draw':closed(d,k,part.name)}
            for grid,value in values.items():
                err=abs(float(value/r['volume']-1))
                assert err<(.025 if grid=='source' else .034),(code,i,part.name,grid,err)
                errors[grid]=max(errors[grid],err)
    return dict(steps=info,modified={k:len(v) for k,v in reports.items()},
                maxCoordinateError=shift,maxVolumeFraction=errors)


def surface_contacts(root,code,items,extra=False):
    """Check the rebuilt mobile cut surfaces at BOTH precisions. Local
    indices below zero belong to the common block. Only the service
    inserts have a different volume budget from the GP reference."""
    from forebody_live_mesh import STOPS
    from forebody_live_seats import PLAN,ALTERNATE
    from forebody_front_package import fingerprint
    from itertools import combinations
    hashes={}
    outputs={}
    from forebody_cheek import ROWS,SHELL,NAME
    layers=('Cap','Mount','Arc','Sockets')
    if code in ROWS:layers+=('Sill',)
    for name in layers:
        path=root/'Checks'/(code+'-'+name+'.json')
        hashes[name]=sha256(path.read_bytes()).hexdigest()
        src=data(path)
        deck=src['step']if name=='Cap'else src
        assert deck['file']==code+'-'+name+'.step'
        assert deck['sha256']==sha256((root/deck['file']).read_bytes()).hexdigest()
        outputs[name]=deck
    revised={}
    from forebody_opening import MODELS
    if code=='SF-26' or code in MODELS:
        from forebody_tcam import stamp as induction_stamp
        if code=='SF-26':
            from forebody_sf_fit import verify as verify_induction
        else:
            from forebody_opening_fit import verify as verify_induction
        path=root/'Checks'/(code+'-Induction.json')
        induction=data(path)
        verify_induction(root,induction)
        assert induction['code']==code
        for r in induction['items']:
            p=items[r['local']]
            assert (p.name,p.group,p.material)==(r['part'],r['group'],r['material'])
            if code=='VCARB-03':
                # Radius is the final rim, seated on the original induction net.
                from forebody_wall_fit import read
                rows=read(root/'Checks/VCARB-03-Radius.json')['items']
                final,=[j for j in rows if j['local']==r['local']]
                assert r['net']==final['parent'] and induction_stamp(p)==final['net']
            else:
                assert induction_stamp(p)==r['net']
        hashes['Induction']=sha256(path.read_bytes()).hexdigest()
        if code in ('SF-26','FW48'):
            from forebody_vane_delta import issued
            issued(root,code,items,hashes)
    if code in ('SF-26','VCARB-03','AMR26'):
        from forebody_roll_delta import issued as rolled
        rolled(root,code,items,hashes)
    if code=='A526':
        from forebody_datum_delta import verify_layer,signed_volumes
        from forebody_chin_delta import replacements
        from forebody_vane_delta import issued
        revised=verify_layer(root,items,hashes,amendments=replacements(root,items,hashes))
        issued(root,code,items,hashes)
        from forebody_tcam import stamp as tower_stamp
        from forebody_tcam_fit import verify as check_tower
        record=root/'Checks/A526-Tower.json'
        camera=data(record)
        check_tower(root,camera)
        for r in camera['items']:
            part=items[r['local']]
            assert part.name==r['part'] and tower_stamp(part)==r['net']
        hashes['Tower']=sha256(record.read_bytes()).hexdigest()
    if code=='R26':
        from forebody_radio import stamp as radio_stamp
        from forebody_radio_fit import verify as check_radio
        record=root/'Checks/R26-Radio.json'
        receiver=data(record)
        check_radio(root,receiver)
        for r in receiver['items']:
            part=items[r['local']]
            assert part.name==r['part'] and radio_stamp(part)==r['net']
        hashes['Radio']=sha256(record.read_bytes()).hexdigest()
        from forebody_pickup import stamp as mount_stamp
        from forebody_pickup_fit import verify as check_mount
        record=root/'Checks/R26-Pickup.json'
        arm=data(record)
        check_mount(root,arm)
        for r in arm['items']:
            part=items[r['local']]
            assert part.name==r['part'] and mount_stamp(part)==r['net']
        hashes['Pickup']=sha256(record.read_bytes()).hexdigest()
    if code=='VCARB-03':
        from forebody_vcarb_arch import identity as strut_stamp
        from forebody_vcarb_fit import verify as check_struts
        record=root/'Checks/VCARB-03-Struts.json'
        struts=data(record)
        check_struts(root,struts)
        for r in struts['items']:
            part=items[r['local']]
            assert part.name==r['part'] and strut_stamp(part)==r['net']
        hashes['Struts']=sha256(record.read_bytes()).hexdigest()
        from forebody_vcarb_panel import fingerprint as service_stamp, FIRST, COUNT
        from forebody_vcarb_panel_fit import verify as check_service
        record=root/'Checks/VCARB-03-Service.json'
        service=data(record)
        check_service(root,service)
        kit=[r for r in service['items'] if not r['replace']]
        assert [r['local'] for r in kit]==list(range(FIRST,FIRST+COUNT))
        for r in kit:
            part=items[r['local']]
            assert part.name==r['part'] and service_stamp(part)==r['mobile']
            assert (part.group,part.material)==(r['group'],r['material'])
        hashes['Service']=sha256(record.read_bytes()).hexdigest()
    cap=outputs['Cap']['items'][0]
    from forebody_wall_fit import validated
    wall=validated(root,code)
    hashes['Wall']=sha256((root/'Checks'/(code+'-Wall.json')).read_bytes()).hexdigest()
    for entry in wall['step']['items']:
        i=entry['local']
        p=items[i]
        assert p.name==entry['part'] and p.group==entry['group']
        assert p.kind=='skin'
        if i==0:
            assert code=='A526' and cap['net']==entry['baseline']
            assert revised[0]['parent']==entry['net']
            cap=revised[0]
        else:assert p.name=='Front endplate' and fingerprint(p.data[0])==entry['net']
    from forebody_flick import STATIONS,SHOE,VANE
    if code in STATIONS:
        from forebody_flick_fit import verify as check_winglets
        plate=check_winglets(root,code)
        hashes['Flick']=sha256((root/'Checks'/(code+'-Flick.json')).read_bytes()).hexdigest()
        for entry in plate['items']:
            i=entry['local']
            p=items[i]
            assert p.name==entry['part'] and p.group==entry['group']==1
            assert p.kind=='skin' and fingerprint(p.data[0])==entry['net']
            v,f=part_mesh(p)
            d,g=packed(v,f)
            assert closed(d,g,p.name)>0
            if p.name==SHOE:
                j=entry['seat']
                assert items[j].name==VANE and i>j and not entry['replace']
                x,t=part_mesh(items[j])
                y,h=packed(x,t)
                for a,b in ((raw(v[:,:3],f),raw(x[:,:3],t)),
                            (raw(d[:,:3]/8.,g),raw(y[:,:3]/8.,h))):
                    gap=a.min_gap(b,3.)
                    assert .025<gap<1.25 and abs((a^b).volume())<.0001,(i,j,gap)
    if code=='SF-26':
        from forebody_stays_fit import verify as verify_stays
        note=root/'Checks'/'SF-26-Pylons.json'
        tool=data(note)
        verify_stays(root,tool)
        hashes['Pylons']=sha256(note.read_bytes()).hexdigest()
        for r in tool['items']:
            j=r['local']
            p=items[j]
            assert p.name==r['part'] and p.group==r['group'] and p.material==r['material']
            if not j:
                assert p.kind=='installed'and cap['net']==r['baseline']
            assert fingerprint(p.data[0])==r['net'],p.name
            v,f=part_mesh(p)
            assert fingerprint(f.astype('<i4'))==r['facets']
            q,g=packed(v,f)
            assert len(g)==len(f) and closed(q,g,p.name)>0
        outputs['Pylons']=tool
    else:
        assert cap['net']==fingerprint(items[0].data[0])
    if code=='MCL40':
        from forebody_bridge_fit import verify as verify_bridge
        note=root/'Checks'/'MCL40-Bridge.json'
        tool=data(note)
        verify_bridge(root,tool)
        hashes['Bridge']=sha256(note.read_bytes()).hexdigest()
        for item in tool['items']:
            p=items[item['local']]
            assert (p.name,p.group,p.material)==(item['part'],item['group'],item['material'])
            assert p.kind=='skin' and fingerprint(p.data[0])==item['net']
            v,f=part_mesh(p)
            assert fingerprint(f.astype('<i4'))==item['facets']
            q,g=packed(v,f)
            assert len(g)==len(f)
            target=tool['validation']['mesh'][str(item['local'])]['packedVolume']
            assert abs(closed(q,g,p.name)-target)<.001
    kit=outputs['Mount']
    assert kit['seat']['station']==STOPS[code]
    selected={q['local']:q for step in ('Arc','Mount','Sockets')for q in outputs[step]['items']}
    if code=='W17':
        shell=data(root/'Checks/W17-Mantle.json')
        for q in shell['items']:
            i=q['local']
            assert selected[i]['volume']==q['predecessor']
            assert q['order']==selected[i]['order']
            selected[i]=q
    if code=='RB22':
        from forebody_rb_fit import verify as verify_shoulder
        from forebody_rb_flank import PANELS, stamp
        seal=root/'Checks/RB22-Inlet.json'
        shoulder=data(seal)
        verify_shoulder(root,shoulder)
        for q in shoulder['items']:
            i=q['local']
            if i in PANELS:
                assert selected[i]['volume']==q['predecessor']
                assert selected[i]['order']==q['order']
                selected[i]=q
            else:
                assert items[i].name==q['part'] and stamp(items[i])==q['net']
        hashes['Inlet']=sha256(seal.read_bytes()).hexdigest()
    plan=PLAN[code]
    assert set(plan)==set(selected)-{q['local']for q in kit['items']}
    pairs={(e['part'],e['tool'])for e in outputs['Arc']['contact']}
    pairs.update(tuple(t['parts'])for t in kit['contact'])
    for q in outputs['Sockets']['items']:
        for j in q['order']:pairs.add((q['local'],j))
    # Seat each outer fairing against its revised shoulder and all four
    # neighbours. Internal liners in the mobile common block retain the
    # earlier hidden split, so the extra interior cuts remain STEP-only.
    shrouds=set()
    seats=set()
    if code in ROWS:
        guide=outputs['Sill']
        assert guide['maxIntersection']<=.001
        for d in guide['items']:
            i=d['local']
            if d['replace']:
                assert code=='MCL40' and i in selected and selected[i]['part']==d['part']==SHELL
            else:
                assert d['part']==NAME and i not in selected and d['id']==i+683
                mates=[int(j)-683 for j in d['after']]
                assert len(mates)==5 and set(mates)<=set(selected)
                assert {items[j].name for j in mates}=={SHELL,'Halo','Halo foot','Halo retention collar','Halo retention pin'}
                seats.update((i,j)for j in mates)
                shrouds.add(i)
            selected[i]=d
        assert len(shrouds)==2 and len(seats)==10
        pairs.update(seats)
    from forebody_cowl import NAME as BROW,PROTECT,LINES
    note=root/'Checks'/(code+'-Cowl.json')
    panel=data(note)
    assert panel['code']==code and panel['spec']==list(LINES[code])
    assert panel['sha256']==sha256((root/panel['file']).read_bytes()).hexdigest()
    hashes['Cowl']=sha256(note.read_bytes()).hexdigest()
    if code=='VF-26' and mg.SURFACE:
        from forebody_vf_fit import verify as verify_pair
        note=root/'Checks'/(code+'-Apron.json')
        panel=data(note)
        verify_pair(panel,root)
        hashes['Apron']=sha256(note.read_bytes()).hexdigest()
        from forebody_inlet_fit import verify as verify_inlets
        seal=root/'Checks'/(code+'-Inlet.json')
        inlet=data(seal)
        verify_inlets(inlet,root)
        for rec in inlet['items']:
            q=items[rec['local']]
            assert q.name==rec['part'] and q.group==rec['group']
            assert fingerprint(q.data[0])==rec['net']
        hashes['Inlet']=sha256(seal.read_bytes()).hexdigest()
        from forebody_throat_fit import verify as verify_throat
        from forebody_tcam import stamp
        note=root/'Checks'/'VF-26-Duct.json'
        duct=data(note)
        verify_throat(root,duct)
        for part in duct['items']:
            q=items[part['local']]
            assert q.name==part['part'] and stamp(q)==part['net']
        hashes['Duct']=sha256(note.read_bytes()).hexdigest()
    covers={}
    for rec in panel['items']:
        i=rec['local']
        p=items[i]
        assert p.name==BROW and p.kind=='skin'and rec['id']==i+683
        assert p.material==rec['material']and p.group==rec['group']
        assert fingerprint(p.data[0])==rec['net']
        assert sorted(items[int(j)].name for j in rec['spacingMM'])==sorted((*PROTECT,'Cockpit surround'))
        assert min(rec['spacingMM'].values())>.04
        for j in rec['spacingMM']:pairs.add((i,int(j)))
        covers[i]=rec
    assert len(covers)==2
    pairs.add(tuple(covers))
    screens={}
    if code=='R26':
        from forebody_screen_fit import verify as check_screen
        note=root/'Checks/R26-Screen.json'
        grille=data(note)
        check_screen(grille,root)
        hashes['Screen']=sha256(note.read_bytes()).hexdigest()
        for r in grille['items']:
            j=r['local']
            assert items[j].kind=='installed'and items[j].name==r['part']
            assert r['group']==items[j].group and r['material']==items[j].material
            pairs.add((j,0))
            screens[j]=r
        assert len(screens)==5
        pairs.update(combinations(screens,2))
    from forebody_brow_fit import verify as check_brow
    note=root/'Checks'/(code+'-Brow.json')
    joint=data(note)
    check_brow(joint,code,root)
    hashes['Brow']=sha256(note.read_bytes()).hexdigest()
    replaced=set()
    for r in joint['items']:
        i=r['local']
        assert selected[i]['id']==r['id']and selected[i]['part']==r['part']
        assert abs(selected[i]['volume']/r['stock']-1.)<.00001
        selected[i]=r
        replaced.add(i)
    for edge in joint['contact']:
        assert (edge['part'],edge['tool'])in pairs
    assert len(replaced)==2
    from forebody_fairing_fit import verify as check_fairing
    entry=root/'Checks'/(code+'-Fairing.json')
    layer=data(entry)
    check_fairing(layer,code,root)
    hashes['Fairing']=sha256(entry.read_bytes()).hexdigest()
    new,=layer['items']
    i=new['local']
    assert i in replaced and new['parent']==selected[i]['net']
    assert selected[i]['part']==new['part']=='Halo fairing'
    assert selected[i]['id']==new['id']
    selected[i]=new
    from forebody_under_fit import verify as check_under,BOW,POST,LIP
    cover_path=root/'Checks'/(code+'-Under.json')
    cover=data(cover_path)
    check_under(cover,code,root)
    hashes['Under']=sha256(cover_path.read_bytes()).hexdigest()
    row,=cover['items']
    h=row['local']
    assert items[h].name==row['part'] and items[h].group==6 and items[h].material==0
    if revised:
        assert revised[h]['parent']==row['net']
        row=revised[h]
        for j in (9,17,18,25,35,36,1143,1144):
            assert selected[j]['id']==revised[j]['id']
            if j in (18,25):assert revised[j]['parent']==selected[j]['net']
            selected[j]=revised[j]
        # All six fasteners stay put. The beam inside the pooled
        # assembly is a replacement. Its STEP mass must also change.
        kit=dict(kit,items=[selected[r['local']] for r in kit['items']])
        pairs.update([(10,18),(10,0)])
    assert fingerprint(items[h].data[0])==row['net']
    housing={q['part']:k for k,q in selected.items()if q['part']in (BOW,POST,LIP)}
    assert len(housing)==3
    pairs.update((h,k)for k in housing.values())
    count=len(pairs)
    # Inspect all hardware-to-hardware pairs, including across the car.
    pairs.update(combinations([q['local']for q in kit['items']],2))
    maximum=0.
    @lru_cache(None)
    def shape(i,n):
        v,f=part_mesh(items[i])
        if n:
            d,f=packed(v,f)
            assert abs(v[:,:3].astype('f')-d[:,:3]/8).max()<=.062501
            assert closed(d,f,items[i].name)>0
            v=d[:,:3]/8
        body=raw(v[:,:3],f)
        assert len(body.decompose())==1
        return body
    ranges=[]
    assembly=[0.,0.]
    total=sum(q["volume"]for q in kit["items"])
    hardware={q["local"] for q in kit["items"]}
    error={}
    for i,part in selected.items():
        assert part['part']==items[i].name and part['group']==items[i].group
        assert items[i].kind=='installed',(i,part['part'])
        vol=[shape(i,n).volume()for n in (0,1)]
        assert min(vol)>0
        if i in hardware:
            for n in (0,1):assembly[n]+=vol[n]
        elif not (extra and code=='AMR26'and i in PLAN[ALTERNATE]):
            error[str(i)]=[round(v/part['volume']-1,6)for v in vol]
            if i in shrouds or i in replaced or (code=='W17' and i in (96,157,171)) or (code=='RB22' and i in PANELS):
                assert max(map(abs,error[str(i)]))<.025,(code,i,error[str(i)])
        ranges.append(abs(vol[1]/vol[0]-1))
    screen_volume={}
    volume=[round(shape(h,n).volume()/row['volume']-1.,7)for n in (0,1)]
    assert max(map(abs,volume))<.016,(code,h,volume)
    seat={}
    for tag,k in housing.items():
        seat[tag]=[round(shape(h,n).min_gap(shape(k,n),2.),6)for n in (0,1)]
        assert min(seat[tag])>.1,(code,tag,seat[tag])
    assert max(seat[POST])<.89
    underside=dict(id=h+683,relativeVolume=volume,clearanceMMClippedAt2=seat)
    for i,r in screens.items():
        result=[shape(i,n).volume()/r['volume']-1 for n in (0,1)]
        assert max(map(abs,result))<.004,(i,result)
        screen_volume[str(i)]=[round(x,7)for x in result]
    cowl={}
    for i,rec in covers.items():
        v=[shape(i,n).volume()for n in (0,1)]
        e=[round(u/rec['volume']-1,7) for u in v]
        assert min(v)>0 and max(map(abs,e))<.017,(code,i,e)
        cowl[str(i)]=e
    for n in (0,1):
        for i,j in sorted(pairs):
            a,b=shape(i,n),shape(j,n)
            v=abs((a^b).volume())
            assert v<.001,(code,i,j,n,v)
            maximum=max(maximum,v)
    changes=dict(datum=signed_volumes(revised,shape)) if revised else {}
    shape.cache_clear()
    # The pooled feet replace the concealed internal joints. Compare the
    # complete volume of the set, including the individually relieved beam.
    combined=[v/total-1 for v in assembly]
    assert max(map(abs,combined))<.012,(code,combined)
    assert max(ranges)<.018,(code,max(ranges))
    return hashes,dict(pairs=count,extra=len(pairs)-count,recesses=len(plan),
                       sillPairs=len(seats),sillParts=len(shrouds),cowl=cowl,screen=screen_volume,
                       archJunction=sorted(replaced),under=underside,maximumMM3=maximum,hardware=combined,
                       deltaFromStep=error,packingVolume=max(ranges),**changes)


def run(folder,assets,include_kits=True):
    assert INSTALLED and mg.INSTALLED and __debug__
    assert os.environ.get('ATELIER_FOREBODY')=='equipped'
    assert os.environ.get('ATELIER_SECTION_PASS')==os.environ.get('ATELIER_RETURN')=='fitted'
    mesh=(assets/'Atelier.mesh').read_bytes()
    assert struct.unpack_from('<4I',mesh)==(0x50444631,2,12,16) and len(mesh)<100*1024**2
    survey=data(folder/'Oblique.json')['mesh']
    digest=sha256(mesh).hexdigest()
    assert survey!=digest
    sources=['forebody_drive','forebody_axle','compact_faces','mobile_geometry','forebody_drive_check',
             'forebody_front_package','forebody_rim','forebody_rear','sculpt','verify']
    pack=dict(mesh=digest,survey=survey,size=len(mesh),common=screen(mg.common(),read_block(mesh,0)),
              sources={k+'.py':sha256(Path(__file__).with_name(k+'.py').read_bytes()).hexdigest()
                       for k in sources},cars={})
    if mg.SURFACE:
        for name in ['forebody_live_mesh.py','forebody_live_seats.py','forebody_seats.json',
                     'forebody_cap_profiles.json','forebody_caps.py','forebody_intakes.py',
                     'forebody_wall.py','forebody_wall_profiles.json','forebody_wall_fit.py',
                     'forebody_flick.py','forebody_flick_fit.py','forebody_flick_witness.py',
                     'forebody_wake.py','forebody_wake_live.py',
                     'forebody_board.py','forebody_board_fit.py','forebody_board_live.py',
                     'forebody_board_delta.py','forebody_mantle.py','forebody_mantle_fit.py',
                     'forebody_w17_aerial.py','forebody_w17_survey.py','forebody_w17_fit.py',
                     'forebody_radio.py','forebody_radio_survey.py','forebody_radio_fit.py',
                     'forebody_radio_delta.py','forebody_pickup.py','forebody_pickup_survey.py',
                     'forebody_pickup_fit.py',
                     'forebody_web.py','forebody_web_fit.py','forebody_web_survey.py',
                     'forebody_sf_arch.py','forebody_sf_fit.py','forebody_sf_survey.py',
                     'forebody_opening.py','forebody_opening_fit.py','forebody_opening_survey.py',
                     'forebody_chin.py','forebody_chin_fit.py','forebody_chin_survey.py',
                     'forebody_chin_delta.py','forebody_cap_trials.py','forebody_checks.py',
                     'forebody_sf_vanes.py','forebody_sf_vane_fit.py','forebody_sf_vane_survey.py',
                     'forebody_fw_vanes.py','forebody_fw_vane_fit.py','forebody_fw_vane_survey.py',
                     'forebody_vane_delta.py','forebody_spoon.py','forebody_spoon_fit.py',
                     'forebody_spoon_survey.py','forebody_lift_trial.py',
                     'forebody_roll_delta.py','forebody_variant_fit.py',
                     'forebody_sf_pods.py','forebody_sf_pods_survey.py',
                     'forebody_vc_radius.py','forebody_vc_radius_survey.py',
                     'forebody_amr_flags.py','forebody_amr_flags_survey.py','forebody_amr_flag_fit.py',
                     'forebody_mcl_bridge.py','forebody_bridge_fit.py','forebody_bridge_sight.py',
                     'forebody_stays.py','forebody_stays_fit.py','forebody_cowl.py','forebody_cowl_fit.py',
                     'forebody_vf_return.py','forebody_vf_fit.py',
                     'forebody_screen.py','forebody_screen_fit.py','forebody_screen_live.py',
                     'forebody_brow.py','forebody_brow_fit.py','forebody_brow_live.py',
                     'forebody_fairing.py','forebody_fairing_fit.py','forebody_fairing_side.json',
                     'forebody_datum.py','forebody_datum_fit.py','forebody_datum_survey.py',
                     'forebody_datum_live.py','forebody_datum_delta.py','forebody_fairing_delta.py',
                     'forebody_tcam.py','forebody_tcam_fit.py','forebody_tcam_tip.py','forebody_installed_bridge.py',
                     'forebody_vcarb_panel.py','forebody_vcarb_panel_fit.py',
                     'forebody_vcarb_arch.py','forebody_vcarb_fit.py','forebody_vcarb_survey.py',
                     'forebody_vf_throat.py','forebody_vf_survey.py','forebody_throat_fit.py',
                     'forebody_under.py','forebody_under_fit.py',
                     'forebody_heel_live.py','forebody_cheek.py','forebody_cheek.json',
                     'track_r26_mobile.py','track_amr_kit.py','track_r26_kit.py']:
            pack['sources'][name]=sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        pack['surface']=True
    # Negative keys in the assembly receipts refer to the original
    # common block, before pooling other mechanically identical parts.
    fixed=mg.common()[:len(shared())]
    print('Shared',pack['common'],flush=True)
    total=0
    for slot,c in enumerate(GRID):
        code=c.code.replace(' ','-')
        base=specific(c)
        mods=rear_set(c,mantle(c,base))
        live=installed(c,base,mods)
        local=[i for i in range(len(live)) if i>=len(base) or not mg.common_part(base[i])]
        unique=[live[i] for i in local]
        pieces=live+fixed
        row=screen(unique,read_block(mesh,slot+1),c,
                   local if mg.SURFACE and code in ('A526','MCL40') else None,
                   local if mg.SURFACE else None)
        assert row['closed']+pack['common']['closed']==len(pieces)
        extra={'W17':7,'AMR26':3,'R26':6,'VF-26':9,'VCARB-03':13}.get(code,5)if mg.SURFACE else 0
        assert len(pieces)==data(folder/'Checks'/(code+'-Rear.json'))['count']+extra
        from forebody_drive import face
        prior=face(c,base)if mg.SURFACE and code in FRONT else None
        row.update(fittings(folder,code,live,mods,prior))
        if mg.SURFACE:
            verified,row['front']=surface_contacts(folder,code,pieces)
            row['steps'].update(verified)
            from forebody_board_live import seats,verify as ends
            row['steps']['Board'],record,row['boards']=ends(folder,c,live)
            assert [s['local']for s in row['boardSpans']]==[s['local']for s in record['items']]
            if code=='RB22':
                row['steps']['Wake'],row['vane']=seats(folder,live,record)
        row.update(joints(c,pieces,mods))
        row.update(envelope(c,pieces))
        pack['cars'][code]=row
        print(code,len(pieces),'closed',row['pairs'],'neighbours',
              round(row['maxVolumeFraction']['draw']*100,3),'%',flush=True)
        total+=len(pieces)
    assert total==(19482 if mg.SURFACE else 19414)
    if not include_kits:return pack
    import track_fit
    import track_r26_mobile as kit
    pack['kits']={}
    for slot,filename in [(4,'AMR26.fit'),(9,'Atelier.fit')]:
        car=GRID[slot]
        fit=(assets/filename).read_bytes()
        alt=track_fit.extract(fit,'mesh',mesh,slot)
        fresh,moved=kit.parts(car)
        assert len(moved)==66
        for a,b in zip(read_block(alt,0),read_block(mesh,0),strict=True):
            assert np.array_equal(a,b)
        if mg.SURFACE:
            base=specific(car)
            original=installed(car,base)
            positions=[i for i in range(len(original))if i>=len(base)or not mg.common_part(base[i])]
            report=screen(fresh,read_block(alt,1),car,blades=positions)
            assert [s['local']for s in report['boardSpans']]==[s['local']for s in pack['cars'][car.code]['boardSpans']]
            assert len(positions)==len(fresh)
            for i,item in zip(positions,fresh,strict=True):
                assert original[i].name==item.name
                original[i]=item
            _,report['front']=surface_contacts(folder,car.code,original+fixed,extra=True)
        else:
            report=screen(fresh,read_block(alt,1),car)
        report['archive']=sha256(fit).hexdigest()
        pack['kits'][car.code]=report
        print(car.code,report['closed'],'variant parts',flush=True)
    return pack


def write(root,assets,*,stage=None):
    packet=run(root,assets)
    path=(stage or root)/'Checks'/'DriveInstalled.json'
    tmp=path.with_suffix('.pending')
    assert not path.is_symlink() and not tmp.is_symlink()
    tmp.write_text(json.dumps(packet,indent=1,allow_nan=False)+'\n',encoding='utf8')
    tmp.replace(path)


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('forebody',type=Path)
    ap.add_argument('assets',type=Path)
    args=ap.parse_args()
    write(args.forebody,args.assets)
