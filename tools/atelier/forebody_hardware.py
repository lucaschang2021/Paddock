"""Machine the aft Halo joint on the measured shoulders without touching the bow.

The centre of each latch follows its parent. The recess, machining relief
and driver geometry are proposals for an exhibition model, not factory data.
"""
from argparse import ArgumentParser
from pathlib import Path
import math

from OCP.gp import gp_Pnt,gp_Dir,gp_Ax1,gp_Vec
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon,BRepBuilderAPI_MakeFace
from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol,BRepPrimAPI_MakePrism
from forebody_mount import (source,locate,core,verify,digest,read,save,volume,
                           broad,export,reimport,check,CARS,shapes,TopAbs_SOLID)
import forebody_mount
import forebody_burial
from forebody_burial import stop,shorten,depth
from forebody_arch import trim,overlap,mass
import numpy as np

KIT=dict(study='Halo pivot seats',
         modules={0:'Cross member',1:'Mounting feet',2:'Recessed collars',3:'Turned pins'})
TRIAL='39021f1961c5cca22fd5c9466374977ed1bb0e86a5b29a05446c54cd84832c17'


def plate(outline):
    polygon=BRepBuilderAPI_MakePolygon()
    for vertex in outline:polygon.Add(gp_Pnt(*vertex))
    polygon.Close()
    return BRepBuilderAPI_MakeFace(polygon.Wire(),True).Face()


def turned(origin,stations):
    x,y,z=origin
    section=plate([(x+r,y,z+h)for r,h in stations])
    rot=BRepPrimAPI_MakeRevol(section,gp_Ax1(gp_Pnt(x,y,z),gp_Dir(0.,0.,1.))).Shape()
    result,=shapes(rot,TopAbs_SOLID)
    check(result)
    return result


def bolt(a,b):
    x,y,z=broad(b).mean(axis=0)
    assert abs(x-132.)<.02 and abs(abs(y)-243.)<.02 and abs(z-728.5)<.02
    centre=(132.,math.copysign(243.,y),726.)
    x,y,z=centre
    # Protect the contact cylinders below the rim. Leave a seating shoulder,
    # a fine annular witness groove and a 60-degree repeating socket.
    pin=turned(centre,[(0.,0.),(5.81,0.),(6.,.19),(6.,4.65),(5.65,5.),
                        (4.96,5.),(4.87,4.91),(4.68,4.91),(4.59,5.),
                        (3.08,5.),(2.36,4.28),(0.,4.28)])
    radius=5./math.sqrt(3.)
    phase=math.copysign(math.pi/12,y)
    key=plate([(x+radius*math.cos(t+phase),y+radius*math.sin(t+phase),z+2.86)
               for t in np.arange(6)*math.pi/3])
    tool=BRepPrimAPI_MakePrism(key,gp_Vec(0.,0.,3.)).Shape()
    pin=trim(pin,[tool])
    # Keep the 1:12 taper in full contact with the original bored surfaces.
    ring=turned(centre,[(0.,-21.),(14.,-21.),(12.03,2.64),(11.67,3.),
                         (9.45,3.),(9.38,2.92),(9.19,2.92),(9.12,3.),
                         (6.22,3.),(6.,2.78),(6.,0.),(0.,0.)])
    assert .945<mass(ring)/mass(a)<1. and .75<mass(pin)/mass(b)<1.
    return ring,pin


FIRST='95280bee8c3c164dc5274501ce310c0d64a8a8ef5a3402b9d9c448010641dd90'
# The short stop crosses a knot in these three pad surfaces. Put the
# end in a continuous part of the pad, retaining the whole flat seat.
DEEP={'SF-26','AMR26','VCARB-03'}

def create(car,items,raw):
    beam,sides=locate(items,raw)
    x,cover=stop(items)
    if car.code.replace(' ','-')in DEEP:
        x=164.
        cover=float(depth(items,np.array([x]))[0][0])
        assert cover>.10
    original=raw[beam]
    clipped=shorten(original,x)
    core_in={**raw,beam:clipped}
    made,modes,mirror=core(car,items,core_in)
    for pad,ring,pin in sides:
        made[ring],made[pin]=bolt(raw[ring],raw[pin])
        modes[pin]=(3,3)
    assert set(made)==set(raw)
    excess=depth(items,np.arange(175.,212.,.25))[0]
    return made,modes,dict(station=x,cover=cover,
                           peakExcess=max(0.,-float(excess.min())),
                           removed=mass(original)-mass(clipped),mirror=mirror)


def inspect(parts,stock,built,info):
    matches=verify(parts,stock,built)
    member,sides=locate(parts,built)
    # Bounding boxes can include the unused B-spline support outside a
    # trim. Check both planar end faces, and the solid past the plane.
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    x=info['station']
    caps=[]
    for shape in shapes(built[member],TopAbs_FACE):
        face=TopoDS.Face(shape)
        surface=BRepAdaptor_Surface(face)
        if surface.GetType()!=GeomAbs_Plane:continue
        plane=surface.Plane()
        if abs(plane.Axis().Direction().X())<.99999999:continue
        low,high=broad(face)
        if abs(plane.Location().X()-x)<.0002 and high[2]-low[2]>49.:
            caps.append([float(q)for q in (low[1],high[1])])
    assert len(caps)==2 and max(p[0]for p in caps)>150. and min(p[1]for p in caps)<-150.,caps
    guard=BRepPrimAPI_MakeBox(gp_Pnt(x+.002,-500.,350.),gp_Pnt(480.,500.,1200.)).Shape()
    assert overlap(built[member],guard)<.0001
    info['ends']=caps
    assert info['cover']>.09
    for foot,ring,pin in sides:
        assert abs(broad(built[pin])[1,2]-731.)<.002
        assert abs(broad(built[ring])[1,2]-729.)<.002
    return matches


def package(root,code,trial=False):
    path=root/(code+'-Mount.step')
    tmp=path.with_suffix('.pending')
    note=root/'Checks'/(code+'-Mount.json')
    h=digest(Path(__file__))
    libs={Path(o.__file__).name:digest(Path(o.__file__))for o in (forebody_burial,forebody_mount)}
    assert not tmp.exists()and not any(p.is_symlink()for p in (path,note,tmp))
    old=None
    if path.exists() or note.exists():
        old=read(note)
        assert old['sha256']==digest(path)and all(digest(root/k)==v for k,v in old['source'].items())
        if old['method']==h:
            assert old['libs']==libs
            print('Current',code,flush=True)
            return old
        if old['method']==FIRST:
            assert code not in DEEP and old['libs']==libs and len(old['items'])==7
            c=CARS[code]
            items,stock,files=source(root,c)
            assert files==old['source']
            x,cover=stop(items)
            state=old['seat']
            assert x==state['station'] and abs(state['cover']-cover)<1e-6
            loaded=reimport(path,c,old['items'],**KIT)
            pairs=inspect(items,stock,loaded,state)
            assert len(pairs)==len(old['contact'])==12 and digest(path)==old['sha256']
            old.update(contact=pairs,producer=FIRST,method=h)
            if not trial:save(note,old)
            print('Revalidated',code,x,flush=True)
            return old
        assert old['method']==TRIAL==libs['forebody_mount.py'] and len(old['items'])==5
    print('Read',code,flush=True)
    c=CARS[code]
    items,stock,files=source(root,c)
    work,modes,bounds=create(c,items,stock)
    print('Seat',code,bounds,flush=True)
    try:
        rows=export(tmp,c,dict(work=work,parts=items,modes=modes,original=len(items)),**KIT)
        built=reimport(tmp,c,rows,**KIT)
        assert set(built)==set(work)
        pairs=inspect(items,stock,built,bounds)
        for r in rows:r['stock']=volume(stock[r['local']])
        proof=dict(file=path.name,code=code,sha256=digest(tmp),method=h,libs=libs,
                   source=files,items=rows,seat=bounds,contact=pairs,mirrorToleranceMM=bounds['mirror'])
        assert h==digest(Path(__file__))
        if old:
            proof['trial']=dict(sha256=old['sha256'],method=old['method'])
            assert digest(path)==old['sha256']
        if not trial:
            tmp.replace(path)
            save(note,proof)
        print('Seated',code,len(pairs),round(bounds['cover'],4),max(q['after']for q in pairs),flush=True)
        return proof
    finally:
        if tmp.is_file()and not tmp.is_symlink():tmp.unlink()


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('codes',nargs='+',choices=CARS)
    ap.add_argument('--trial',action='store_true')
    a=ap.parse_args()
    assert __debug__
    for code in a.codes:package(a.folder,code,a.trial)
