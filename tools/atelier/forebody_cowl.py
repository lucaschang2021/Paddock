"""Forward cockpit lips, developed directly on the fitted nose. Millimetres, +Y up.

The front post, camera, its window and the two sides of the cockpit opening
are datums. Each return is a separate rounded solid, with a small allowance
for the joint. The guide dimensions describe an exterior study inferred from
the local reference photographs. They are not hidden production dimensions.
"""
from dataclasses import replace
import numpy as np
from geometry import Piece,axial,periodic,sample

NAME='Halo front return'
TUB='Survival cell and nose'
RAIL='Cockpit surround'
CAMERA='Nose camera'
PROTECT=(TUB,RAIL,CAMERA,'Camera window','Halo post')

# Half span, onset relative to camera, chord, shoulder sweep, aft bow,
# lift at inboard/mid/outboard stations, outer chord ratio, crown bias.
# The SF lip spans the upper fairing. MCL and Aston use short fillets.
LINES={
    'W17':     (164., -8.,129.,  6.,18., 13.6,11.2, 7.2,.65,.48),
    'SF-26':   (201.,-25.,144., 22.,13., 16.5,20.5,18.5,.78,.68),
    'MCL40':   ( 82., -6.,112., 35., 5., 10.4, 7.7, 4.5,.54,.28),
    'RB22':    (137.,-12.,125., 17.,12., 13.3,10.2, 8.4,.66,.35),
    'AMR26':   (101., -6., 99., 22., 7.,  9.1, 5.3, 4.5,.58,.24),
    'A526':    (155.,-16.,138., 39.,13., 21.0,15.8, 6.3,.55,.60),
    'FW48':    (171.,-12.,131.,  9.,22., 11.9, 9.8, 7.1,.74,.79),
    'VCARB-03':(134., -5.,106., 12., 4., 10.7, 8.2, 7.8,.66,.46),
    'VF-26':   (192.,-28.,127., -9.,13., 15.9,11.2,12.1,.91,.42),
    'R26':     (102., -7.,137., 44., 7., 13.6, 8.8, 3.8,.54,.58),
    'MAC-26':  (139., -6.,114.,  9.,24., 10.8, 7.2, 6.5,.68,.50)}
# Tint, microroughness, metal fraction and coat. In the mobile layer
# these same values drive the optical return below the post.
RESIN={
 'W17':('14161a',.281,.19,.199), 'SF-26':('14151a',.317,.10,.168),
 'MCL40':('13141b',.361,.07,.121),'RB22':('101a35',.344,.08,.126),
 'AMR26':('005849',.239,.48,.275),'A526':('ec88b9',.302,.163,.205),
 'FW48':('0b359a',.264,.41,.198),'VCARB-03':('f4f2ec',.306,.12,.17),
 'VF-26':('b90b18',.324,.086,.16),'R26':('38383d',.279,.52,.212),
 'MAC-26':('1c202a',.285,.245,.193)}

# Periodic section, from the rolled leading edge along the top. The
# centre is deliberately fuller towards the rear on some constructors.
RING=np.array([(0.,.14),(.012,.34),(.082,.58),(.225,.78),
               (.431,.976),(.626,1.017),(.836,.926),(.946,.764),
               (.997,.480),(1.,.146),(.986,.012),(.931,0.),
               (.738,0.),(.463,0.),(.233,0.),(.069,0.),(.006,.008)])
GUIDE=np.array([0.,.009,.037,.168,.35,.568,.745,.879,.967,.993,1.])


def section_table(part):
    net=part.data[0]
    assert net.ndim==3 and np.max(np.ptp(net[:,:,0],axis=1))<1.e-5
    # Use the actual shell knots including the assembly seam.
    p=sample(replace(part,data=(net,24,7)))[0]
    take=(p[:,0,0]>-1190.)&(p[:,0,0]<-530.)
    p=p[take]
    assert len(p)>2
    assert np.all(np.diff(p[:,0,0])>-.0001)
    return p


def upper(table,x,z):
    """Return the upper intersection of the vertical line and a ruled
    interpolation of densely evaluated analytic sections. Use small slabs
    so even an inspection call fits on modest machines."""
    grid=table[:,0,0]
    x,z=np.broadcast_arrays(x,z)
    out=np.full(x.size,-1.e4)
    take=np.flatnonzero((x.ravel()>=grid[0])&(x.ravel()<=grid[-1]))
    for j in range(0,len(take),384):
        idx=take[j:j+384]
        X=x.ravel()[idx]
        Z=z.ravel()[idx,None]
        a=np.searchsorted(grid,X,'right').clip(1,len(grid)-1)
        t=(X-grid[a-1])/(grid[a]-grid[a-1])
        p=table[a-1]+t[:,None,None]*(table[a]-table[a-1])
        dz=np.roll(p[:,:,2],-1,axis=1)-p[:,:,2]
        u=(Z-p[:,:,2])/np.where(abs(dz)<1.e-12,1.e-12,dz)
        h=p[:,:,1]+u*(np.roll(p[:,:,1],-1,axis=1)-p[:,:,1])
        out[idx]=np.where((u>=0.)&(u<=1.),h,-1.e4).max(axis=1)
    return out.reshape(x.shape)


def reference(parts):
    camera,=[p for p in parts if p.name==CAMERA]
    shell,=[p for p in parts if p.name==TUB]
    rail,=[p for p in parts if p.name==RAIL and p.data[0][:,:,2].mean()>0]
    assert len([p for p in parts if p.name==RAIL])==2
    skin=section_table(shell)
    rim=section_table(rail)
    def height(x,z):
        core=upper(skin,x,z)
        wall=upper(rim,x,z)
        return np.maximum(core,wall)
    cam=sample(replace(camera,data=(camera.data[0],8,6)))[0].reshape(-1,3)
    return height,cam


def controls(code,base):
    height,cam=reference(base)
    span,onset,chord,rake,sweep,h0,hm,h1,taper,crown=LINES[code]
    datum=float(cam[:,0].min())
    inside=float(cam[:,2].max())+.89
    t=GUIDE[:,None]
    z=inside+(span-inside)*t
    knee=t*(1.-t)*4.
    root=np.clip(1.-t/.054,0.,1.)**2
    tail=np.clip((t-.923)/.077,0.,1.)**2
    start=(datum+onset+rake*t*t+sweep*knee+3.6*root+5.6*tail)
    length=chord*(1.-(1.-taper)*t**1.58)-6.8*root-11.4*tail
    x0,shape=RING.T
    u=x0+(.5-crown)*x0*(x0-1.)*1.4
    x=start+length*u
    z=np.broadcast_to(z,x.shape)
    lift=h0+(h1-h0)*t+(hm-.5*(h0+h1))*knee
    lift*=1.-.26*root-.34*tail
    foot=height(x,z)
    assert foot.min()>490,(code,foot.min())
    # The control net is a convex combination. Correct for drift on the
    # outer roll without cutting into the reference shoulder. Only the
    # underside is fitted, preserving each curved radial section.
    y=foot+.57+lift*shape
    net=np.stack([x,y,z],axis=2)
    A=axial(len(t),4)[0]
    B=periodic(len(RING),3)[0]
    def grid(k):return A@net[:,:,k]@B.T
    skin=height(grid(0),grid(2))
    for _ in range(5):
        gap=(grid(1)-skin).min(axis=1)
        err=.54-gap
        if abs(err).max()<.06:break
        delta=np.linalg.lstsq(A,err,rcond=None)[0].clip(-1.5,2.1)
        net[:,:,1]+=delta[:,None]*.82
    for _ in range(4):
        loss=np.maximum(0.,.45-(grid(1)-skin).min(axis=1))
        if loss.max()<.005:break
        net[:,:,1]+=np.max(loss[:,None]*A/(A*A).sum(1)[:,None],axis=0)[:,None]
    # Quantization safety is tested on the actual display triangles too.
    return net


def pair(code,base):
    right=controls(code,base)
    left=right[::-1].copy()
    left[:,:,2]*=-1.
    # Spending samples on the rolling section, rather than on an
    # additional longitudinal row, keeps the packed mesh below 100 MiB.
    cuts=(2.5,3.5,4.5,5.5,6.5,7.5)
    if code in ('SF-26','MCL40','W17','FW48'):cuts=(1.5,)+cuts
    return [Piece(NAME,6,11,'skin',(a,2,1),section_samples=cuts)for a in (left,right)]


def entry(code):
    from assembly import specific
    from forebody_drive import face
    from forebody_live_mesh import seal
    from grid import GRID
    c=next(t for t in GRID if t.code.replace(' ','-')==code)
    base=seal(code,face(c,specific(c)))
    return c,base,pair(code,base)
