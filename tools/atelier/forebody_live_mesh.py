"""Projection of the confirmed nose nets and visible Halo hardware to Metal.

Use the installed control points without a second geometric fit. The mobile
draw shares the two feet across the grid. Split the concealed interface on
the *outside* of the foot, so each constructor keeps its own exposed arc.
The editable STEP keeps the complete internal seat. All linear units are mm.
"""
from functools import lru_cache
from pathlib import Path
import json
import math
import numpy as np
from geometry import Piece
from forebody_axle import raw,inflate,rebalance
from sculpt import part_mesh

PLANS=json.loads(Path(__file__).with_name('forebody_cap_profiles.json').read_bytes())
STOPS={'W17':158.,'SF-26':164.,'MCL40':168.25,'RB22':158.,'AMR26':164.,
       'A526':158.,'FW48':158.,'VCARB-03':164.,'VF-26':158.,'R26':158.,'MAC-26':171.25}
NAMES=('Halo foot','Halo retention collar','Halo retention pin')
# Offsets belong only to the hidden faying surfaces. Each pair trades
# clearance against chord tolerance on its own arc. Both the double
# mesh and the 1/8 mm mobile grid are validated without moving a grid
# coordinate to rescue a flipped triangle.
CLEARANCE={'W17':(.26,.12),'SF-26':(.28,.12),'MCL40':(.30386,.217),
           'RB22':(.28,.12),'AMR26':(.24317,.12),'A526':(.26,.12),
           'FW48':(.27,.12),'VCARB-03':(.232,.12),'VF-26':(.26,.2),
           'R26':(.24215,.217),'MAC-26':(.28142,.12)}


def shared_items(parts):
    result=[fitting(p)if p.name in NAMES else p for p in parts]
    assert sum(p.name in NAMES for p in parts)==6
    return result


def fitted(c,parts):
    arc=beam(c,parts,*CLEARANCE[c])
    new=seal(c,parts)
    return shared_items([arc if p.name=='Halo'else p for p in new])


def seal(c,items):
    from forebody_intakes import revise
    from forebody_caps import revised
    from forebody_front_package import fingerprint
    data=PLANS[c]
    assert fingerprint(items[0].data[0])==data['parent']
    if 'survey'in data:return revise(c,items,data)
    return revised(c,items,data['moves'])[0]


def wrap(piece,packet):
    return Piece(piece.name,piece.group,piece.material,'installed',packet)


def body(pair):
    verts,tri=pair
    return raw(verts[:,:3],tri)


def turned(side,profile,segments=24,hexagon=False):
    """A closed lathe section with real chamfers and a recessed tool socket.
    The final two rings of the drive follow a six-sided polygon on the
    original 15 degree index. Winding uses the Y-up phone coordinate frame.
    """
    a=np.arange(segments)*math.tau/segments
    trans=np.column_stack((np.cos(a),-np.sin(a)))
    origin=np.array([132.,726.,side*243.])
    verts=[];tris=[];below=None
    for i,(r,y)in enumerate(profile):
        start=len(verts)
        if r==0.:
            ring=[start]*segments
            verts.append(origin+[0,y,0])
        else:
            radial=r
            if hexagon and len(profile)-3<=i<len(profile)-1:
                offset=a+side*math.pi/12
                radial=(2.5/np.cos((offset%(math.pi/3))-math.pi/6))[:,None]
            ring=list(range(start,start+segments))
            plane=trans*radial
            verts.extend(np.column_stack((plane[:,0],np.full(segments,y),plane[:,1]))+origin)
        if below is not None:
            for j in range(segments):
                k=(j+1)%segments
                if below[k]!=below[j]:tris.append([below[j],below[k],ring[k]])
                if ring[k]!=ring[j]:tris.append([ring[k],ring[j],below[j]])
        below=ring
    return raw(verts,tris)


@lru_cache(None)
def bore(side):
    # A small clearance on the packed grid keeps the tapered metal seat
    # separate from the composite under both position quantisations.
    return turned(side,[(0,-21.25),(14.26,-21.25),(11.14,16.),(0,16.)],32)


def fixing(side,pin):
    if not pin:
        return turned(side,[(0,-21.),(14.,-21.),(12.03,2.64),(11.67,3.),
                  (9.49,3.),(9.34,2.875),(9.20,2.875),(9.04,3.),
                  (6.47,3.),(6.25,2.78),(6.25,-.125),(0.,-.125)],32)
    return turned(side,[(0,0.),(5.81,0.),(6.,.19),(6.,4.65),(5.65,5.),
                 (5.,5.),(4.88,4.875),(4.68,4.875),(4.53,5.),
                 (3.14,5.),(2.5,4.53),(2.5,2.86),(0.,2.86)],24,True)


def solid(item,shape,tolerance=0.):
    from compact_faces import display_faces,face_signs
    assert not shape.is_empty()
    if tolerance:
        smaller=shape.simplify(tolerance)
        assert abs(smaller.volume()/shape.volume()-1)<.0003
        shape=smaller
    mesh=shape.calculate_normals(41.).to_mesh64()
    v,f=mesh.vert_properties,mesh.tri_verts.astype('i')
    verts=np.column_stack((v,np.full(len(v),item.group*32+item.material)))
    verts,f=rebalance(verts,f)
    data=verts.astype('f')
    packed=np.rint(np.c_[data[:,:3]*8,data[:,3:6]*32767,data[:,6]]).astype('<i2')
    screen=display_faces(packed,f,data)
    assert face_signs(packed,screen)[0].min()>0
    assert np.max(abs(packed[:,:3]/8-data[:,:3]))<=.062501
    return wrap(item,(verts,f))


def fitting(item):
    assert item.name in NAMES
    mesh=part_mesh(item)
    side=int(np.sign(mesh[0][:,2].mean()))
    assert abs(side)==1
    if item.name==NAMES[0]:
        return solid(item,body(mesh)-bore(side),.075)
    return solid(item,fixing(side,item.name==NAMES[2]))


def beam(c,parts,margin=.24,tolerance=.12):
    q,=[p for p in parts if p.name=='Halo']
    arch=body(part_mesh(q)).trim_by_plane((-1.,0.,0.),-STOPS[c])
    pads=[p for p in parts if p.name=='Halo foot']
    assert len(pads)==2
    for pad in pads:
        mesh=part_mesh(pad)
        side=int(np.sign(mesh[0][:,2].mean()))
        arch=arch-body(inflate(mesh,margin))-bore(side)
    shells=sorted(arch.decompose(),key=lambda s:-s.volume())
    assert sum(s.volume() for s in shells[1:])<.03
    return solid(q,shells[0],tolerance)
