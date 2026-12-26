"""Track cockpit surround. Preserve the feet, the swept section and head space.

The trims fit the external fairings to the individual photographed silhouettes.
They are not dimensions for a homologated secondary roll structure.
"""
import numpy as np
from geometry import sample, section, unit
from track_mould import insert

# In mm. Ring offset and heights, bend tension and depth, upper and
# lower rails of the return, forward fairing and aft lip.
BOW = {
    'mercedes': (19, 9, -29.89, -5.15, 26, -34.96, -25.1, 2.82, -37.05, 11.39, -16.29),
    'ferrari': (3.93, 0.45, 7.85, 1.9, 21.43, -4.2, -28.16, -15.69, -7.99, 0.84, -12.74),
    'mclaren': (-3, 1.93, 13.2, -10.72, 26, -18.25, -30.84, -3.59, -22.55, 4.03, -4.91),
    'redbull': (-5.93, -7.77, 10.14, 1.66, 22.59, -8.97, -22.05, -6.16, -25.34, 6.11, -7.68),
    'aston_martin': (-1.77, -0.62, 4.74, 0.66, 5.13, -5.57, -8.88, 3.17, -8.71, 9.78, -0.39),
    'alpine': (-0.31, -30.14, 6.28, -1.54, 24.41, -15.93, -29.76, -4.66, -27.79, 4.74, -11.97),
    'williams': (-4.21, -6.19, 11.78, -4.05, 6.79, -6.36, -19.92, -11.18, -7.31, 8.34, -1.68),
    'rb': (2.87, 1.04, 9.37, 2, 26, -6.96, -28.67, -8.55, -21.85, 7.91, 4.7),
    'haas': (-5.33, -10.66, 9.23, 1.61, 11.18, -12.17, -24.43, -13.9, -18.2, 9.2, -12.95),
    'audi': (-2.19, -5.66, 8.22, -2.94, 14.29, -14.75, -23.35, 0.44, -4.83, 11, -7.33),
    'cadillac': (6.09, 5.9, 0.65, -1.44, 26, -18.6, -39.06, -13.5, -26.77, -3.12, -1.31),
}

# Individual heights fair the side arms between the mounting feet and
# the measured bow. Keep the Y component strictly rising, even on W17.
ARMS = {
    'mercedes': (706.02, 734.3, 759.83, 784.76, 805.5),
    'ferrari': (706.06, 735.28, 764.25, 799.29, 819.86),
    'mclaren': (711.8, 746.75, 778.89, 812.97, 829.93),
    'redbull': (702.08, 726.85, 752.05, 801.59, 822.14),
    'aston_martin': (709.23, 741.22, 770.62, 822.5, 840.71),
    'alpine': (694.7, 711.06, 728.69, 760.77, 780.56),
    'williams': (707.93, 738.41, 766.42, 807.4, 823.83),
    'rb': (708.08, 739.58, 770.49, 813.62, 833.63),
    'haas': (703.41, 729.34, 754.65, 793.09, 812.2),
    'audi': (705.2, 733.46, 761.56, 813.79, 834.26),
    'cadillac': (712.58, 748.95, 783.65, 811.55, 832.02),
}


def make_halo(a,c,p,halo_arch):
    settings=BOW[c.id]
    foot,top,height=p.cockpit[:3]
    base=p.nose[-1]
    dx,dy,mid,tension,depth,rise,face,shoe,elbow,lip,reach=settings
    top+=dx
    height+=dy
    # Mirror the authored inner rail, then follow the tangent to the front post.
    a1,a2,a3,a4,a5=ARMS[c.id]
    crown=[
        (203,677,237),(94,a1,249),(-24,a2,264),(-153,a3,272),
        (top+235,a4,268),(top+132,a5,251),
        (top+61,height-12+mid*.40,202),(top+17,height-3+mid*.15,131),
        (top+1,height-.6,61),(top,height,0)]
    if c.id=='mercedes':
        crown=[(x+(i in (6,7))*3.,y,z+v) for i,((x,y,z),v) in enumerate(zip(crown,
            (0,4,11,18,23,22,18,16,7,0)))]
    assert np.min(np.diff([y for _,y,_ in crown]))>0.
    arch=[(x,y,-z) for x,y,z in crown]+crown[-2::-1]
    halo_arch(a,arch)
    # Section planes turn through the elbow. Preserve the buried mounting
    # shoe at the tub. Extend the inner fairing slightly under the junction.
    width=top-foot
    peak=height+26.
    h=peak-base
    # Distances from the crown measured forward (first axis) and down.
    rows=[
        (width+32,h+44,width-107,h+44,14),
        (width+21+shoe,h-5,width-114+elbow,h-5,12),
        (.85*width+face,.55*h-rise*.46,.545*width+elbow,.71*h,10.5),
        (.575*width+face,.185*h-rise,.427*width+elbow*.7,.495*h+depth*.5,11.5),
        (.224*width+reach,-.003*h-.36*tension,.174*width,.296*h+depth,13),
        (-11.,-.8,-16.,.38*h+lip,19)]
    rings=[]
    for u,v,r,s,half in rows:
        current=section(0.,0.,1.,half,power=.62,n=16)
        a1=current[:,1]
        out=current.copy()
        out[:,0]=top-u+(u-r)*a1
        out[:,1]=peak-v+(v-s)*a1
        rings.append(out)
    # Add stations only at the lower lip. Turn the spine back into
    # the underside of the ring before the end cap to hide the joint.
    grid=np.array(rings)
    knots=np.array([0.,0.,0.,0.,1.,2.,3.,3.,3.,3.])
    for k in (.5,1.5,2.5):
        grid,knots=insert(grid,knots,k)
    y2=grid[-1,4,1]-height+1.8
    grid[-1,:,0]-=7.
    grid[-1,:,1]+=1.8
    def turn(x1,y1,x2,y2,r):
        out=section(0.,0.,1.,r,power=.62,n=16)
        t=out[:,1].copy()
        out[:,0]=top+x1+(x2-x1)*t
        out[:,1]=height+y1+(y2-y1)*t
        return out
    grid=np.concatenate([grid,np.array([
        turn(11.,22.,25.,y2+6.,17.),
        turn(15.,12.,23.,-10.,12.)])])
    a.skin('Halo post',11,grid,steps=6,around=2)


def fairing(lip,post,front,height,chord):
    # Fairing sides follow the new elbow. The short land along the
    # central rib is buried at its ends.
    grid=lip.data[0]
    section_points=sample(post)[0]
    upper=section_points[:,3*section_points.shape[1]//4,:2]
    approach=(1.,.89,.68,.48,.29)
    for i,row in enumerate(grid):
        u=row[:,1]
        if i<5:
            x=front-chord*approach[i]
        else:
            x=front+(-13.,6.,21.)[i-5]
        row[:,0]=x
        cap=np.interp(x,upper[:-5,0],upper[:-5,1])
        top=min(cap+(-4.,.5,1.5,1.5,1.,.6,.1,-8.)[i],height+26.4)
        bottom=top-(7.,13.,19.,27.,37.,45.,45.,26.)[i]
        f=(u-u.min())/np.ptp(u)
        row[:,1]=bottom+f*(top-bottom)
    lip.data=(grid,6,2)
    lip.packed_fan=True


def _cross(hoop,span,angle):
    # Uniform internal patches of the cubic transverse beam.
    def weights(u):
        v=u-np.floor(u)
        w=np.stack(((1.-v)**3,4.-6.*v*v+3.*v**3,1.+3.*v+3.*v*v-3.*v**3,v**3),1)/6.
        return np.floor(u).astype(int)[:,None]+np.arange(-1,3),w
    j,w=weights(span)
    k,g=weights(angle)
    rings=np.einsum('ik,ikdc->idc',w,hoop[len(hoop)//2+j])
    x=np.einsum('ij,ijk->ik',g,rings[np.arange(len(g))[:,None],k%hoop.shape[1]])
    return x,unit(x-rings.mean(axis=1))


def _neck(hoop,stem,chin,crown):
    span,widen,throat,angle=.91,5.25,.75,.66
    # Parameterise a flared collar on the curved, elliptical crossbar.
    # Positive sine is the driver's side of the stem; negative the windward lip.
    t=np.arange(16)*np.pi/8.
    a=np.sin(t)
    a[::8]=0.
    z=np.cos(t)
    z[4::8]=0.
    a=np.sign(a)*abs(a)**throat
    z=np.sign(z)*abs(z)**.76
    body=stem[:7].copy()
    mid=hoop[len(hoop)//2].mean(axis=0)
    def ring(phase,r,off,x=0.,y=0.):
        p,n=_cross(hoop,z*span*r,angle+widen*a*phase)
        q=p+n*off
        q[:,0]+=x
        q[:,1]+=y
        return q
    f0=ring(.65,.3,22.,-12.,-3.)
    f1=ring(.87,.54,5.,-2.,-.9)
    f2=ring(.98,.81,.53)
    f3=ring(1.07,1.,-.15)
    f4=ring(1.09,1.06,-.75)
    f5=ring(.94,.99,-5.)
    # Match the upper lip and retain the short return below the beam.
    top=np.maximum(-a,0.)**1.75
    bottom=np.maximum(a,0.)**3.4
    end=stem[8,4,1]-mid[1]+chin
    def profile(points,x,y,u,v):
        points[:,0]+=top*(x+mid[0]-points[:,0])+bottom*(u+mid[0]-points[:,0])
        points[:,1]+=top*(y+mid[1]-points[:,1])+bottom*(v+mid[1]-points[:,1])
    profile(f0,-42.,20.+crown,-21.,.89*end)
    profile(f1,-23.,22.+crown*.35,8.,end)
    profile(f2,-13.,23.4,21.,end+.05)
    profile(f3,-4.,23.6,24.,end+5.)
    profile(f4,1.,23.5,22.,-25.)
    profile(f5,1.,20.,16.,-14.)
    for q,s in zip((f0,f1,f2,f3,f4,f5),(.0,.4,.54,.55,.48,.24)):
        q[:,2]*=1.-s*np.maximum(a,0.)**1.5
    cap=mid+np.column_stack((a*0.-3.,-a*11.,z*span*48.))
    return np.concatenate([body,np.stack((f0,f1,f2,f3,f4,f5,cap))])

def _visor(hoop,post,original,lip):
    # A tapered triangular overhang on the windward side of the junction.
    # The terminal rings follow the curvature of the beam at each z.
    mid=hoop[len(hoop)//2].mean(axis=0)
    rail=sample(post)[0][:,24,:2]-mid[:2]
    length=mid[0]-original[0,0,0]
    half=original[:,:,2].max()
    top=rail[:np.argmax(rail[:,1])+1]
    t=np.arange(16)*np.pi/8.
    s=np.sin(t)
    s[::8]=0.
    z=np.cos(t)
    z[4::8]=0.
    h=np.sign(s)*abs(s)**.71
    across=np.sign(z)*abs(z)**.76
    fore=[]
    for pct,r,up,depth in ((1.,.046,-4.,7.),(.938,.098,1.,11.),
                            (.80,.156,2.1,15.),(.63,.284,3.,21.),(.472,.425,3.9,26.)):
        x=-length*pct
        height=np.interp(x,top[:,0],top[:,1])+up+lip
        width=half*r
        y=height-depth*(1.-h)*.5
        pts=np.column_stack((x+z*0.,y,width*across))+mid
        fore.append(pts)
    def rim(spread,turn,gap,camber=0.):
        v=0.65-(4.7+np.where(h<0.,-1.52,.0))*h*turn
        p,n=_cross(hoop,half*across*spread/65.,v)
        p+=n*gap
        p[:,1]+=camber
        return p
    fore.append(rim(.616,.59,14.,3.))
    fore.append(rim(.775,.83,4.8,2.2))
    fore.append(rim(.936,.975,.73,.5))
    fore.append(rim(1.041,1.052,.14))
    fore.append(rim(1.097,1.081,-.4))
    fore.append(rim(1.12,1.067,-2.))
    fore.append(rim(1.09,.956,-7.))
    fore.append(mid+np.column_stack((z*0.+6.,h*12.,across*half*.884)))
    return np.array(fore)


# Visible raised fairings. Arc start and stop (beam knots), half chord,
# heights above the crown at both ends and transverse washout (mm).
RAILS={
    'mercedes':     (2.39, 5.28, 16, 9.1, 7.3, 1.5),
    'ferrari':      (2.25, 4.86, 17.1, 11.3, 11.4, 2.2),
    'mclaren':      (4.07, 5.64, 12.5, 6.8, 8.4, 1.4),
    'aston_martin': (3.58, 5.09, 12.2, 5.9, 6.25, 1.55),
    'alpine':       (4.54, 5.78, 13.2, 10.6, 6.5, 1.7),
    'williams':     (3.5, 5.42, 14.6, 8.6, 10.5, 1.5),
    'cadillac':     (2.19, 5.78, 15, 8.2, 7.1, 1.3),
}
RAIL='Halo crown vane'


def _spine(grid,span):
    v=span-np.floor(span)
    w=np.stack(((1.-v)**3,4.-6.*v*v+3.*v**3,1.+3.*v+3.*v*v-3.*v**3,v**3),1)/6.
    dw=np.stack((-3.*(1.-v)**2,9.*v*v-12.*v,3.+6.*v-9.*v*v,3.*v*v),1)/6.
    pos=len(grid)//2+np.floor(span).astype(int)[:,None]+np.arange(-1,3)
    anchors=grid.mean(axis=1)[pos]
    p=np.einsum('ij,ijk->ik',w,anchors)
    t=unit(np.einsum('ij,ijk->ik',dw,anchors))
    out=unit(np.cross(t,[0.,1.,0.]))
    return p,np.cross(out,t),out


def _blades(a,car,hoop):
    if car.id not in RAILS:return
    start,stop,half,front,aft,twist=RAILS[car.id]
    table=np.array([
        (0.,.56,2.7,.0),(.022,.89,3.6,.0),(.053,1.,4.2,.0),
        (.21,1.,5.6,.1),(.33,.94,6.1,.86),(.44,.91,6.6,1.),
        (.61,.88,6.1,.98),(.7,.92,5.9,.33),(.85,.91,4.7,.0),
        (.965,.8,3.4,.0),(.992,.57,3.2,.0),(1.,.41,2.55,.0)])
    span=start+(stop-start)*table[:,0]
    pos,up,across=_spine(hoop,span)
    ceiling=np.ptp(hoop[:,:,1],axis=1)[len(hoop)//2:]*.49
    rows=[]
    for i,(t,w,depth,heel) in enumerate(table):
        reach=np.interp(span[i],np.arange(len(ceiling)),ceiling)
        y=reach+front*(1.-t)+aft*t
        base=(y-depth)*(1.-heel)+(reach-6.5)*heel
        q=section(0.,base,y,half*w,n=16,power=.834)
        z=q[:,2,None]
        h=q[:,1,None]+twist*z/half-min(1.,.105*depth)*(z/half)**2
        rows.append(pos[i]+across[i]*z+up[i]*h)
    rings=np.array(rows)
    a.skin(RAIL,0,rings,steps=3,around=1,packed_fan=True)
    a.skin(RAIL,0,np.roll(rings[:,::-1]*[1.,1.,-1.],1,axis=1),steps=3,around=1,packed_fan=True)


# Per-car offsets in mm. Height of the elbow, depth and length of the
# short undercut, shoulder, upper arm, run-out, inner and outer sweep,
# then the two envelope tapers. The buried mounting faces do not move.
RETURN = {
    'mercedes':     (-7, 4.8, 1.1, -10, -10, -3.5, 2.9, 0.2, -1.5, -1.5),
    'ferrari':      (-0.2, 4.2, 2.7, -6.6, -8.2, -4.5, -0.8, -1.2, 2.6, 0.7),
    'mclaren':      (-0.7, -6.7, -1.9, 1.2, 0.4, -2.5, -8.4, -1.4, 7, 7),
    'redbull':      (-2, -8.3, -2, -0.5, 0.4, -0.8, -1, -0.1, -0.9, 2),
    'aston_martin': (-2.9, -6.2, 0, -1.5, -1.6, -2.7, 4.3, 1.9, 7, 7),
    'alpine':       (-2.3, -9.7, -2.6, 1.1, 1.9, -7.8, -0.6, -0.2, 5.2, 7),
    'williams':     (-1.3, -6.7, -0.9, -1, -1.6, -4.9, 1.6, -0.4, 7, 7),
    'rb':           (-1.9, -10, -2.4, 1.1, 0.3, 0, -1, 0.9, 4.9, 1.2),
    'haas':         (-0.7, -9.7, -1.4, -0.1, 1.5, 0, -0.2, -1.4, 5.6, 3.7),
    'audi':         (-1.8, -8.9, -1.1, 0.9, 2, 0.9, 2, -0.8, 6.8, 7),
    'cadillac':     (-2.2, 2.2, 2.8, -5.8, -6.9, -3.8, -2.5, 0.4, 1.9, 4),
}


def dress(assembly,car):
    """Shape the three closed skins in place, retaining their contact rings."""
    def piece(name):
        return next(p for p in assembly.pieces if p.name==name)
    h,p,f=piece('Halo'),piece('Halo post'),piece('Halo fairing')
    lift,chin,sweep,roll,mid,tail,knee,roof,outer,side=RETURN[car.id]
    points=h.data[0]
    d=np.array([lift,lift,lift*.79+roll*.21,roll,mid,tail,tail*.38,0.,0.,0.])
    points[:,:,1]+=d[np.abs(np.arange(len(points))-len(points)//2),None]
    # Taper the envelope around the visible side run, retaining
    # both feet and the section at the forward junction.
    deficits=np.array([0.,0.,0.,.62*outer,outer,side,.39*side,0.,0.,0.])
    margin=deficits[np.abs(np.arange(len(points))-len(points)//2)]
    y=points[:,:,1]
    y-=(y-y.mean(axis=1)[:,None])*margin[:,None]/27.
    stem=p.data[0]
    stem[:,:,1]+=lift*np.array([0.,0.,.05,.21,.55,.82,.97,1.,1.,1.,1.])[:,None]
    fore=stem[:7]
    a=np.sin(np.arange(16)*np.pi/8.)
    fore[:,:,1]+=np.array((0.,0.,0.,.13,.65,1.,.52))[:,None]*knee*np.maximum(a,0.)
    fore[:,:,1]+=np.array((0.,0.,0.,.05,.39,.82,1.))[:,None]*roof*np.maximum(-a,0.)
    p.data=_neck(points,stem,chin=chin,crown=.6*roof),5,2
    p.data[0][7:-1,:,0]+=np.array([.47,1.,1.,1.,.61,.25])[:,None]*sweep*np.maximum(a,0.)**3
    end=f.data[0]
    f.data=_visor(points,p,end,lip=.12*roof),4,2
    group=assembly.group
    assembly.group=6
    _blades(assembly,car,points)
    assembly.group=group
