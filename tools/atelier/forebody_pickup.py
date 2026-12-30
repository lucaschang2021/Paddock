"""One-sided R26 intake bracket in the track photographs. Dimensions in mm.

The two through-dark spots in the end face are represented as blind counterbores.
Their depth, the section behind the rolled nose and the shoe are interpretations.
Use a separate test-rake variant for instrumented sessions.
"""
from dataclasses import replace
from hashlib import sha256
import numpy as np

CODE='R26'
IDS=(277,278,279,280)
SHOE,CASE,ARM,LENS=IDS
ROOT=224
END=219.
PORTS=((124.5,941.25),(167.25,941.25))
RADIUS=5.5
LAND=.875
DEPTH=8.25
JOIN=145.


def stamp(p):
    if p.kind=='installed':
        v,f=p.data
        return sha256(np.ascontiguousarray(v,dtype='<f8').tobytes()+
                      np.ascontiguousarray(f,dtype='<i4').tobytes()).hexdigest()
    assert p.kind=='skin'
    return sha256(np.ascontiguousarray(p.data[0])).hexdigest()


def rim(z,x,y,a,b,p=.71):
    t=np.arange(16)*(np.pi/8.)
    def power(v,k):return np.sign(v)*np.abs(v)**k
    c=np.cos(t)
    return np.column_stack((x+a*power(c,p),y+b*power(np.sin(t),p)+1.15*c,
                            np.full(16,z)))


def footing():
    # A raked seat follows the roll-hoop shell. It cannot project into
    # the inner channel or the centre dividers.
    face=rim(0.,150.,939.4,52.,21.5,.65)
    face[:,2]=120.+.083*(face[:,0]-155.)-.488*(face[:,1]-939.8)-2.8
    return np.stack([face,face+[0.,0.,2.25],
                     rim(137.,150.,939.4,52.,21.5,.65),
                     rim(140.,152.,939.4,51.,21.15,.65),
                     rim(144.,155.,939.8,47.5,19.5,.65),
                     rim(JOIN,155.,939.8,47.,19.25,.65)])


def beam():
    # The outside edge is blunt. The narrow rolled section of the previous
    # mirrored blades could not accommodate the two visible apertures.
    return np.stack([rim(JOIN,155.,939.8,46.6,18.9,.65),
                     rim(157.,155.,939.8,46.6,18.9,.65),
                     rim(209.,155.,939.8,46.6,18.9,.65),
                     rim(END,155.,939.8,46.6,18.9,.65),
                     rim(END,155.,939.8,44.6,16.9,.65)])


def pod(front):
    # Fairing and separate face collar. Keep the joints transverse to
    # the direction of travel and allow a catchlight at the front.
    t=np.arange(12)*(np.pi/6)
    vals=([(120.,961.4,11.),(121.25,961.4,12.8),(126.5,961.4,13.),(130.,961.4,13.)]
          if front else [(130.,961.4,13.3),(134.,961.4,14.4),(212.,964.,14.),(216.,964.,8.8)])
    return np.array([np.column_stack((np.full(12,x),y+r*np.cos(t),199.8-.052*(x-120.)+r*np.sin(t))) for x,y,r in vals])


def blank(car,parts):
    assert car.id=='audi' and parts[ROOT].name=='Roll hoop intake'
    out=list(parts)
    for i,xyz,sub in ((SHOE,footing(),3),(CASE,pod(False),3),(ARM,beam(),2),(LENS,pod(True),3)):
        p=parts[i]
        assert p.group==5 and p.material==0 and p.kind=='skin' and not p.seams and not p.lining
        assert p.name==('Airbox horn' if i in (SHOE,ARM) else 'Intake end nib')
        out[i]=replace(p,data=(xyz,sub,2),packed_fan=True)
    return out


def drill(shape):
    from OCP.gp import gp_Ax2,gp_Dir
    from step import point
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
    from forebody_clevis import cut,tube
    for x,y in PORTS:
        shape=cut(shape,tube(np.array([x,y,END-DEPTH]),np.array([x,y,END+1.]),RADIUS),'socket')
        tool=BRepPrimAPI_MakeCone(gp_Ax2(point(x,y,END-LAND-.25),gp_Dir(0,-1,0)),
                                  RADIUS-.25,RADIUS+LAND+.75,LAND+1.)
        shape=cut(shape,tool.Solid(),'entry chamfer')
    return shape


def holes(v,f,n,segments):
    """Replace only the planar outer cap with a two-pocket face.

    Reuse five redundant axial rows of the nearly constant beam as five
    rings per pocket in the 1/8 mm native mesh. Preserve packet sizes.
    """
    from scipy.spatial import Delaunay
    count=len(v)
    assert len(f)>=n-2
    end=v[-n:]
    assert np.max(abs(end[:,2]-END))<1.e-7 and np.min(end[:,5])>.999
    assert f[-(n-2):].min()>=len(v)-n
    t=np.arange(segments)*2.*np.pi/segments
    # Increasing angle on the face, then decreasing Z into the cavity.
    unit=np.column_stack((np.cos(t),np.sin(t)))
    pts=[v]
    tris=[f[:-(n-2)]]
    anchors=[np.arange(len(v)-n,len(v))]
    for x,y in PORTS:
        ring=np.arange(count,count+segments)
        anchors.append(ring)
        for j,(radius,depth,nz) in enumerate((
                (RADIUS+LAND+.35,0.,1.),(RADIUS+LAND,0.,.924),
                (RADIUS,LAND,.383),(RADIUS,DEPTH-.375,0.),(RADIUS,DEPTH,.924))):
            z=END-depth
            vertex=np.column_stack(([x,y]+radius*unit,np.full(segments,z),
                                    -np.sqrt(max(0.,1.-nz*nz))*unit,np.full(segments,nz),
                                    np.full(segments,end[0,6])))
            pts.append(vertex)
            if j:
                r=ring+(j-1)*segments
                s=np.roll(r,-1)
                tris.extend((np.column_stack((r,s,r+segments)),
                             np.column_stack((s,s+segments,r+segments))))
        r=ring+4*segments
        tris.append(np.column_stack((np.full(segments-2,r[0]),r[1:-1],r[2:])))
        count+=5*segments
    xyz=np.concatenate(pts)
    anchors=np.concatenate(anchors)
    face=anchors[Delaunay(xyz[anchors,:2]).simplices]
    centre=xyz[face,:2].mean(1)
    keep=np.min(np.linalg.norm(centre[:,None]-np.array(PORTS),axis=2),axis=1)>RADIUS+LAND+.1
    # Avoid filtering by circumcircle near the entry. The radial gap from
    # the centre of any filler triangle to its socket identifies it uniquely.
    mouth=(face-len(v))//(5*segments)
    internal=(mouth[:,0]>=0)&(np.ptp(mouth,axis=1)==0)
    assert np.all(keep==~internal)
    tris.append(face[~internal])
    tri=np.asarray(np.vstack(tris),dtype=np.int64)
    assert len(tri)==len(f)+segments*20 and len(xyz)==len(v)+segments*10
    return xyz,tri


def installed(car,parts):
    from sculpt import part_mesh
    out=blank(car,parts)
    v,f=part_mesh(out[ARM])
    data=holes(v,f,32,16)
    out[ARM]=replace(out[ARM],kind='installed',data=data,packed_fan=False)
    for i in IDS:
        assert tuple(t.shape for t in part_mesh(parts[i]))==tuple(t.shape for t in part_mesh(out[i]))
    return out
