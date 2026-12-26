"""Export only the exchangeable Bahrain sidebox pieces. Verify the AP214.

Part IDs match the complete STEP, including the serial of each repeated screw.
All placements are absolute in the original, millimetre, Z-up vehicle frame.
"""
from collections import Counter
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path

import numpy as np
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TDF import TDF_Label
from OCP.XCAFDoc import XCAFDoc_ColorSurf
from OCP.collections import Sequence_TDF_Label

import step as st
from assembly import GROUPS, shared, specific
from grid import GRID
from sculpt import part_mesh
from geometry import sample
from track_projection import project
from track_r26_kit import changes,assembly,FORM,spec


HERE=Path(__file__).resolve().parent
CAR=next(c for c in GRID if c.id=='audi')
TITLE='Paddock - Audi R26 - Bahrain sideboxes'
OPTION='R26-Bahrain'
CAMERAS={
    'angle':('oblique.json','gp-audi-4.webp',768,3200,1800),
    'survey':('support_views.json','bahrain-06-audi.webp',554,2700,1800),
}
# Manual exterior tangencies at native resolution. The marks are local to
# this engineering option. They do not enter the wheel pose or historical fit.
SIGHT={
    'angle-L':[(881,691),(832,741),(800,786),(781,826),(767,869),
               (762,916),(762,958),(765,996),(757,1030),(751,1056)],
    'survey-L':[(917,876),(913,895),(913,918),(920,944),(940,972),
                (952,993),(961,1014),(965,1032),(970,1051)],
    'survey-R':[(1780,764),(1788,783),(1794,801),(1797,819),(1800,840),
                (1800,860),(1797,880),(1794,897),(1796,921)],
}


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def identity(p,v):
    return p.group,p.name,sha256(np.ascontiguousarray(v)).digest()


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


def document():
    doc=st.TDocStd_Document(st.TCollection_ExtendedString('XmlXCAF'))
    return (doc,st.XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()),
            st.XCAFDoc_DocumentTool.ColorTool_s(doc.Main()))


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


def labels(tree,parent=None):
    seq=Sequence_TDF_Label()
    if parent is None:tree.GetFreeShapes(seq)
    else:assert tree.GetComponents_s(parent,seq)
    result={}
    for i in range(1,seq.Length()+1):
        item=seq.Value(i)
        ref=TDF_Label()
        if tree.GetReferredShape_s(item,ref):item=ref
        key=st.TDataStd_Name()
        assert item.FindAttribute(st.TDataStd_Name.GetID_s(),key)
        name=key.Get().ToExtString()
        assert name not in result
        result[name]=item
    return result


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


def contour(skin,lens,scale,marks,side):
    xyz=skin.reshape(-1,3)
    screen=project(lens,xyz)*scale
    idx=np.arange(len(xyz)).reshape(skin.shape[:2])
    nxt=np.roll(idx,-1,axis=1)
    # Include internal diagonals as well as the closed ring and rail edges.
    # Extreme projected X always occurs on a triangle edge.
    a=np.r_[idx.ravel(),idx[:-1].ravel(),idx[:-1].ravel()]
    b=np.r_[nxt.ravel(),idx[1:].ravel(),nxt[1:].ravel()]
    ax,ay=screen[a].T
    bx,by=screen[b].T
    result=[]
    for _,y in marks:
        hits=np.nonzero((ay<y)!=(by<y))[0]
        t=(y-ay[hits])/(by[hits]-ay[hits])
        x=ax[hits]+t*(bx[hits]-ax[hits])
        j=int((side*x).argmax())
        i=hits[j]
        where=xyz[a[i]]+t[j]*(xyz[b[i]]-xyz[a[i]])
        result.append([round(x[j],4),*where.round(3)])
    return np.array(result)


def study(reference):
    from PIL import Image
    records=json.loads((HERE.parent.parent/'assets_ref/index.json').read_bytes())
    photos={p['file']:p for p in records['teams']['audi']['photographs']}
    measures={}
    for key,marks in SIGHT.items():
        view,hand=key.split('-')
        side=-1 if hand=='L' else 1
        setup,photo,w,width,height=CAMERAS[view]
        row=next(m for m in json.loads((HERE/setup).read_bytes()) if m['id']=='audi')
        assert digest(reference/photo)==photos[photo]['sha256']
        with Image.open(reference/photo)as im:assert im.size==(width,height)
        old,new=[contour(sample(assembly(CAR,side,on)[0])[0],row['lens'],width/w,marks,side)
                 for on in (False,True)]
        error=np.abs(np.array(marks)[:,0,None]-np.stack((old[:,0],new[:,0]),axis=-1))*768/width
        assert error[:,1].mean()<error[:,0].mean()
        measures[key]=dict(file=photo,photo=photos[photo]['sha256'],camera=digest(HERE/setup),
                           size=[width,height],marks=marks,before=old.tolist(),after=new.tolist(),
                           mae768=error.mean(0).round(5).tolist(),max768=error.max(0).round(5).tolist())
    return measures


def skins():
    result={}
    for key,on in [('before',False),('after',True)]:
        left,right=[sample(assembly(CAR,s,on)[0])[0] for s in (-1,1)]
        assert np.array_equal(left*[1.,1.,-1.],right)
        assert np.max(abs(left[:,:,2]))<950
        if not on:base=left
        # The unchanged first two poles influence the shoulder through a
        # cubic blend. Only the throat and the first 36 rings are fixed.
        assert np.array_equal(base[:36],left[:36]) and np.array_equal(base[-1],left[-1])
        assert np.min(left[:,:,1])>0
        cuts=[]
        for station in (-307,-231,-125,-65,-26,59,163,264,377,460,664,871,1043,1144):
            xx=right[:,0,0]
            i=np.flatnonzero((xx[:-1]<=station)&(xx[1:]>station))
            assert len(i)==1
            i=int(i[0])
            assert np.ptp(right[i:i+2,:,0],axis=1).max()<.0001
            row=right[i]+((station-xx[i])/(xx[i+1]-xx[i]))*(right[i+1]-right[i])
            cuts.append(dict(station=station,yz=row[:,1:3].round(4).tolist()))
        result[key]=dict(widest=round(float(right[:,:,2].max()),4),
                         lowest=round(float(right[:,:,1].min()),4),cuts=cuts)
    return result


def seating():
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    posts={}
    for side,hand in ((-1,'L'),(1,'R')):
        pairs=list(changes(CAR,side))
        before,after=[],[]
        for state,result in enumerate((before,after)):
            shell=st.build(pairs[0][state],0)
            for pair in pairs[1:]:
                distance=BRepExtrema_DistShapeShape(shell,st.build(pair[state],0))
                if not distance.IsDone():raise ArithmeticError(pair[0].name)
                result.append(round(distance.Value(),6))
        assert np.array_equal(np.array(before)>1.e-5,np.array(after)>1.e-5)
        assert max(np.abs(np.array(before)-after))<.51
        assert after[15]==0 and min(after[16:19])>=min(before[16:19])
        posts[hand]=dict(names=[p.name for p,*_ in pairs[1:]],before=before,after=after)
    return posts


def report(root,ref,make=False,record=False):
    option=root/'STEP'/f'{OPTION}.step'
    receipt=root/'Checks'/f'{OPTION}.json'
    items=catalogue()
    survey=study(ref)
    series=skins()
    if make:
        temp=option.with_suffix('.pending')
        exchange(items,temp)
        parts=readback(items,temp)
        os.replace(temp,option)
    else:
        parts=readback(items,option)
    payload=dict(schema=1,model='R26',unit='mm',configuration=spec('R26','angle'),
                 master=digest(root/'STEP/R26.step'),modelGLB=digest(root/'GLB/R26.glb'),
                 step=digest(option),parts=parts,skins=series,outline=survey,mounts=seating(),
                 source={f:digest(HERE/f) for f in ('track_r26_check.py','track_r26_kit.py',
                         'track_sections.py','track_sills.py','track_radiators.py','step.py')})
    encoded=json.dumps(payload,separators=(',',':'),allow_nan=False)+'\n'
    if make or record:
        scratch=receipt.with_suffix('.pending')
        scratch.write_text(encoded,encoding='utf8')
        os.replace(scratch,receipt)
    else:assert json.loads(receipt.read_bytes())==json.loads(encoded)
    print(OPTION,len(parts),'valid reimported solids',option.stat().st_size,'bytes')
    print({k:v['mae768'] for k,v in survey.items()},[f['widest'] for f in series.values()])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('track',type=Path)
    parser.add_argument('reference',type=Path)
    parser.add_argument('--export',action='store_true')
    parser.add_argument('--record',action='store_true')
    args=parser.parse_args()
    report(args.track,args.reference,args.export,args.record)
