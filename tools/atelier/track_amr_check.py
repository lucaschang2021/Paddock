"""Check the removable AMR26 target shapes in CAD and calibrated cameras.

Projection Y points up in the vehicle, Z across it. Exchange uses Z up, in mm.
No reference photographs are copied into the delivery.
"""
from collections import Counter
import argparse
import json
import os
from pathlib import Path

import numpy as np
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.XCAFDoc import XCAFDoc_ColorSurf
from OCP.BRepExtrema import BRepExtrema_DistShapeShape

import step as st
from assembly import GROUPS, shared, specific
from grid import GRID
from sculpt import part_mesh
from track_projection import project
from track_amr_kit import changes,assembly,spec,profile
from track_r26_check import digest,identity,document,labels
import amr_witness

HERE=Path(__file__).resolve().parent
CAR=next(c for c in GRID if c.id=='aston_martin')
TITLE='Paddock - Aston Martin AMR26 - Bahrain cooling shutters'
OPTION='AMR26-Vents'
REAR='https://www.gpblog.com/en/breaking-news/aston-martin-driver-prompts-first-red-flag-of-afternoon-session-in-bahrain'
OTHER='https://media.formula1.com/image/upload/t_16by9Centre/c_fit,w_3200,h_1800/q_auto/v1740000001/fom-website/2026/Pre-season%20test%201%20%28Bahrain%29/GettyImages-2261005974.webp'

# Shutter station lips, near side. Each pair is read at its inner/outer
# intersection on the fwd crease, in the original 2700 × 1800 frame.
LIPS=np.array([[[1065,900],[1068,947]],[[1033,890],[1037,953]],
               [[1000,865],[1006,959]],[[967,849],[972,965]],[[934,844],[939,970]],
               [[902,842],[907,973]],[[870,842],[875,979]],[[837,847],[843,982]]])
# Far side is bounded by a silhouette, not an unoccluded tip. A solution
# behind the fin is allowed. Never force the vanes to touch the outline.
BOUND=[(360,315),(375,313),(390,309),(405,305),(420,298),
       (435,292),(450,286),(465,278),(480,275)]


def catalogue():
    # Locate each exact unmodified piece in the master build, never replace
    # every part with the same name or matching material.
    pairs={identity(p,old):q for s in [-1,1] for p,q,old,_ in changes(CAR,s)}
    keys={(g,n) for g,n,_ in pairs}
    records={}
    index=Counter()
    for p in shared()+specific(CAR):
        index[p.name]+=1
        if (p.group,p.name) not in keys:continue
        q=pairs.pop(identity(p,part_mesh(p)[0]),None)
        if q is not None:
            label=f'{p.name} {index[p.name]:02d}'
            if label in records:raise ValueError('Duplicate '+label)
            records[label]=q
    assert not pairs and Counter(p.group for p in records.values())=={3:33,4:33}
    return records


def exchange(items,path):
    doc,tree,colours=document()
    root=st.name(tree.NewShape(),TITLE)
    place=st.TopLoc_Location()
    for group in (3,4):
        shelf=st.name(tree.NewShape(),GROUPS[group])
        st.name(tree.AddComponent(root,shelf,place),GROUPS[group])
        for label,p in items.items():
            if p.group!=group:continue
            solid=st.build(p,st.offset(CAR,group))
            st.check(solid)
            child=st.name(tree.AddShape(solid,False),label)
            colours.SetColor(child,st.colour(CAR,p.material,p),st.XCAFDoc_ColorGen)
            st.name(tree.AddComponent(shelf,child,place),label)
    tree.UpdateAssemblies()
    w=st.STEPCAFControl_Writer()
    w.SetNameMode(True)
    w.SetColorMode(True)
    if not w.Transfer(doc) or w.Write(str(path))!=st.IFSelect_RetDone:
        raise RuntimeError('STEP export '+str(path))


def readback(items,path):
    doc,tree,colours=document()
    r=STEPCAFControl_Reader()
    r.SetColorMode(True)
    r.SetNameMode(True)
    assert r.ReadFile(str(path))==st.IFSelect_RetDone and r.Transfer(doc)
    roots=labels(tree)
    assert list(roots)==[TITLE]
    sides=labels(tree,roots[TITLE])
    assert set(sides)=={GROUPS[3],GROUPS[4]}
    rows={}
    for group in (3,4):
        members=labels(tree,sides[GROUPS[group]])
        assert members.keys()=={n for n,p in items.items() if p.group==group}
        for name,label in members.items():
            solids=list(st.shapes(tree.GetShape_s(label),st.TopAbs_SOLID))
            assert len(solids)==1
            piece=items[name]
            v=st.check(solids[0])
            reference=st.check(st.build(piece,0))
            assert abs(v-reference)<max(1.e-4,reference*1.e-6),(name,v,reference)
            colour=st.Quantity_Color()
            assert colours.GetColor_s(label,XCAFDoc_ColorSurf,colour)
            assert colour.Distance(st.colour(CAR,piece.material,piece))<1.e-5
            rows[name]=dict(group=group,volume=round(v,4))
    return rows


def seating():
    def distance(first,last):
        d=BRepExtrema_DistShapeShape(first,last)
        assert d.IsDone()
        return round(d.Value(),6)
    report={}
    for s,name in ((-1,'left'),(1,'right')):
        items=[st.build(p,0.) for _,p,_,_ in changes(CAR,s)]
        blades=items[1:9]
        # Dismounting a shutter must not disconnect the other seven.
        seats=[distance(items[0],p) for p in items[1:18]]
        beds=[distance(items[9],p) for p in blades]
        gaps=[distance(p,q) for p,q in zip(blades,blades[1:])]
        assert max(seats+beds)<1.e-5 and min(gaps)>2.
        throat=items[18]
        gap=distance(items[9],throat)
        latch=[distance(throat,p)for p in items[19:]]
        source=[st.build(p,0.) for p,_,_,_ in changes(CAR,s)][18:]
        baseline=[distance(source[0],p)for p in source[1:]]
        assert gap>1. and np.max(np.abs(np.asarray(latch)-baseline))<.12
        assert np.array_equal(np.asarray(latch)<1.e-5,np.asarray(baseline)<1.e-5)
        report[name]=dict(shell=seats,tray=beds,bladeGaps=gaps,returnGap=gap,
                          returnPosts=latch,originalPosts=baseline)
    return report


def edges(items,pose,livery=False,scale=1.):
    """Projection of complete exported triangle edges. No convex hull."""
    from glb import PAINTED
    bank=[]
    for p in items:
        if livery and p.material not in PAINTED and not p.lining:continue
        vertices,faces=part_mesh(p)
        if livery:
            faces=faces[np.isin(vertices[faces[:,0],6]%32,list(PAINTED))]
        if not len(faces):continue
        xy=project(pose,vertices[:,:3])*scale
        q=xy[faces]
        bank.append(np.stack([q,np.roll(q,1,axis=1)],axis=2).reshape(-1,2,2))
    return np.concatenate(bank)


def sight(e,x,y,mode):
    d=0 if mode=='yMin' else 1
    axis=(x,y)[d]
    a,b=e[:,:,d].T
    hit=((a<axis)!=(b<axis))
    t=(axis-a[hit])/(b[hit]-a[hit])
    u,v=e[hit,:,1-d].T
    points=u+(v-u)*t
    return round(float(points.min() if d==0 else points.max()),4)


def opposite(reference):
    # Wheel-only camera. The lower two coverage limits were consulted when
    # tuning the skirt. Do not call this a blind validation photograph.
    from glb import PAINTED
    record=amr_witness.result(reference)
    record['url']=OTHER
    lookup={identity(p,v):q for p,q,v,_ in changes(CAR,1)}
    readings=[]
    for p in specific(CAR):
        if p.group not in (4,5):continue
        if p.material not in PAINTED and not p.lining:continue
        q=lookup.get(identity(p,part_mesh(p)[0]),p)
        readings.append((p,q))
    for j,name in enumerate(('before','after')):
        projected=edges([a[j]for a in readings],record['lens'],True)
        errors=[]
        for anchor in record['anchors']:
            x,y,mode=(anchor[k]for k in ('x','y','mode'))
            result=sight(projected,x,y,mode)
            value=result-(y if mode=='yMin' else x)
            if mode=='xAtLeast':value=min(0.,value)
            anchor[name]=result
            errors.append(abs(value))
        record[name]=dict(maePx=round(float(np.mean(errors[:8])),4),
                          lowerBoundPx=round(float(np.mean(errors[8:])),4))
    return record


def study(reference):
    from PIL import Image
    hi=next(q for q in json.loads((HERE/'support_views.json').read_bytes())if q['id']==CAR.id)
    idx=json.loads((HERE.parent.parent/'assets_ref/index.json').read_bytes())
    ref=next(x for x in idx['teams'][CAR.id]['photographs']if x['usage']=='support')
    assert ref['file']==hi['file'] and digest(reference/hi['file'])==ref['sha256']
    with Image.open(reference/hi['file']) as im:
        assert im.size==(2700,1800)
        light=np.asarray(im.convert('RGB').resize((1200,800),Image.Resampling.LANCZOS))@[.2126,.7152,.0722]
    for x,y in BOUND:
        line=np.median(light[245:324,x-3:x+4],axis=1)
        bound=next(i for i in range(len(line)) if max(line[i:i+5])<60.)
        assert abs(bound+245-y)<=1.
    k=1200./hi['frame'][0]
    out=dict(photo=hi['file'],url=hi['url'],sha256=ref['sha256'],frame=[2700,1800],width=1200,
             marks=LIPS.tolist(),limit=BOUND,lens=hi['lens'])
    for state,active in (('before',False),('after',True)):
        # Use the lip control point at the chord nose for the manual
        # intersections. Both versions use the same control point.
        shutters=assembly(CAR,-1,active)[5:13]
        pts=np.array([project(hi['lens'],p.data[0][[0,-1],6,:])*k for p in shutters])
        errors=np.linalg.norm(pts-LIPS/2.25,axis=-1)
        bank=assembly(CAR,1,active)
        border=edges([bank[0],*bank[5:14],bank[28]],hi['lens'],False,k)
        far=[sight(border,x,y,'yMin') for x,y in BOUND]
        intrusion=np.maximum(0.,np.asarray(BOUND)[:,1]-far)
        mesh=part_mesh(bank[0])[0]
        out[state]=dict(lips=pts.round(4).tolist(),farEdge=far,
               error=errors.round(4).tolist(),over=intrusion.round(4).tolist(),
               mae=round(float(errors.mean()),5),crest=round(float(intrusion.max()),4),
               meanOver=round(float(intrusion.mean()),4),
               width=round(float(np.max(mesh[:,2])),5))
    return out


def revision(index=0):
    # Sections through the actual periodic shell, before and after. Use
    # exact knots along the chassis, then uniformly sample the cubic ring.
    from track_mould import refine
    rings={}
    for state,on in (('before',False),('after',True)):
        piece=assembly(CAR,1,on)[index]
        poles,knots=piece.data[0],None
        if piece.seams:
            poles,knots=refine(poles,piece.seams,piece.seam_axis)
        skin=st.skin_surface(poles,0.,custom_knots=knots)
        _,_,lo,hi=skin.Bounds()
        rows=[]
        for x in (289,321,383,455,520,585,650,720,790,859,912,947,1005,1065):
            a,b=lo,hi
            for _ in range(45):
                v=(a+b)*.5
                if skin.Value(0.,v).X()<x:a=v
                else:b=v
            row=[]
            for t in np.linspace(0.,float(poles.shape[1]),192,endpoint=False):
                q=skin.Value(float(t),v)
                assert abs(q.X()-x)<1.e-6
                row.append([round(-q.Y(),4),round(q.Z(),4)])
            rows.append([x,row])
        rings[state]=rows
    return rings


def report(root,ref,make=False,record=False):
    option=root/'STEP'/f'{OPTION}.step'
    receipt=root/'Checks'/f'{OPTION}.json'
    items=catalogue()
    survey=study(ref)
    witness=opposite(ref)
    seats=seating()
    rings=revision()
    if make:
        temp=option.with_suffix('.pending')
        exchange(items,temp)
        parts=readback(items,temp)
        os.replace(temp,option)
    else:
        parts=readback(items,option)
    payload=dict(schema=1,model='AMR26',unit='mm',configuration=spec('AMR26','survey'),
                 master=digest(root/'STEP/AMR26.step'),modelGLB=digest(root/'GLB/AMR26.glb'),
                 step=digest(option),parts=parts,survey=survey,opposite=witness,rear=REAR,
                 sections=rings,returns=revision(28),mounts=seats,source={f:digest(HERE/f) for f in
                  ('track_amr_check.py','track_amr_kit.py','amr_witness.py','track_r26_kit.py',
                   'track_radiators.py','track_sills.py','track_mould.py',
                   'track_r26_check.py','track_sections.py','track_vents.py','support_views.json')})
    encoded=json.dumps(payload,separators=(',',':'),allow_nan=False)+'\n'
    if make or record:
        scratch=receipt.with_suffix('.pending')
        scratch.write_text(encoded,encoding='utf8')
        os.replace(scratch,receipt)
    else:assert json.loads(receipt.read_bytes())==json.loads(encoded)
    print(OPTION,len(parts),'valid reimported solids',option.stat().st_size,'bytes')
    print([(survey[s]['mae'],survey[s]['crest'],witness[s])for s in ('before','after')])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('track',type=Path)
    parser.add_argument('reference',type=Path)
    parser.add_argument('--export',action='store_true')
    parser.add_argument('--record',action='store_true')
    args=parser.parse_args()
    report(args.track,args.reference,args.export,args.record)
